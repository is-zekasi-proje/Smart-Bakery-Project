from __future__ import annotations

import json
import math
import tempfile
import unittest
from datetime import date
from pathlib import Path

import duckdb

from scripts.gecmis_pencere import hesapla_gecmis_pencere

PARQUET_PATH = Path("data/marts/fct_israf_risk_egitim.parquet")

V1_FEATURES = [
    "magaza_id",
    "urun_adi",
    "kategori",
    "saklama_tipi",
    "bozulabilirlik",
    "haftanin_gunu",
    "hafta_sonu_mu",
    "mevsim",
    "hava_durumu",
    "sicaklik",
    "festival_gunu_mu",
    "gecmis_fire_ort_k5",
    "gecmis_satis_ort_k5",
    "gecmis_gozlem_sayisi",
]


def validate_meta_json_contract(meta_data: dict, spec: dict) -> None:
    """Model metadata dosyasını veri sözleşmesine göre doğrular."""
    if not isinstance(meta_data, dict):
        raise AssertionError("Meta verisi JSON nesnesi olmalıdır.")

    allowed = set(spec["allowed_features"])
    forbidden_cols = set(spec["forbidden_columns"])
    forbidden_prefixes = tuple(spec["forbidden_prefixes"])

    if allowed & forbidden_cols:
        raise AssertionError("Yasaklı sütun beyaz listede yer alamaz.")

    for col in allowed:
        if col.startswith(forbidden_prefixes):
            raise AssertionError(
                f"Yasaklı önekli sütun beyaz listede yer alamaz: {col}"
            )

    if "features" not in meta_data:
        raise AssertionError("Meta verisinde zorunlu 'features' alanı bulunamadı.")

    features = meta_data["features"]
    if not isinstance(features, list) or not all(
        isinstance(feature, str) for feature in features
    ):
        raise AssertionError("'features' bir metin listesi olmalıdır.")

    if set(features) != allowed or len(features) != len(allowed):
        raise AssertionError(
            "Meta özellikleri beyaz liste ile tam olarak eşleşmiyor."
        )

    for field in ("hedef_esigi", "karar_esigi"):
        value = meta_data.get(field)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise AssertionError(f"'{field}' sayısal bir değer olmalıdır.")
        if not math.isfinite(value):
            raise AssertionError(f"'{field}' sonlu bir sayı olmalıdır.")

    karar_esigi = meta_data["karar_esigi"]
    if not 0 <= karar_esigi <= 1:
        raise AssertionError("'karar_esigi' 0 ile 1 arasında olmalıdır.")

    parsed_dates = {}
    for field in ("baslangic", "bitis"):
        value = meta_data.get(field)
        if not isinstance(value, str):
            raise AssertionError(f"'{field}' YYYY-MM-DD biçiminde olmalıdır.")
        try:
            parsed = date.fromisoformat(value)
        except ValueError as exc:
            raise AssertionError(
                f"'{field}' geçerli bir YYYY-MM-DD tarihi olmalıdır."
            ) from exc

        if parsed.isoformat() != value:
            raise AssertionError(f"'{field}' YYYY-MM-DD biçiminde olmalıdır.")
        parsed_dates[field] = parsed

    if parsed_dates["baslangic"] > parsed_dates["bitis"]:
        raise AssertionError("'baslangic', 'bitis' tarihinden sonra olamaz.")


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
                    math.isclose(
                        ozet.gecmis_fire_ort_k5,
                        float(dbt_fire_ort),
                        rel_tol=1e-6,
                        abs_tol=1e-6,
                    )
                )
                self.assertTrue(
                    math.isclose(
                        ozet.gecmis_satis_ort_k5,
                        float(dbt_satis_ort),
                        rel_tol=1e-6,
                        abs_tol=1e-6,
                    )
                )

            fire_gecmis.append(float(fire_oran))
            satis_gecmis.append(float(ref_satis))

    def test_beyaz_liste_ve_meta_json_eslesmesi(self) -> None:
        whitelist_path = Path("contracts/ozellik_beyaz_liste.json")
        self.assertTrue(
            whitelist_path.exists(),
            "contracts/ozellik_beyaz_liste.json bulunamadi.",
        )

        spec = json.loads(whitelist_path.read_text(encoding="utf-8"))
        self.assertEqual(len(spec["allowed_features"]), 14)
        self.assertNotIn("raf_omru_gun", spec["allowed_features"])

        candidates = sorted(Path("models").glob("*.meta.json"))
        if not candidates:
            self.skipTest(
                "meta.json henuz olusturulmamis; beyaz liste sozlesmesi mevcut."
            )

        meta_data = json.loads(candidates[0].read_text(encoding="utf-8"))
        validate_meta_json_contract(meta_data, spec)

    def test_ornek_meta_senaryolari_gecer_ve_sizintida_kirilir(self) -> None:
        spec = json.loads(
            Path("contracts/ozellik_beyaz_liste.json").read_text(
                encoding="utf-8"
            )
        )
        allowed = list(spec["allowed_features"])

        valid_meta = {
            "features": V1_FEATURES,
            "hedef_esigi": 50.0,
            "karar_esigi": 0.7,
            "baslangic": "2023-01-01",
            "bitis": "2024-12-31",
        }
        validate_meta_json_contract(valid_meta, {**spec, 'allowed_features': V1_FEATURES})

        invalid_cases = [
            (
                "yasakli hedef kolonu",
                {**valid_meta, "features": allowed + ["hedef_ham_fire_orani"]},
            ),
            (
                "yasakli ref öneki",
                {**valid_meta, "features": allowed + ["ref_satilan_adet"]},
            ),
            (
                "alternatif feature_names alanı",
                {
                    **{k: v for k, v in valid_meta.items() if k != "features"},
                    "feature_names": allowed,
                },
            ),
            (
                "alternatif ozellikler alanı",
                {
                    **{k: v for k, v in valid_meta.items() if k != "features"},
                    "ozellikler": allowed,
                },
            ),
            ("metinsel hedef eşiği", {**valid_meta, "hedef_esigi": "elli"}),
            ("karar eşiği üst sınır", {**valid_meta, "karar_esigi": 7}),
            ("karar eşiği alt sınır", {**valid_meta, "karar_esigi": -0.1}),
            ("geçersiz başlangıç tarihi", {**valid_meta, "baslangic": "dun"}),
            ("geçersiz bitiş tarihi", {**valid_meta, "bitis": "2024-02-30"}),
            (
                "başlangıç bitişten sonra",
                {
                    **valid_meta,
                    "baslangic": "2025-01-01",
                    "bitis": "2024-12-31",
                },
            ),
        ]

        invalid_cases.append(
            (
                "v1 disi raf omru ozelligi",
                {**valid_meta, "features": V1_FEATURES + ["raf_omru_gun"]},
            )
        )

        for scenario, meta_data in invalid_cases:
            with self.subTest(scenario=scenario):
                with self.assertRaises(AssertionError):
                    validate_meta_json_contract(meta_data, {**spec, 'allowed_features': V1_FEATURES})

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
