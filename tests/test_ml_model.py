from __future__ import annotations

import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.metrics import f1_score, recall_score, roc_auc_score

from ml.degerlendirme import _pozitif_olasilik_al
from ml.egit import (
    MAKS_MODEL_BOYUT_BAYT,
    META_YOLU,
    METRICS_YOLU,
    MODEL_SURUMU,
    MODEL_YOLU,
    _esik_ile_siniflandir,
    egit,
    kirli_agac_kontrolu,
)
from ml.veri import (
    HEDEF_HAM_SUTUNU,
    PROJE_KOKU,
    egitim_test_ayir,
    hedef_esigi_hesapla,
    hedef_uret,
    ozellik_isimleri_getir,
    ozellikleri_sec,
    veri_yukle,
)
from tests.test_data_contract import validate_meta_json_contract


def _sentetik_veri_olustur(rng: np.random.Generator, n_egitim: int = 80, n_test: int = 40) -> pd.DataFrame:
    """Sozlesmeye uygun, tamamen sentetik egitim + test veri cercevesi uretir."""
    ozellikler = ozellik_isimleri_getir()
    n = n_egitim + n_test
    urunler = ["Biscuit", "Bread", "Cake", "Donut"]
    magazalar = ["ST01", "ST02", "ST03"]
    kategoriler = ["Bakery", "Dairy"]
    saklama = ["Ambient", "Chilled"]
    bozulabilirlik = ["Low", "High"]
    gunler = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    mevsimler = ["Winter", "Summer", "Monsoon", "Autumn"]
    havalar = ["Clear", "Cold", "Foggy", "Hot", "Humid", "Rainy"]

    egitim_tarihleri = pd.date_range("2023-01-01", periods=n_egitim, freq="D").date
    test_tarihleri = pd.date_range("2024-10-01", periods=n_test, freq="D").date
    tum_tarihler = list(egitim_tarihleri) + list(test_tarihleri)
    donemler = ["egitim"] * n_egitim + ["test"] * n_test

    sicaklik = rng.uniform(10.0, 40.0, size=n)
    # Egitimde sicaklik ile iliskili, dengeli (%50) sentetik hedef uret.
    egitim_hedef = np.where(sicaklik[:n_egitim] >= np.median(sicaklik[:n_egitim]), 40.0, 10.0)
    test_hedef = np.where(sicaklik[n_egitim:] >= np.median(sicaklik[:n_egitim]), 45.0, 5.0)
    hedef_ham = np.concatenate([egitim_hedef, test_hedef])

    satirlar = {
        "israf_kayit_id": np.arange(1, n + 1),
        "siparis_tarihi": tum_tarihler,
        "donem": donemler,
        "hedef_ham_fire_orani": hedef_ham,
        "ref_fire_maliyeti": rng.uniform(20.0, 120.0, size=n),
        "ref_potansiyel_ciro_kaybi": rng.uniform(30.0, 150.0, size=n),
        "magaza_id": rng.choice(magazalar, size=n),
        "urun_adi": rng.choice(urunler, size=n),
        "kategori": rng.choice(kategoriler, size=n),
        "saklama_tipi": rng.choice(saklama, size=n),
        "bozulabilirlik": rng.choice(bozulabilirlik, size=n),
        "haftanin_gunu": [gunler[i % len(gunler)] for i in range(n)],
        "hafta_sonu_mu": [i % 7 in (5, 6) for i in range(n)],
        "mevsim": rng.choice(mevsimler, size=n),
        "hava_durumu": rng.choice(havalar, size=n),
        "sicaklik": sicaklik,
        "festival_gunu_mu": rng.choice([0, 1], size=n),
        "gecmis_fire_ort_k5": rng.uniform(0.0, 50.0, size=n),
        "gecmis_satis_ort_k5": rng.uniform(1.0, 10.0, size=n),
        "gecmis_gozlem_sayisi": rng.integers(0, 6, size=n),
    }
    df = pd.DataFrame(satirlar)
    # Tum beyaz liste sutunlarinin varligini garanti et.
    eksik = [kol for kol in ozellikler if kol not in df.columns]
    assert not eksik, f"Sentetik veride eksik sutunlar: {eksik}"
    return df


