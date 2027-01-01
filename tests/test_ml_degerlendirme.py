from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression

from ml.degerlendirme import (
    DurdurmaKuraliHatasi,
    ModelAdayi,
    _varsayimlar_md_olustur,
    calistir,
    cv_degerlendir,
    egitim_donemi_dogrula,
    esik_tablosu_olustur,
    fp_bedeli_hesapla,
    model_sec,
    tarih_bazli_ts_bol,
)
from ml.pipeline import pipeline_olustur
from ml.veri import (
    HEDEF_HAM_SUTUNU,
    egitim_test_ayir,
    hedef_esigi_hesapla,
    hedef_uret,
    ozellik_isimleri_getir,
    ozellikleri_sec,
    veri_yukle,
)


class TestMlDegerlendirme(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.ozellikler = ozellik_isimleri_getir()
        df = veri_yukle()
        cls.df_egitim, cls.df_test = egitim_test_ayir(df)
        cls.hedef_esigi = hedef_esigi_hesapla(cls.df_egitim[HEDEF_HAM_SUTUNU])
        cls.y_egitim = hedef_uret(cls.df_egitim[HEDEF_HAM_SUTUNU], cls.hedef_esigi)

    def test_her_foldda_train_max_tarih_val_min_tarihten_kucuk(self) -> None:
        tarihler = pd.to_datetime(self.df_egitim["siparis_tarihi"]).dt.date.reset_index(drop=True)
        bolmeler = tarih_bazli_ts_bol(tarihler, n_splits=5)
        self.assertEqual(len(bolmeler), 5)

        for tr_idx, val_idx in bolmeler:
            tr_tarihler = set(tarihler.iloc[tr_idx])
            val_tarihler = set(tarihler.iloc[val_idx])
            self.assertTrue(tr_tarihler.isdisjoint(val_tarihler))
            self.assertLess(max(tr_tarihler), min(val_tarihler))

    def test_cv_fonksiyonu_test_donemi_satiri_verilirse_hata_verir(self) -> None:
        benzersiz_tarihler = sorted(pd.to_datetime(self.df_egitim["siparis_tarihi"]).dt.date.unique())[:10]
        egitim_ornek = self.df_egitim[
            pd.to_datetime(self.df_egitim["siparis_tarihi"]).dt.date.isin(benzersiz_tarihler)
        ].groupby("siparis_tarihi", sort=True).head(2)
        karisik_df = pd.concat(
            [egitim_ornek, self.df_test.head(1)],
            ignore_index=True,
        )
        self.assertGreaterEqual(
            pd.to_datetime(egitim_ornek["siparis_tarihi"]).dt.date.nunique(),
            10,
        )
        karisik_y = np.zeros(len(karisik_df), dtype=int)
        adaylar = [ModelAdayi(model="DummyClassifier", parametreler={"strategy": "most_frequent"}, aday_mi=False)]

        with self.assertRaisesRegex(ValueError, r"yalnizca 'egitim' donemi.*gecersiz donemler: \['test'\]"):
            cv_degerlendir(
                df=karisik_df,
                y=karisik_y,
                ozellikler=self.ozellikler,
                yontem="TimeSeriesSplit",
                adaylar=adaylar,
                n_splits=5,
            )

    def test_egitim_donemi_dogrula_donem_sutunu_eksikse_hata_verir(self) -> None:
        eksik_df = self.df_egitim.head(10).drop(columns=["donem"])
        with self.assertRaisesRegex(ValueError, r"'donem' sutunu eksik"):
            egitim_donemi_dogrula(eksik_df)

    def test_model_sec_aile_hiperparametre_sadeligi_ve_f1_sirasi(self) -> None:
        def satir(model: str, params: dict, f1: float, auc: float = 0.75, aday_mi: bool = True) -> dict:
            return {
                "yontem": "TimeSeriesSplit",
                "model": model,
                "parametreler": json.dumps(params, sort_keys=True),
                "aday_mi": aday_mi,
                "f1_mean": f1,
                "f1_std": 0.01,
                "roc_auc_mean": auc,
                "roc_auc_std": 0.01,
            }

        # 1) Aile sadeligi: en iyi f1 (0.700) ile farki < 0.005 olan LogisticRegression secilmeli.
        df_aile = pd.DataFrame(
            [
                satir("RandomForestClassifier", {"max_depth": 12, "min_samples_leaf": 5, "n_estimators": 200}, 0.700),
                satir("DecisionTreeClassifier", {"max_depth": 8, "min_samples_leaf": 5}, 0.698),
                satir("LogisticRegression", {"C": 10.0, "max_iter": 1000, "random_state": 42}, 0.696),
                satir("LogisticRegression", {"C": 0.1, "max_iter": 1000, "random_state": 42}, 0.694),  # fark 0.006 >= 0.005
            ]
        )
        secim_1 = model_sec(df_aile)
        self.assertEqual(secim_1["model"], "LogisticRegression")
        self.assertEqual(json.loads(secim_1["parametreler"])["C"], 10.0)

        # 2) Aile ici sadelik: once kucuk max_depth, sonra buyuk min_samples_leaf, en son yuksek f1.
        df_agac = pd.DataFrame(
            [
                satir("DecisionTreeClassifier", {"max_depth": 8, "min_samples_leaf": 5}, 0.700),
                satir("DecisionTreeClassifier", {"max_depth": 8, "min_samples_leaf": 20}, 0.698),
                satir("DecisionTreeClassifier", {"max_depth": 5, "min_samples_leaf": 5}, 0.696),
                satir("DecisionTreeClassifier", {"max_depth": 5, "min_samples_leaf": 20}, 0.6955),
            ]
        )
        secim_2 = model_sec(df_agac)
        self.assertEqual(json.loads(secim_2["parametreler"])["max_depth"], 5)
        self.assertEqual(json.loads(secim_2["parametreler"])["min_samples_leaf"], 20)

        # 3) LogisticRegression icinde kucuk C daha sade kabul edilmeli.
        df_lr = pd.DataFrame(
            [
                satir("LogisticRegression", {"C": 10.0, "max_iter": 1000, "random_state": 42}, 0.700),
                satir("LogisticRegression", {"C": 1.0, "max_iter": 1000, "random_state": 42}, 0.697),
            ]
        )
        secim_3 = model_sec(df_lr)
        self.assertEqual(json.loads(secim_3["parametreler"])["C"], 1.0)

    def _durdurma_senaryosu_calistir(
        self,
        model_f1: float,
        model_auc: float,
        oof_olasilik: np.ndarray,
    ) -> tuple[DurdurmaKuraliHatasi, bool, str]:
        dummy_aday = ModelAdayi("DummyClassifier", {"strategy": "most_frequent"}, aday_mi=False)
        lr_aday = ModelAdayi("LogisticRegression", {"C": 1.0, "max_iter": 1000, "random_state": 42}, aday_mi=True)

        tarih_kumesi = sorted(pd.to_datetime(self.df_egitim["siparis_tarihi"]).dt.date.unique())[:20]
        kucuk_df = (
            self.df_egitim[pd.to_datetime(self.df_egitim["siparis_tarihi"]).dt.date.isin(tarih_kumesi)]
            .groupby("siparis_tarihi", sort=True)
            .head(2)
            .reset_index(drop=True)
        )
        kucuk_df["hedef_ham_fire_orani"] = np.where(np.arange(len(kucuk_df)) % 2 == 0, 50.0, 10.0)
        kucuk_df["ref_fire_maliyeti"] = 80.0
        kucuk_df["ref_potansiyel_ciro_kaybi"] = 100.0

        ts_bolmeler = tarih_bazli_ts_bol(kucuk_df["siparis_tarihi"], n_splits=5)
        oof_idx = np.concatenate([val_idx for _, val_idx in ts_bolmeler])
        assert len(oof_idx) == len(oof_olasilik)

        def sahte_cv_degerlendir(df, y, ozellikler, yontem, adaylar, n_splits=5, random_state=42):
            satirlar = []
            oof_map = {}
            for aday in adaylar:
                f1 = 0.0 if aday.model == "DummyClassifier" else model_f1
                auc = 0.5 if aday.model == "DummyClassifier" else model_auc
                probas = np.zeros(len(oof_idx)) if aday.model == "DummyClassifier" else oof_olasilik
                for fold_no, (tr_idx, val_idx) in enumerate(ts_bolmeler, start=1):
                    satirlar.append(
                        {
                            "yontem": yontem,
                            "model": aday.model,
                            "parametreler": aday.anahtar,
                            "aday_mi": aday.aday_mi,
                            "fold": fold_no,
                            "n_train": int(len(tr_idx)),
                            "n_val": int(len(val_idx)),
                            "train_baslangic": "",
                            "train_bitis": "",
                            "val_baslangic": "",
                            "val_bitis": "",
                            "accuracy": 0.6,
                            "precision": f1,
                            "recall": f1,
                            "f1": f1,
                            "roc_auc": auc,
                        }
                    )
                oof_map[(aday.model, aday.anahtar)] = (oof_idx, probas)
            return pd.DataFrame(satirlar), oof_map

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            kucuk_parquet = tmp_dir / "egitim.parquet"
            kucuk_satis = tmp_dir / "satis.parquet"
            rapor_dir = tmp_dir / "reports"
            rapor_dir.mkdir(parents=True, exist_ok=True)
            (rapor_dir / "secim.json").write_text("{}", encoding="utf-8")

            pd.concat([kucuk_df, self.df_test.head(2)], ignore_index=True).to_parquet(kucuk_parquet, index=False)
            pd.DataFrame(
                {
                    "siparis_tarihi": [date(2024, 9, 30)],
                    "satis_fiyati": [50.0],
                    "birim_maliyet": [20.0],
                }
            ).to_parquet(kucuk_satis, index=False)

            with (
                patch("ml.degerlendirme.model_izgarasi_olustur", return_value=[dummy_aday, lr_aday]),
                patch("ml.degerlendirme.cv_degerlendir", side_effect=sahte_cv_degerlendir),
            ):
                with self.assertRaises(DurdurmaKuraliHatasi) as ctx:
                    calistir(
                        parquet_yolu=kucuk_parquet,
                        satislar_parquet_yolu=kucuk_satis,
                        rapor_klasoru=rapor_dir,
                    )

            secim_var = (rapor_dir / "secim.json").exists()
            varsayimlar = (rapor_dir / "varsayimlar.md").read_text(encoding="utf-8")
            return ctx.exception, secim_var, varsayimlar

    def test_durdurma_kurali_dummy_gecilemezse_secim_json_yazilmaz(self) -> None:
        # OOF olasiliklar %50 pozitif olacak sekilde (ucuncu kural tetiklenmesin).
        oof_p = np.tile([0.1, 0.9], 15)
        hata, secim_var, varsayimlar = self._durdurma_senaryosu_calistir(
            model_f1=0.0,
            model_auc=0.45,
            oof_olasilik=oof_p,
        )
        self.assertFalse(secim_var)
        self.assertIn("DummyClassifier", str(hata))
        self.assertIn("secim.json` yazılmamıştır", varsayimlar)

    def test_durdurma_kurali_roc_auc_095_ustu_secim_json_yazilmaz(self) -> None:
        oof_p = np.tile([0.1, 0.9], 15)
        hata, secim_var, _ = self._durdurma_senaryosu_calistir(
            model_f1=0.80,
            model_auc=0.97,
            oof_olasilik=oof_p,
        )
        self.assertFalse(secim_var)
        self.assertIn("> 0.95", str(hata))

    def test_durdurma_kurali_pozitif_tahmin_orani_uc_degerde_secim_json_yazilmaz(self) -> None:
        # Tum olasiliklar 0.99 -> her esikte pozitif tahmin orani 1.00 (> 0.90)
        hata_ust, secim_var_ust, _ = self._durdurma_senaryosu_calistir(
            model_f1=0.70,
            model_auc=0.80,
            oof_olasilik=np.full(30, 0.99),
        )
        self.assertFalse(secim_var_ust)
        self.assertIn("araliginin disinda", str(hata_ust))

        # Tum olasiliklar 0.01 -> her esikte pozitif tahmin orani 0.00 (< 0.10)
        hata_alt, secim_var_alt, _ = self._durdurma_senaryosu_calistir(
            model_f1=0.70,
            model_auc=0.80,
            oof_olasilik=np.full(30, 0.01),
        )
        self.assertFalse(secim_var_alt)
        self.assertIn("araliginin disinda", str(hata_alt))

    def test_varsayimlar_md_zorunlu_bolumleri_hesaplayarak_yazar(self) -> None:
        secilen = pd.Series(
            {
                "yontem": "TimeSeriesSplit",
                "model": "DecisionTreeClassifier",
                "parametreler": json.dumps({"max_depth": 8, "min_samples_leaf": 20, "random_state": 42}, sort_keys=True),
                "aday_mi": True,
                "f1_mean": 0.63,
                "f1_std": 0.02,
                "roc_auc_mean": 0.77,
                "roc_auc_std": 0.01,
            }
        )
        dummy = pd.Series(
            {
                "yontem": "TimeSeriesSplit",
                "model": "DummyClassifier",
                "parametreler": json.dumps({"strategy": "most_frequent"}, sort_keys=True),
                "aday_mi": False,
                "f1_mean": 0.0,
                "f1_std": 0.0,
                "roc_auc_mean": 0.5,
                "roc_auc_std": 0.0,
            }
        )
        daha_iyi_auc = pd.Series(
            {
                "yontem": "TimeSeriesSplit",
                "model": "LogisticRegression",
                "parametreler": json.dumps({"C": 1.0, "max_iter": 1000, "random_state": 42}, sort_keys=True),
                "aday_mi": True,
                "f1_mean": 0.62,
                "f1_std": 0.02,
                "roc_auc_mean": 0.79,
                "roc_auc_std": 0.01,
            }
        )
        ozet_df = pd.DataFrame([secilen, daha_iyi_auc, dummy])
        duyarlilik = [
            {
                "senaryo": "c/2",
                "maliyet_orani": 1.0,
                "esik": 0.45,
                "tp": 1,
                "fp": 1,
                "tn": 1,
                "fn": 1,
                "pozitif_tahmin_orani": 0.5,
                "toplam_maliyet": 2.0,
                "fn_ref_fire_maliyeti_toplam": 50.0,
                "fp_ref_potansiyel_ciro_kaybi_toplam": 80.0,
            },
            {
                "senaryo": "c",
                "maliyet_orani": 2.0,
                "esik": 0.35,
                "tp": 2,
                "fp": 1,
                "tn": 1,
                "fn": 0,
                "pozitif_tahmin_orani": 0.75,
                "toplam_maliyet": 1.0,
                "fn_ref_fire_maliyeti_toplam": 0.0,
                "fp_ref_potansiyel_ciro_kaybi_toplam": 80.0,
            },
            {
                "senaryo": "2c",
                "maliyet_orani": 4.0,
                "esik": 0.15,
                "tp": 2,
                "fp": 2,
                "tn": 0,
                "fn": 0,
                "pozitif_tahmin_orani": 1.0,
                "toplam_maliyet": 2.0,
                "fn_ref_fire_maliyeti_toplam": 0.0,
                "fp_ref_potansiyel_ciro_kaybi_toplam": 160.0,
            },
        ]
        md = _varsayimlar_md_olustur(
            hedef_esigi=50.0,
            secilen=secilen,
            dummy=dummy,
            fn_bedeli=80.0,
            fp_bedeli=40.0,
            maliyet_orani=2.0,
            karar_esigi=0.35,
            oof_satir_sayisi=4,
            egitim_satir_sayisi=6,
            duyarlilik_ozeti=duyarlilik,
            durdurma_nedenleri=[],
            y_oof=np.array([1, 1, 0, 0]),
            oof_proba=np.array([0.8, 0.4, 0.6, 0.2]),
            ozet_df=ozet_df,
            hep1_fold_f1_ort=0.666667,
        )
        self.assertIn("gerçek FP maliyeti değildir", md)
        self.assertIn("eşik hesabında kullanılmaz", md)
        self.assertIn("doğrudan karşılaştırılamaz", md)
        self.assertIn("hep 1", md)
        self.assertIn("alarm yükü", md)
        self.assertIn("precision = 0.6667", md)
        self.assertIn("recall = 1.0000", md)
        self.assertIn("LogisticRegression", md)
        self.assertIn("0.50", md)
        self.assertIn("0.30` birim oynamaktadır", md)

    def test_esik_secimi_elle_hesaplanmis_ornek(self) -> None:
        # y_true = [1, 1, 0, 0], y_proba = [0.80, 0.40, 0.60, 0.20], c = 3.0
        # olasilik >= esik:
        # - esik=0.30 -> pred=[1, 1, 1, 0]: FN=0, FP=1 -> maliyet = 3*0 + 1 = 1.0
        # - esik=0.40 -> pred=[1, 1, 1, 0]: FN=0, FP=1 -> maliyet = 3*0 + 1 = 1.0 (sinir >= testi)
        # - esik=0.50 -> pred=[1, 0, 1, 0]: FN=1, FP=1 -> maliyet = 3*1 + 1 = 4.0
        # - esik=0.70 -> pred=[1, 0, 0, 0]: FN=1, FP=0 -> maliyet = 3*1 + 0 = 3.0
        # En kucuk maliyet 1.0 (ilk gorulen esik: 0.30).
        y_true = np.array([1, 1, 0, 0], dtype=int)
        y_proba = np.array([0.80, 0.40, 0.60, 0.20], dtype=np.float64)
        esikler = np.array([0.30, 0.40, 0.50, 0.70], dtype=np.float64)

        secili_esik, tablo = esik_tablosu_olustur(
            y_true=y_true,
            y_proba=y_proba,
            maliyet_orani=3.0,
            senaryo="c",
            esikler=esikler,
        )

        self.assertEqual(secili_esik, 0.30)
        satir_040 = tablo[tablo["esik"] == 0.40].iloc[0]
        self.assertEqual(int(satir_040["tp"]), 2)
        self.assertEqual(int(satir_040["fp"]), 1)
        self.assertEqual(int(satir_040["fn"]), 0)
        self.assertEqual(int(satir_040["tn"]), 1)
        self.assertAlmostEqual(float(satir_040["toplam_maliyet"]), 1.0, places=6)

        satir_050 = tablo[tablo["esik"] == 0.50].iloc[0]
        self.assertAlmostEqual(float(satir_050["toplam_maliyet"]), 4.0, places=6)

        satir_070 = tablo[tablo["esik"] == 0.70].iloc[0]
        self.assertAlmostEqual(float(satir_070["toplam_maliyet"]), 3.0, places=6)

    def test_2024_09_30_sonrasi_satislar_degisse_de_fp_bedeli_degismez(self) -> None:
        ornek_df = pd.DataFrame(
            {
                "siparis_tarihi": [
                    date(2024, 9, 29),
                    date(2024, 9, 30),
                    date(2024, 10, 1),
                ],
                "satis_fiyati": [10.0, 14.0, 12.0],
                "birim_maliyet": [4.0, 6.0, 2.0],
            }
        )
        degismis_df = ornek_df.copy()
        degismis_df.loc[degismis_df["siparis_tarihi"] == date(2024, 10, 1), "satis_fiyati"] = 9999.0
        degismis_df.loc[degismis_df["siparis_tarihi"] == date(2024, 10, 1), "birim_maliyet"] = 0.0

        with tempfile.TemporaryDirectory() as tmp:
            yol_1 = Path(tmp) / "satis_1.parquet"
            yol_2 = Path(tmp) / "satis_2.parquet"
            ornek_df.to_parquet(yol_1, index=False)
            degismis_df.to_parquet(yol_2, index=False)

            fp_1 = fp_bedeli_hesapla(satislar_parquet_yolu=yol_1, bitis_tarihi=date(2024, 9, 30))
            fp_2 = fp_bedeli_hesapla(satislar_parquet_yolu=yol_2, bitis_tarihi=date(2024, 9, 30))

        self.assertEqual(fp_1, fp_2)
        self.assertAlmostEqual(fp_1, 7.0, places=6)  # ((10-4) + (14-6)) / 2 = 7.0

    def test_egitilmis_pipeline_feature_names_out_sekil_eslesmesi(self) -> None:
        X = ozellikleri_sec(self.df_egitim.head(500), self.ozellikler)
        y = self.y_egitim.iloc[:500]
        boru = pipeline_olustur(LogisticRegression(max_iter=1000, random_state=42), self.ozellikler)
        boru.fit(X, y)

        adlar = boru[:-1].get_feature_names_out()
        donusmus = boru[:-1].transform(X)
        self.assertEqual(len(adlar), donusmus.shape[1])

    def test_calistir_hedef_esigini_yalnizca_egitimden_hesaplar(self) -> None:
        df = veri_yukle()
        kucuk = pd.concat(
            [df[df["donem"] == "egitim"].head(100), df[df["donem"] == "test"].head(100)],
            ignore_index=True,
        )
        egitim = kucuk["donem"] == "egitim"
        kucuk.loc[egitim, "hedef_ham_fire_orani"] = np.where(np.arange(egitim.sum()) % 2 == 0, 10.0, 20.0)
        kucuk.loc[~egitim, "hedef_ham_fire_orani"] = 90.0

        class Dur(Exception):
            pass

        yakalanan = {}

        def sahte_cv(*args, **kwargs):
            yakalanan["y"] = np.asarray(kwargs["y"])
            raise Dur

        with tempfile.TemporaryDirectory() as tmp:
            yol = Path(tmp) / "kucuk.parquet"
            kucuk.to_parquet(yol)
            with patch("ml.degerlendirme.cv_degerlendir", side_effect=sahte_cv):
                with self.assertRaises(Dur):
                    calistir(parquet_yolu=yol, rapor_klasoru=Path(tmp))

        self.assertEqual(yakalanan["y"].mean(), 0.5)

    def test_cv_degerlendir_zaman_serisinde_gunleri_bolmez(self) -> None:
        df = veri_yukle()
        df = df[df["donem"] == "egitim"].reset_index(drop=True)
        y = (df["hedef_ham_fire_orani"] >= 50.0).astype(int)
        aday = ModelAdayi("DummyClassifier", {"strategy": "most_frequent"}, aday_mi=False)

        sonuc, _ = cv_degerlendir(df, y, ozellik_isimleri_getir(), "TimeSeriesSplit", [aday])

        self.assertEqual(len(sonuc), 5)
        for satir in sonuc.itertuples():
            self.assertLess(satir.train_bitis, satir.val_baslangic)


if __name__ == "__main__":
    unittest.main(verbosity=2)
