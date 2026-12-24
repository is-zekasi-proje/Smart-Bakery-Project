
from __future__ import annotations

REQUIRED_META_KEYS = {
    "features",
    "hedef_esigi",
    "karar_esigi",
    "egitim_tarih_araligi",
    "test_tarih_araligi",
    "sklearn_version",
    "git_sha",
    "model_surumu",
}

def validate_meta_json_contract(meta: dict, expected_features: list[str] | None = None) -> None:
    missing = REQUIRED_META_KEYS - set(meta.keys())
    assert not missing, f"Eksik meta.json alanlari: {sorted(missing)}"
    assert "feature_names" not in meta and "ozellikler" not in meta, (
        "Alternatif anahtarlar kabul edilmez; yalnizca features kullanilmali"
    )
    features = meta["features"]
    assert isinstance(features, list) and all(isinstance(x, str) for x in features), (
        "features list[str] olmali"
    )
    if expected_features is not None:
        assert features == expected_features, (
            f"meta.json features beyaz liste ile eslesmiyor: {features}"
        )

    for key in ("hedef_esigi", "karar_esigi"):
        val = meta[key]
        assert isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val), (
            f"{key} sonlu sayisal deger olmali"
        )
        assert isinstance(val, float), f"{key} float olmali, gelen: {type(val).__name__}"

    karar_esigi = meta["karar_esigi"]
    assert 0.0 <= karar_esigi <= 1.0, f"karar_esigi 0-1 araliginda olmali, gelen: {karar_esigi}"

    for key in ("egitim_tarih_araligi", "test_tarih_araligi"):
        val = meta[key]
        assert isinstance(val, dict) and {"baslangic", "bitis"}.issubset(val.keys()), (
            f"{key} baslangic/bitis iceren nesne olmali"
        )
        bas_str, bit_str = val["baslangic"], val["bitis"]
        assert isinstance(bas_str, str) and isinstance(bit_str, str), (
            f"{key} tarihleri YYYY-MM-DD string olmali"
        )
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", bas_str), f"{key}.baslangic YYYY-MM-DD olmali: {bas_str}"
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", bit_str), f"{key}.bitis YYYY-MM-DD olmali: {bit_str}"
        try:
            bas_dt = date.fromisoformat(bas_str)
            bit_dt = date.fromisoformat(bit_str)
        except ValueError as exc:
            raise AssertionError(f"{key} gecersiz takvim tarihi: {bas_str} / {bit_str}") from exc
        assert bas_dt <= bit_dt, f"{key} baslangic <= bitis olmali: {bas_str} > {bit_str}"

    for key in ("sklearn_version", "git_sha", "model_surumu"):
        assert isinstance(meta[key], str) and meta[key].strip(), f"{key} bos olamaz"


import json
import math
import re
import tempfile
import unittest
from datetime import date
from pathlib import Path

import duckdb

from scripts.gecmis_pencere import hesapla_gecmis_pencere

PARQUET_PATH = Path("data/marts/fct_israf_risk_egitim.parquet")


