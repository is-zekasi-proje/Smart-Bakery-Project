from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from ml.pipeline import dummy_pipeline_olustur, pipeline_olustur
from ml.veri import (
    HEDEF_HAM_SUTUNU,
    beyaz_liste_yukle,
    egitim_test_ayir,
    hedef_esigi_hesapla,
    hedef_uret,
    ozellik_isimleri_getir,
    veri_hazirla,
    veri_yukle,
)


class TestMlVeriVePipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.spec = beyaz_liste_yukle()
        cls.beyaz_liste = ozellik_isimleri_getir()
        cls.hazir = veri_hazirla()

    def test_x_sutunlari_beyaz_liste_ile_birebir_ayni(self) -> None:
        yasakli_sutunlar = set(self.spec.get("forbidden_columns", []))
        yasakli_onekler = tuple(self.spec.get("forbidden_prefixes", []))
        haric_tutulanlar = set(self.spec.get("excluded_from_v1_features", []))

        self.assertEqual(len(self.beyaz_liste), 14)
        self.assertEqual(list(self.hazir.X_egitim.columns), self.beyaz_liste)
        self.assertEqual(list(self.hazir.X_test.columns), self.beyaz_liste)

        for sutun in self.hazir.X_egitim.columns:
            self.assertNotIn(sutun, yasakli_sutunlar)
            self.assertNotIn(sutun, haric_tutulanlar)
            for onek in yasakli_onekler:
                self.assertFalse(sutun.startswith(onek), f"Yasakli onek: {sutun}")

    def test_calisma_dizininden_bagimsiz_veri_yukleme(self) -> None:
        eski_cwd = Path.cwd()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                os.chdir(tmp)
                try:
                    df = veri_yukle()
                finally:
                    os.chdir(eski_cwd)
        finally:
            os.chdir(eski_cwd)

        self.assertGreater(len(df), 0)
        self.assertEqual(
            len(df),
            len(self.hazir.X_egitim) + len(self.hazir.X_test),
        )

    def test_egitim_son_tarihi_test_ilk_tarihinden_kucuk(self) -> None:
        self.assertLess(
            self.hazir.egitim_tarihleri.max(),
            self.hazir.test_tarihleri.min(),
        )

    def test_test_hedefleri_degisse_de_hedef_esigi_degismez(self) -> None:
        df = veri_yukle()
        df_degismis = df.copy()
        df_degismis.loc[df_degismis["donem"] == "test", HEDEF_HAM_SUTUNU] = 999.0

        df_egitim_1, df_test_1 = egitim_test_ayir(df)
        df_egitim_2, df_test_2 = egitim_test_ayir(df_degismis)

        esik_1 = hedef_esigi_hesapla(df_egitim_1[HEDEF_HAM_SUTUNU])
        esik_2 = hedef_esigi_hesapla(df_egitim_2[HEDEF_HAM_SUTUNU])

        self.assertIsInstance(esik_1, float)
        self.assertEqual(esik_1, esik_2)
        self.assertEqual(esik_1, self.hazir.hedef_esigi)

        y_test_1 = hedef_uret(df_test_1[HEDEF_HAM_SUTUNU], esik_1)
        y_test_2 = hedef_uret(df_test_2[HEDEF_HAM_SUTUNU], esik_2)
        self.assertTrue((y_test_1 == self.hazir.y_test).all())
        self.assertTrue((y_test_2 == 1).all())

    def test_soguk_baslangic_none_ve_bilinmeyen_urun_tahmini(self) -> None:
        boru = pipeline_olustur(LogisticRegression(max_iter=1000, random_state=42))
        boru.fit(self.hazir.X_egitim, self.hazir.y_egitim)

        ornek = self.hazir.X_egitim.iloc[[0]].copy()
        ornek["urun_adi"] = "Bilinmeyen Urun X"
        ornek["gecmis_fire_ort_k5"] = pd.Series([None], index=ornek.index, dtype=object)
        ornek["gecmis_satis_ort_k5"] = pd.Series([None], index=ornek.index, dtype=object)

        olasilik = boru.predict_proba(ornek)
        tahmin = boru.predict(ornek)

        self.assertEqual(olasilik.shape, (1, 2))
        self.assertTrue(np.isfinite(olasilik).all())
        self.assertAlmostEqual(float(olasilik.sum()), 1.0, places=6)
        self.assertIn(int(tahmin[0]), (0, 1))

        with tempfile.TemporaryDirectory() as tmp:
            model_yolu = Path(tmp) / "test_pipeline.joblib"
            joblib.dump(boru, model_yolu)
            yuklenen = joblib.load(model_yolu)
            olasilik_yuklenen = yuklenen.predict_proba(ornek)

        np.testing.assert_array_equal(olasilik, olasilik_yuklenen)

    def test_iki_ayri_egitim_ayni_olasiliklari_verir(self) -> None:
        boru_1 = pipeline_olustur(LogisticRegression(max_iter=1000, random_state=42))
        boru_2 = pipeline_olustur(LogisticRegression(max_iter=1000, random_state=42))

        boru_1.fit(self.hazir.X_egitim, self.hazir.y_egitim)
        boru_2.fit(self.hazir.X_egitim, self.hazir.y_egitim)

        p1 = boru_1.predict_proba(self.hazir.X_egitim)
        p2 = boru_2.predict_proba(self.hazir.X_egitim)
        np.testing.assert_array_equal(p1, p2)

        dummy_1 = dummy_pipeline_olustur()
        dummy_2 = dummy_pipeline_olustur()
        dummy_1.fit(self.hazir.X_egitim, self.hazir.y_egitim)
        dummy_2.fit(self.hazir.X_egitim, self.hazir.y_egitim)

        dp1 = dummy_1.predict_proba(self.hazir.X_egitim)
        dp2 = dummy_2.predict_proba(self.hazir.X_egitim)
        np.testing.assert_array_equal(dp1, dp2)
        self.assertTrue((dummy_1.predict(self.hazir.X_egitim) == 0).all())

    def test_veri_hazirla_esigi_yalnizca_egitimden_hesaplar(self) -> None:
        df = veri_yukle()
        kucuk = pd.concat(
            [df[df["donem"] == "egitim"].head(100), df[df["donem"] == "test"].head(100)],
            ignore_index=True,
        )
        kucuk.loc[kucuk["donem"] == "egitim", HEDEF_HAM_SUTUNU] = 10.0
        kucuk.loc[kucuk["donem"] == "test", HEDEF_HAM_SUTUNU] = 90.0

        with tempfile.TemporaryDirectory() as tmp:
            yol = Path(tmp) / "kucuk.parquet"
            kucuk.to_parquet(yol)
            self.assertEqual(veri_hazirla(parquet_yolu=yol).hedef_esigi, 10.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