def _girdi_dosyalarini_hazirla(
    tmp_dir: Path,
    df: pd.DataFrame,
    karar_esigi: float = 0.36,
    model_adi: str = "DecisionTreeClassifier",
    parametreler: dict | None = None,
) -> dict[str, Path]:
    params = (
        {"max_depth": 4, "min_samples_leaf": 5, "random_state": 42}
        if parametreler is None
        else parametreler
    )
    tmp_dir.mkdir(parents=True, exist_ok=True)
    parquet_yolu = tmp_dir / "veri.parquet"
    df.to_parquet(parquet_yolu, index=False)

    secim_yolu = tmp_dir / "secim.json"
    secim_yolu.write_text(
        json.dumps(
            {
                "model": model_adi,
                "parametreler": params,
                "karar_esigi": float(karar_esigi),
                "maliyet_orani": 2.0,
                "fn_bedeli": 80.0,
                "fp_bedeli": 40.0,
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    comp_yolu = tmp_dir / "model_comparison.csv"
    pd.DataFrame(
        [
            {
                "yontem": "TimeSeriesSplit",
                "model": model_adi,
                "parametreler": json.dumps(params, sort_keys=True),
                "aday_mi": True,
                "f1_mean": 0.625,
                "recall_mean": 0.700,
                "secildi_mi": True,
            },
            {
                "yontem": "TimeSeriesSplit",
                "model": "DummyClassifier",
                "parametreler": json.dumps({"strategy": "most_frequent"}, sort_keys=True),
                "aday_mi": False,
                "f1_mean": 0.0,
                "recall_mean": 0.0,
                "secildi_mi": False,
            },
        ]
    ).to_csv(comp_yolu, index=False)

    esik_yolu = tmp_dir / "esik_analizi.csv"
    pd.DataFrame(
        [
            {
                "senaryo": "c/2",
                "maliyet_orani": 1.0,
                "esik": 0.45,
                "tp": 30,
                "fp": 10,
                "tn": 40,
                "fn": 20,
                "secili_mi": True,
            },
            {
                "senaryo": "c",
                "maliyet_orani": 2.0,
                "esik": float(karar_esigi),
                "tp": 40,
                "fp": 20,
                "tn": 30,
                "fn": 10,
                "secili_mi": True,
            },
            {
                "senaryo": "c",
                "maliyet_orani": 2.0,
                "esik": 0.50,
                "tp": 25,
                "fp": 5,
                "tn": 45,
                "fn": 25,
                "secili_mi": False,
            },
        ]
    ).to_csv(esik_yolu, index=False)

    return {
        "secim_yolu": secim_yolu,
        "parquet_yolu": parquet_yolu,
        "model_comparison_yolu": comp_yolu,
        "esik_analizi_yolu": esik_yolu,
        "model_yolu": tmp_dir / "models" / "israf_risk_v1.joblib",
        "meta_yolu": tmp_dir / "models" / "israf_risk_v1.meta.json",
        "metrics_yolu": tmp_dir / "reports" / "metrics.json",
        "proje_koku": tmp_dir,
    }


def _git(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )


class TestMlModel(unittest.TestCase):
    def test_meta_sozlesmesi_cv_ve_determinizm(self) -> None:
        df = _sentetik_veri_olustur(np.random.default_rng(42))
        ozellikler = ozellik_isimleri_getir()

        with tempfile.TemporaryDirectory() as tmp:
            yollar_1 = _girdi_dosyalarini_hazirla(Path(tmp) / "run1", df, karar_esigi=0.36)
            yollar_2 = _girdi_dosyalarini_hazirla(Path(tmp) / "run2", df, karar_esigi=0.36)

            with (
                patch("ml.egit.kirli_agac_kontrolu", return_value=None),
                patch("ml.egit.git_sha_getir", return_value="abc123def456"),
            ):
                egit(**yollar_1)
                egit(**yollar_2)

            meta = json.loads(yollar_1["meta_yolu"].read_text(encoding="utf-8"))
            validate_meta_json_contract(meta, ozellikler)
            self.assertEqual(meta["features"], ozellikler)
            self.assertIsInstance(meta["hedef_esigi"], float)
            self.assertIsInstance(meta["karar_esigi"], float)
            self.assertEqual(meta["karar_esigi"], 0.36)
            self.assertEqual(meta["sklearn_version"], sklearn.__version__)
            self.assertEqual(meta["git_sha"], "abc123def456")
            self.assertEqual(meta["model_surumu"], "v1")
            self.assertIn("hedef_tanimi", meta)
            self.assertIn("python_version", meta)
            self.assertEqual(meta["egitim_tarih_araligi"], {"baslangic": "2023-01-01", "bitis": "2023-03-21"})
            self.assertEqual(meta["test_tarih_araligi"], {"baslangic": "2024-10-01", "bitis": "2024-11-09"})

            metrics_1 = json.loads(yollar_1["metrics_yolu"].read_text(encoding="utf-8"))
            metrics_2 = json.loads(yollar_2["metrics_yolu"].read_text(encoding="utf-8"))
            self.assertEqual(metrics_1, metrics_2)
            self.assertNotIn("git_sha", metrics_1)
            for yasak in ("timestamp", "zaman_damgasi", "created_at", "olusturulma_zamani"):
                self.assertNotIn(yasak, metrics_1)

            # CV: model_comparison.csv (0.50) + esik_analizi.csv senaryo c tp=40,fp=20,fn=10
            self.assertAlmostEqual(metrics_1["cv"]["f1_mean_esik_050"], 0.625, places=6)
            self.assertAlmostEqual(metrics_1["cv"]["recall_mean_esik_050"], 0.700, places=6)
            self.assertAlmostEqual(metrics_1["cv"]["f1_karar_esigi"], 80.0 / 110.0, places=6)
            self.assertAlmostEqual(metrics_1["cv"]["recall_karar_esigi"], 40.0 / 50.0, places=6)

            for bolum in ("test", "dummy", "hep_1"):
                for alan in (
                    "satir_sayisi",
                    "pozitif_oran",
                    "accuracy",
                    "precision",
                    "recall",
                    "f1",
                    "roc_auc",
                    "confusion_matrix",
                    "fn_ref_fire_maliyeti_toplam",
                    "fp_ref_potansiyel_ciro_kaybi_toplam",
                ):
                    self.assertIn(alan, metrics_1[bolum])
            self.assertEqual(metrics_1["hep_1"]["confusion_matrix"]["fn"], 0)
            self.assertEqual(metrics_1["hep_1"]["recall"], 1.0)
            self.assertLess(yollar_1["model_yolu"].stat().st_size, MAKS_MODEL_BOYUT_BAYT)

            # secim.json'daki parametreler modele aynen verilmis olmali.
            parametre = joblib.load(yollar_1["model_yolu"]).named_steps["model"].get_params()
            self.assertEqual(parametre["max_depth"], 4)
            self.assertEqual(parametre["min_samples_leaf"], 5)

    def test_hedef_esigi_yalnizca_egitimden_hesaplanir(self) -> None:
        df = _sentetik_veri_olustur(np.random.default_rng(7), n_egitim=100, n_test=100)
        egitim_mask = df["donem"] == "egitim"
        df.loc[egitim_mask, HEDEF_HAM_SUTUNU] = np.where(
            np.arange(egitim_mask.sum()) % 2 == 0, 10.0, 20.0
        )
        df.loc[~egitim_mask, HEDEF_HAM_SUTUNU] = 900.0

        with tempfile.TemporaryDirectory() as tmp:
            yollar = _girdi_dosyalarini_hazirla(Path(tmp), df, karar_esigi=0.36)
            with (
                patch("ml.egit.kirli_agac_kontrolu", return_value=None),
                patch("ml.egit.git_sha_getir", return_value="abc123"),
            ):
                egit(**yollar)

            meta = json.loads(yollar["meta_yolu"].read_text(encoding="utf-8"))
            metrics = json.loads(yollar["metrics_yolu"].read_text(encoding="utf-8"))
            self.assertEqual(meta["hedef_esigi"], 20.0)
            self.assertEqual(metrics["hedef_esigi"], 20.0)
            self.assertEqual(metrics["test"]["pozitif_oran"], 1.0)

    def test_model_yalnizca_egitime_fit_edilir(self) -> None:
        df_1 = _sentetik_veri_olustur(np.random.default_rng(11), n_egitim=80, n_test=40)
        df_2 = df_1.copy()
        test_mask = df_2["donem"] == "test"
        # Hem test etiketlerini hem test ozelliklerini belirgin bicimde degistir.
        df_2.loc[test_mask, HEDEF_HAM_SUTUNU] = 999.0
        df_2.loc[test_mask, "sicaklik"] = 99.0
        df_2.loc[test_mask, "gecmis_fire_ort_k5"] = 88.0
        df_2.loc[test_mask, "gecmis_satis_ort_k5"] = 77.0
        df_2.loc[test_mask, "gecmis_gozlem_sayisi"] = 5
        df_2.loc[test_mask, "urun_adi"] = "YeniSentetikUrun"
        df_2.loc[test_mask, "hava_durumu"] = "Storm"

        ozellikler = ozellik_isimleri_getir()
        sabit_ornek = ozellikleri_sec(
            _sentetik_veri_olustur(np.random.default_rng(99), n_egitim=10, n_test=5),
            ozellikler,
        )

        with tempfile.TemporaryDirectory() as tmp:
            yollar_1 = _girdi_dosyalarini_hazirla(Path(tmp) / "m1", df_1, karar_esigi=0.36)
            yollar_2 = _girdi_dosyalarini_hazirla(Path(tmp) / "m2", df_2, karar_esigi=0.36)

            with (
                patch("ml.egit.kirli_agac_kontrolu", return_value=None),
                patch("ml.egit.git_sha_getir", return_value="abc123"),
            ):
                egit(**yollar_1)
                egit(**yollar_2)

            boru_1 = joblib.load(yollar_1["model_yolu"])
            boru_2 = joblib.load(yollar_2["model_yolu"])

            p1 = boru_1.predict_proba(sabit_ornek)
            p2 = boru_2.predict_proba(sabit_ornek)
            np.testing.assert_array_equal(p1, p2)

    def test_sinir_esitlik_pozitif_ve_karar_esigi_secimden_gelir(self) -> None:
        olasiliklar = np.array([0.359, 0.36, 0.40, 0.49, 0.50], dtype=np.float64)
        np.testing.assert_array_equal(
            _esik_ile_siniflandir(olasiliklar, 0.36),
            np.array([0, 1, 1, 1, 1]),
        )

        df = _sentetik_veri_olustur(np.random.default_rng(21), n_egitim=60, n_test=5)
        test_mask = df["donem"] == "test"
        df.loc[test_mask, HEDEF_HAM_SUTUNU] = np.array([10.0, 10.0, 50.0, 50.0, 50.0])
        df.loc[test_mask, "ref_fire_maliyeti"] = 7.0
        df.loc[test_mask, "ref_potansiyel_ciro_kaybi"] = 1000.0

        # Olasiliklar 0.36 esitligini ve 0.36-0.50 araligini (0.40, 0.49) icersin.
        sahte_olasilik = np.array([0.35, 0.36, 0.40, 0.49, 0.20], dtype=np.float64)

        def sahte_proba(boru, X):
            if len(X) == 5 and boru.named_steps["model"].__class__.__name__ != "DummyClassifier":
                return sahte_olasilik
            return np.zeros(len(X), dtype=np.float64)

        with tempfile.TemporaryDirectory() as tmp:
            yollar = _girdi_dosyalarini_hazirla(Path(tmp), df, karar_esigi=0.36)
            with (
                patch("ml.egit.kirli_agac_kontrolu", return_value=None),
                patch("ml.egit.git_sha_getir", return_value="abc123"),
                patch("ml.egit._pozitif_olasilik_al", side_effect=sahte_proba),
            ):
                egit(**yollar)

            metrics = json.loads(yollar["metrics_yolu"].read_text(encoding="utf-8"))
            cm = metrics["test"]["confusion_matrix"]
            # >= 0.36: [0, 1, 1, 1, 0] vs y_true=[0, 0, 1, 1, 1] -> tn=1, fp=1, fn=1, tp=2
            # (> 0.36 olsaydi fp=0; 0.50 olsaydi tp=0, fn=3)
            self.assertEqual(cm, {"tn": 1, "fp": 1, "fn": 1, "tp": 2})
            self.assertEqual(metrics["test"]["fn_ref_fire_maliyeti_toplam"], 7.0)
            self.assertEqual(metrics["test"]["fp_ref_potansiyel_ciro_kaybi_toplam"], 1000.0)

    def test_joblib_ayri_surecte_yuklenir_ve_none_gecmisli_tek_satir_calisir(self) -> None:
        df = _sentetik_veri_olustur(np.random.default_rng(33))
        ozellikler = ozellik_isimleri_getir()
        tek_satir = ozellikleri_sec(df.iloc[[0]], ozellikler).copy()
        tek_satir["urun_adi"] = "BilinmeyenUrun"
        tek_satir["gecmis_fire_ort_k5"] = pd.Series([None], index=tek_satir.index, dtype=object)
        tek_satir["gecmis_satis_ort_k5"] = pd.Series([None], index=tek_satir.index, dtype=object)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            yollar = _girdi_dosyalarini_hazirla(tmp_dir, df, karar_esigi=0.36)
            satir_yolu = tmp_dir / "tek_satir.pkl"
            tek_satir.to_pickle(satir_yolu)

            with (
                patch("ml.egit.kirli_agac_kontrolu", return_value=None),
                patch("ml.egit.git_sha_getir", return_value="abc123"),
            ):
                egit(**yollar)

            kod = (
                "import json, sys, joblib, numpy as np, pandas as pd; "
                "m = joblib.load(sys.argv[1]); "
                "X = pd.read_pickle(sys.argv[2]); "
                "p = m.predict_proba(X); "
                "print(json.dumps({'shape': list(p.shape), 'vals': p.tolist(), 'finite': bool(np.isfinite(p).all())}))"
            )
            sonuc = subprocess.run(
                [sys.executable, "-c", kod, str(yollar["model_yolu"]), str(satir_yolu)],
                cwd=PROJE_KOKU,
                capture_output=True,
                text=True,
                encoding="utf-8",
                check=True,
            )
            cikti = json.loads(sonuc.stdout.strip())
            self.assertEqual(cikti["shape"], [1, 2])
            self.assertTrue(cikti["finite"])
            vals = np.asarray(cikti["vals"], dtype=np.float64)
            self.assertTrue(((vals >= 0.0) & (vals <= 1.0)).all())
            self.assertAlmostEqual(float(vals.sum()), 1.0, places=6)

    def test_kirli_agac_kontrolu_gercek_git_deposu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "ml").mkdir()
            (repo / "contracts").mkdir()
            (repo / "data").mkdir()
            (repo / "ml" / "ornek.py").write_text("x = 1\n", encoding="utf-8")
            (repo / "contracts" / "a.json").write_text("{}\n", encoding="utf-8")
            (repo / "requirements.txt").write_text("numpy\n", encoding="utf-8")

            _git(repo, "init")
            _git(repo, "add", "ml/ornek.py", "contracts/a.json", "requirements.txt")
            _git(
                repo,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "-m",
                "ilk commit",
            )

            # 1) Temiz repo gecmeli.
            kirli_agac_kontrolu(repo)

            # 2) Yalnizca models/ ve reports/ kirliyken gecmeli.
            (repo / "models").mkdir()
            (repo / "reports").mkdir()
            (repo / "models" / "model.joblib").write_bytes(b"abc")
            (repo / "reports" / "metrics.json").write_text("{}\n", encoding="utf-8")
            kirli_agac_kontrolu(repo)

            # 3) ml/ altinda izlenmeyen dosya varken hata vermeli.
            izlenmeyen = repo / "ml" / "yeni.py"
            izlenmeyen.write_text("y = 2\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                kirli_agac_kontrolu(repo)
            izlenmeyen.unlink()
            kirli_agac_kontrolu(repo)

            # 4) ml/ altinda degistirilmis izlenen dosya varken hata vermeli.
            (repo / "ml" / "ornek.py").write_text("x = 999\n", encoding="utf-8")
            with self.assertRaises(RuntimeError):
                kirli_agac_kontrolu(repo)

    def test_egit_kirli_agacta_hicbir_cikti_yazmaz(self) -> None:
        df = _sentetik_veri_olustur(np.random.default_rng(55))
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            (repo / "ml").mkdir()
            (repo / "ml" / "a.py").write_text("a = 1\n", encoding="utf-8")
            _git(repo, "init")
            _git(repo, "add", "ml/a.py")
            _git(
                repo,
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.com",
                "commit",
                "-m",
                "ilk",
            )
            # ml/ altina izlenmeyen dosya ekle -> kirli agac.
            (repo / "ml" / "kirli.py").write_text("k = 1\n", encoding="utf-8")

            yollar = _girdi_dosyalarini_hazirla(repo, df, karar_esigi=0.36)
            with self.assertRaises(RuntimeError):
                egit(**yollar)

            self.assertFalse(yollar["model_yolu"].exists())
            self.assertFalse(yollar["meta_yolu"].exists())
            self.assertFalse(yollar["metrics_yolu"].exists())

    def test_gercek_models_dosyalari_varsa_tutarli(self) -> None:
        if not MODEL_YOLU.exists() or not META_YOLU.exists() or not METRICS_YOLU.exists():
            self.skipTest("Gercek models/ veya reports/metrics.json ciktilari henuz olusturulmamis.")

        ozellikler = ozellik_isimleri_getir()
        meta = json.loads(META_YOLU.read_text(encoding="utf-8"))
        validate_meta_json_contract(meta, ozellikler)

        metrics = json.loads(METRICS_YOLU.read_text(encoding="utf-8"))
        boru = joblib.load(MODEL_YOLU)

        df = veri_yukle()
        df_egitim, df_test = egitim_test_ayir(df)
        hedef_esigi = hedef_esigi_hesapla(df_egitim[HEDEF_HAM_SUTUNU])
        y_test = hedef_uret(df_test[HEDEF_HAM_SUTUNU], hedef_esigi).to_numpy(dtype=int)
        X_test = ozellikleri_sec(df_test, ozellikler)

        olasilik = _pozitif_olasilik_al(boru, X_test)
        tahmin = _esik_ile_siniflandir(olasilik, float(meta["karar_esigi"]))
        yeniden_f1 = float(f1_score(y_test, tahmin, zero_division=0))
        self.assertTrue(
            math.isclose(yeniden_f1, float(metrics["test"]["f1"]), rel_tol=0.0, abs_tol=1e-12)
        )


class TestGercekArtefaktAlanlari(unittest.TestCase):
    def test_meta_alanlari_veri_secim_ve_ortamla_tutarli(self) -> None:
        meta_yolu = PROJE_KOKU / "models" / "israf_risk_v1.meta.json"
        model_yolu = PROJE_KOKU / "models" / "israf_risk_v1.joblib"
        if not meta_yolu.exists() or not model_yolu.exists():
            self.skipTest("Gercek model dosyalari henuz yok.")
        meta = json.loads(meta_yolu.read_text(encoding="utf-8"))
        secim = json.loads((PROJE_KOKU / "reports" / "secim.json").read_text(encoding="utf-8"))
        metrik = json.loads((PROJE_KOKU / "reports" / "metrics.json").read_text(encoding="utf-8"))

        df = pd.read_parquet(PROJE_KOKU / "data" / "marts" / "fct_israf_risk_egitim.parquet")
        egitim = df[df["donem"] == "egitim"]
        hedef_esigi = float(egitim["hedef_ham_fire_orani"].quantile(0.75))

        self.assertEqual(meta["hedef_esigi"], hedef_esigi)
        self.assertEqual(metrik["hedef_esigi"], hedef_esigi)
        self.assertEqual(meta["karar_esigi"], secim["karar_esigi"])
        self.assertEqual(metrik["karar_esigi"], secim["karar_esigi"])
        self.assertEqual(meta["sklearn_version"], sklearn.__version__)
        self.assertEqual(meta["features"], ozellik_isimleri_getir())

        _, df_test = egitim_test_ayir(veri_yukle())
        test_tarihler = pd.to_datetime(df_test["siparis_tarihi"]).dt.date
        beklenen_test_araligi = {
            "baslangic": test_tarihler.min().isoformat(),
            "bitis": test_tarihler.max().isoformat(),
        }
        self.assertEqual(meta["test_tarih_araligi"], beklenen_test_araligi)
        self.assertEqual(meta["model_surumu"], MODEL_SURUMU)

        boru = joblib.load(model_yolu)
        parametreler = boru.named_steps["model"].get_params()
        for ad, deger in secim["parametreler"].items():
            self.assertEqual(parametreler[ad], deger)

        y_test = hedef_uret(df_test[HEDEF_HAM_SUTUNU], hedef_esigi).to_numpy(dtype=int)
        X_test = ozellikleri_sec(df_test, meta["features"])
        test_olasilik = _pozitif_olasilik_al(boru, X_test)
        test_tahmin = _esik_ile_siniflandir(test_olasilik, float(meta["karar_esigi"]))
        yeniden_recall = float(recall_score(y_test, test_tahmin, zero_division=0))
        yeniden_auc = float(roc_auc_score(y_test, test_olasilik))
        self.assertTrue(
            math.isclose(yeniden_recall, float(metrik["test"]["recall"]), rel_tol=0.0, abs_tol=1e-12)
        )
        self.assertTrue(
            math.isclose(yeniden_auc, float(metrik["test"]["roc_auc"]), rel_tol=0.0, abs_tol=1e-12)
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