class TestDataContract(unittest.TestCase):
    def test_servis_pencere_hesabi_dbt_ile_esit(self) -> None:
        if not PARQUET_PATH.exists():
            self.skipTest("Parquet ciktisi bulunamadi.")

        con = duckdb.connect()
        try:
            cols = {
                row[0]
                for row in con.execute(
                    "describe select * from read_parquet(?)",
                    [str(PARQUET_PATH)],
                ).fetchall()
            }
            if "ref_satilan_adet" not in cols:
                self.skipTest("Parquet henuz ref_satilan_adet icermiyor.")

            rows = con.execute(
                """
                select
                    magaza_id,
                    urun_adi,
                    siparis_tarihi,
                    hedef_ham_fire_orani,
                    ref_satilan_adet,
                    gecmis_fire_ort_k5,
                    gecmis_satis_ort_k5,
                    gecmis_gozlem_sayisi
                from read_parquet(?)
                where magaza_id = 'ST01' and urun_adi = 'Biscuit'
                order by siparis_tarihi, israf_kayit_id
                """,
                [str(PARQUET_PATH)],
            ).fetchall()
        finally:
            con.close()

        self.assertTrue(rows, "ST01 / Biscuit icin satir bulunamadi.")

        fire_gecmis: list[float] = []
        satis_gecmis: list[float] = []

        for row in rows:
            _, _, _, fire_oran, ref_satis, dbt_fire_ort, dbt_satis_ort, dbt_n = row
            ozet = hesapla_gecmis_pencere(fire_gecmis, satis_gecmis, k=5)

            self.assertEqual(ozet.gecmis_gozlem_sayisi, dbt_n)

            if dbt_n == 0:
                self.assertIsNone(ozet.gecmis_fire_ort_k5)
                self.assertIsNone(dbt_fire_ort)
                self.assertIsNone(ozet.gecmis_satis_ort_k5)
                self.assertIsNone(dbt_satis_ort)
            else:
                self.assertIsNotNone(dbt_fire_ort)
                self.assertIsNotNone(ozet.gecmis_fire_ort_k5)
                self.assertIsNotNone(dbt_satis_ort)
                self.assertIsNotNone(ozet.gecmis_satis_ort_k5)
                self.assertTrue(
                    math.isclose(ozet.gecmis_fire_ort_k5, float(dbt_fire_ort), rel_tol=1e-6, abs_tol=1e-6)
                )
                self.assertTrue(
                    math.isclose(ozet.gecmis_satis_ort_k5, float(dbt_satis_ort), rel_tol=1e-6, abs_tol=1e-6)
                )

            fire_gecmis.append(float(fire_oran))
            satis_gecmis.append(float(ref_satis))

    def _dogrula_meta_sozlesmesi(self, spec: dict, ozellikler: list[str]) -> None:
        allowed = list(spec["allowed_features"])
        excluded = set(spec.get("excluded_from_v1_features", []))
        forbidden_cols = set(spec.get("forbidden_columns", []))
        forbidden_prefixes = tuple(spec.get("forbidden_prefixes", []))

        assert ozellikler == allowed, f"Beklenen ozellik listesi eslesmiyor: {ozellikler}"
        assert not (set(ozellikler) & excluded), "Yasakli ozellik meta icinde yer alamaz"

        for liste_adi, adaylar in (("features", ozellikler), ("allowed_features", allowed)):
            yasak_eslesme = set(adaylar) & forbidden_cols
            assert not yasak_eslesme, f"{liste_adi} yasakli sutun iceriyor: {sorted(yasak_eslesme)}"
            onekle_eslesme = [
                kol for kol in adaylar
                if forbidden_prefixes and any(kol.startswith(on) for on in forbidden_prefixes)
            ]
            assert not onekle_eslesme, f"{liste_adi} yasakli onek iceriyor: {onekle_eslesme}: {onekle_eslesme}"
    def test_beyaz_liste_ve_meta_json_eslesmesi(self) -> None:
        whitelist_path = Path("contracts/ozellik_beyaz_liste.json")
        self.assertTrue(whitelist_path.exists(), "contracts/ozellik_beyaz_liste.json bulunamadi.")

        spec = json.loads(whitelist_path.read_text(encoding="utf-8"))
        self.assertEqual(len(spec["allowed_features"]), 14)
        self.assertNotIn("raf_omru_gun", spec["allowed_features"])
        self._dogrula_meta_sozlesmesi(spec, spec["allowed_features"])

        candidates = sorted(Path("models").glob("*.meta.json"))
        if not candidates:
            self.skipTest("meta.json henuz olusturulmamis; beyaz liste sozlesmesi dogrulandi.")

        meta_data = json.loads(candidates[0].read_text(encoding="utf-8"))
        validate_meta_json_contract(meta_data, list(spec["allowed_features"]))
        meta_features = (
            meta_data.get("features")
        )
        self.assertIsNotNone(meta_features, f"{candidates[0]} icinde ozellik listesi bulunamadi.")
        self._dogrula_meta_sozlesmesi(spec, list(meta_features))

    def test_ornek_meta_senaryolari_gecer_ve_sizintida_kirilir(self) -> None:
        spec = json.loads(Path("contracts/ozellik_beyaz_liste.json").read_text(encoding="utf-8"))
        allowed = list(spec["allowed_features"])

        with tempfile.TemporaryDirectory() as tmp:
            ornek_gecerli = Path(tmp) / "ornek_gecerli.meta.json"
            ornek_gecerli.write_text(json.dumps({"features": allowed}), encoding="utf-8")
            gecerli_data = json.loads(ornek_gecerli.read_text(encoding="utf-8"))
            self._dogrula_meta_sozlesmesi(spec, gecerli_data["features"])

            ornek_sizinti = Path(tmp) / "ornek_sizinti.meta.json"
            ornek_sizinti.write_text(
                json.dumps({"features": allowed + ["hedef_ham_fire_orani"]}),
                encoding="utf-8",
            )
            sizinti_data = json.loads(ornek_sizinti.read_text(encoding="utf-8"))
            with self.assertRaises(AssertionError):
                self._dogrula_meta_sozlesmesi(spec, sizinti_data["features"])


    def test_girdi_semasi_sozlesmesi(self) -> None:
        schema_path = Path("contracts/schema.json")
        self.assertTrue(schema_path.exists(), "contracts/schema.json bulunamadi.")
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        cols = schema.get("columns", {})
        for req in ("magaza_id", "urun_adi", "tarih", "hava_durumu", "sicaklik"):
            self.assertIn(req, cols, f"Eksik sema kolonu: {req}")
        self.assertTrue(len(cols["magaza_id"]["allowed_values"]) > 0)
        self.assertTrue(len(cols["urun_adi"]["allowed_values"]) > 0)
        self.assertLessEqual(cols["sicaklik"]["min"], cols["sicaklik"]["max"])
        self.assertFalse(cols["hava_durumu"]["nullable"])
        self.assertFalse(cols["sicaklik"]["nullable"])
        for alan in ("yuksek_israf_riski", "risk_olasiligi", "karar_esigi", "model_surumu"):
            self.assertIn(alan, schema.get("output", {}), f"Eksik cikti alani: {alan}")

    def test_ornek_meta_zorunlu_alan_ve_eksik_senaryosu(self) -> None:
        spec = json.loads(Path("contracts/ozellik_beyaz_liste.json").read_text(encoding="utf-8"))
        allowed = list(spec["allowed_features"])
        ornek_meta = {
            "features": allowed,
            "hedef_esigi": 50.0,
            "karar_esigi": 0.5,
            "egitim_tarih_araligi": {"baslangic": "2023-01-01", "bitis": "2024-09-30"},
            "test_tarih_araligi": {"baslangic": "2024-10-01", "bitis": "2024-12-31"},
            "sklearn_version": "1.5.0",
            "git_sha": "deadbeef",
            "model_surumu": "v1",
        }
        validate_meta_json_contract(ornek_meta, allowed)
        self._dogrula_meta_sozlesmesi(spec, ornek_meta["features"])

        eksik_meta = dict(ornek_meta)
        eksik_meta.pop("karar_esigi")
        with self.assertRaises(AssertionError):
            validate_meta_json_contract(eksik_meta, allowed)

        sizinti_spec = dict(spec)
        sizinti_spec["allowed_features"] = allowed[:-1] + ["fire_orani"]
        with self.assertRaises(AssertionError):
            self._dogrula_meta_sozlesmesi(sizinti_spec, sizinti_spec["allowed_features"])

if __name__ == "__main__":
    unittest.main(verbosity=2)
