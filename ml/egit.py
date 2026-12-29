from __future__ import annotations

import io
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
from typing import Any

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.compose import ColumnTransformer
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer

from ml.degerlendirme import _pozitif_olasilik_al, model_olustur
from ml.pipeline import dummy_pipeline_olustur, pipeline_olustur
from ml.veri import (
    BEYAZ_LISTE_YOLU,
    HEDEF_HAM_SUTUNU,
    PARQUET_YOLU,
    PROJE_KOKU,
    egitim_test_ayir,
    hedef_esigi_hesapla,
    hedef_uret,
    ozellik_isimleri_getir,
    ozellikleri_sec,
    veri_yukle,
)

MODEL_SURUMU = "v1"
MAKS_MODEL_BOYUT_BAYT = 5 * 1024 * 1024
HEDEF_TANIMI = (
    "yuksek_israf_riski = 1 if hedef_ham_fire_orani >= hedef_esigi else 0 "
    "(hedef_esigi: egitim kumesi 75. yuzdelik)"
)

SECIM_YOLU = PROJE_KOKU / "reports" / "secim.json"
MODEL_COMPARISON_YOLU = PROJE_KOKU / "reports" / "model_comparison.csv"
ESIK_ANALIZI_YOLU = PROJE_KOKU / "reports" / "esik_analizi.csv"
MODEL_YOLU = PROJE_KOKU / "models" / "israf_risk_v1.joblib"
META_YOLU = PROJE_KOKU / "models" / "israf_risk_v1.meta.json"
METRICS_YOLU = PROJE_KOKU / "reports" / "metrics.json"

KONTROL_YOLLARI = ("ml", "contracts", "data", "requirements.txt")


def kirli_agac_kontrolu(proje_koku: Path | None = None) -> None:
    """ml/, contracts/, data/ ve requirements.txt altinda kirli veya izlenmeyen dosya varsa durur."""
    kok = PROJE_KOKU if proje_koku is None else Path(proje_koku)
    komut = [
        "git",
        "status",
        "--porcelain",
        "--untracked-files=all",
        "--",
        *KONTROL_YOLLARI,
    ]
    try:
        sonuc = subprocess.run(
            komut,
            cwd=kok,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"Git durumu kontrol edilemedi: {exc}") from exc

    if sonuc.returncode != 0:
        hata = sonuc.stderr.strip() or sonuc.stdout.strip()
        raise RuntimeError(f"Git durum kontrolu basarisiz (kod={sonuc.returncode}): {hata}")

    kirli_cikti = sonuc.stdout.strip()
    if kirli_cikti:
        raise RuntimeError(
            "Calisma agaci kirli; commit edilmemis veya izlenmeyen dosyalar bulundu:\n"
            f"{kirli_cikti}"
        )


def git_sha_getir(proje_koku: Path | None = None) -> str:
    """Mevcut Git commit SHA degerini (git rev-parse HEAD) dondurur."""
    kok = PROJE_KOKU if proje_koku is None else Path(proje_koku)
    try:
        sonuc = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=kok,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
    except OSError as exc:
        raise RuntimeError(f"git rev-parse HEAD calistirilamadi: {exc}") from exc

    if sonuc.returncode != 0:
        hata = sonuc.stderr.strip() or sonuc.stdout.strip()
        raise RuntimeError(f"git rev-parse HEAD basarisiz (kod={sonuc.returncode}): {hata}")

    sha = sonuc.stdout.strip()
    if not sha:
        raise RuntimeError("git rev-parse HEAD bos SHA dondurdu.")
    return sha


def _esik_ile_siniflandir(olasilik: np.ndarray, karar_esigi: float) -> np.ndarray:
    """olasilik >= karar_esigi kuraliyla 0/1 tahmin uretir (model.predict kullanmaz)."""
    return (np.asarray(olasilik, dtype=np.float64) >= float(karar_esigi)).astype(int)


def _bool_serisi(seri: pd.Series) -> pd.Series:
    return seri.astype(str).str.strip().str.lower().isin({"true", "1"})


def _tarih_araligi_sozluk(tarihler: pd.Series) -> dict[str, str]:
    ts = pd.to_datetime(tarihler).dt.date
    return {
        "baslangic": ts.min().isoformat(),
        "bitis": ts.max().isoformat(),
    }


def _main_modul_nesnesi_yok_dogrula(nesne: Any, yol: str = "pipeline") -> None:
    """Pipeline icinde __main__ modulunde tanimli sinif veya fonksiyon olmadigini dogrular."""
    if nesne is None or isinstance(nesne, (str, int, float, bool)):
        return

    if getattr(type(nesne), "__module__", None) == "__main__":
        raise RuntimeError(f"Pipeline icinde __main__ sinifi bulundu: {yol} -> {type(nesne).__name__}")

    if callable(nesne) and getattr(nesne, "__module__", None) == "__main__":
        raise RuntimeError(f"Pipeline icinde __main__ fonksiyonu bulundu: {yol} -> {nesne}")

    if isinstance(nesne, Pipeline):
        for ad, adim in nesne.steps:
            _main_modul_nesnesi_yok_dogrula(adim, f"{yol}.{ad}")
    elif isinstance(nesne, ColumnTransformer):
        donusturuculer = getattr(nesne, "transformers_", nesne.transformers)
        for oge in donusturuculer:
            ad, donusturucu = oge[0], oge[1]
            _main_modul_nesnesi_yok_dogrula(donusturucu, f"{yol}.{ad}")
    elif isinstance(nesne, FunctionTransformer):
        _main_modul_nesnesi_yok_dogrula(nesne.func, f"{yol}.func")
        _main_modul_nesnesi_yok_dogrula(nesne.inverse_func, f"{yol}.inverse_func")


def _cv_metriklerini_oku(
    model_comparison_yolu: Path,
    esik_analizi_yolu: Path,
    secim_model: str,
    secim_parametreler: dict[str, Any],
    karar_esigi: float,
) -> dict[str, float]:
    """model_comparison.csv ve esik_analizi.csv dosyalarindan CV metriklerini okur."""
    comp_df = pd.read_csv(model_comparison_yolu)
    secili_comp = comp_df[_bool_serisi(comp_df["secildi_mi"])]
    if len(secili_comp) != 1:
        raise ValueError(
            f"model_comparison.csv icinde tam 1 secildi_mi=True satiri bekleniyor, bulunan: {len(secili_comp)}"
        )
    comp_satir = secili_comp.iloc[0]
    if str(comp_satir["yontem"]) != "TimeSeriesSplit":
        raise ValueError(f"Secili model yontemi TimeSeriesSplit olmali, gelen: {comp_satir['yontem']}")
    if str(comp_satir["model"]) != secim_model:
        raise ValueError(
            f"model_comparison.csv secili model ({comp_satir['model']}) secim.json ({secim_model}) ile eslesmiyor."
        )
    if json.loads(str(comp_satir["parametreler"])) != secim_parametreler:
        raise ValueError("model_comparison.csv secili parametreleri secim.json ile eslesmiyor.")

    esik_df = pd.read_csv(esik_analizi_yolu)
    secili_esik_df = esik_df[
        (esik_df["senaryo"].astype(str) == "c") & _bool_serisi(esik_df["secili_mi"])
    ]
    if len(secili_esik_df) != 1:
        raise ValueError(
            "esik_analizi.csv icinde senaryo='c' ve secili_mi=True olan tam 1 satir bekleniyor, "
            f"bulunan: {len(secili_esik_df)}"
        )
    esik_satir = secili_esik_df.iloc[0]
    if not math.isclose(float(esik_satir["esik"]), karar_esigi, rel_tol=0.0, abs_tol=1e-9):
        raise ValueError(
            f"esik_analizi.csv esik ({esik_satir['esik']}) secim.json karar_esigi ({karar_esigi}) ile eslesmiyor."
        )

    tp = int(esik_satir["tp"])
    fp = int(esik_satir["fp"])
    fn = int(esik_satir["fn"])
    recall_karar = float(tp / (tp + fn)) if (tp + fn) > 0 else 0.0
    f1_karar = float((2 * tp) / (2 * tp + fp + fn)) if (2 * tp + fp + fn) > 0 else 0.0

    return {
        "f1_mean_esik_050": float(comp_satir["f1_mean"]),
        "recall_mean_esik_050": float(comp_satir["recall_mean"]),
        "f1_karar_esigi": f1_karar,
        "recall_karar_esigi": recall_karar,
    }


def _test_metrikleri_hesapla(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    y_proba: np.ndarray,
    ref_fire_maliyeti: np.ndarray,
    ref_potansiyel_ciro_kaybi: np.ndarray,
) -> dict[str, Any]:
    y_t = np.asarray(y_true, dtype=int)
    y_p = np.asarray(y_pred, dtype=int)
    p = np.asarray(y_proba, dtype=np.float64)
    fire = np.asarray(ref_fire_maliyeti, dtype=np.float64)
    ciro = np.asarray(ref_potansiyel_ciro_kaybi, dtype=np.float64)

    tn, fp, fn, tp = (int(v) for v in confusion_matrix(y_t, y_p, labels=[0, 1]).ravel())
    roc_auc = float(roc_auc_score(y_t, p)) if len(np.unique(y_t)) == 2 else None

    return {
        "satir_sayisi": int(len(y_t)),
        "pozitif_oran": float(y_t.mean()),
        "accuracy": float(accuracy_score(y_t, y_p)),
        "precision": float(precision_score(y_t, y_p, zero_division=0)),
        "recall": float(recall_score(y_t, y_p, zero_division=0)),
        "f1": float(f1_score(y_t, y_p, zero_division=0)),
        "roc_auc": roc_auc,
        "confusion_matrix": {"tn": tn, "fp": fp, "fn": fn, "tp": tp},
        "fn_ref_fire_maliyeti_toplam": float(fire[(y_t == 1) & (y_p == 0)].sum()),
        "fp_ref_potansiyel_ciro_kaybi_toplam": float(ciro[(y_t == 0) & (y_p == 1)].sum()),
    }


def egit(
    secim_yolu: Path | None = None,
    parquet_yolu: Path | None = None,
    beyaz_liste_yolu: Path | None = None,
    model_comparison_yolu: Path | None = None,
    esik_analizi_yolu: Path | None = None,
    model_yolu: Path | None = None,
    meta_yolu: Path | None = None,
    metrics_yolu: Path | None = None,
    proje_koku: Path | None = None,
) -> dict[str, Any]:
    """secim.json ile final modeli yalnizca egitimde egitir ve test donemini bir kez skorlar."""
    kok = PROJE_KOKU if proje_koku is None else Path(proje_koku)
    kirli_agac_kontrolu(kok)

    secim_dosya = SECIM_YOLU if secim_yolu is None else Path(secim_yolu)
    comp_dosya = MODEL_COMPARISON_YOLU if model_comparison_yolu is None else Path(model_comparison_yolu)
    esik_dosya = ESIK_ANALIZI_YOLU if esik_analizi_yolu is None else Path(esik_analizi_yolu)
    model_dosya = MODEL_YOLU if model_yolu is None else Path(model_yolu)
    meta_dosya = META_YOLU if meta_yolu is None else Path(meta_yolu)
    metrics_dosya = METRICS_YOLU if metrics_yolu is None else Path(metrics_yolu)
    parquet_dosya = PARQUET_YOLU if parquet_yolu is None else Path(parquet_yolu)
    beyaz_liste_dosya = BEYAZ_LISTE_YOLU if beyaz_liste_yolu is None else Path(beyaz_liste_yolu)

    secim = json.loads(secim_dosya.read_text(encoding="utf-8"))
    model_adi = str(secim["model"])
    parametreler = dict(secim["parametreler"])
    karar_esigi = float(secim["karar_esigi"])
    if not math.isfinite(karar_esigi) or not (0.0 <= karar_esigi <= 1.0):
        raise ValueError(f"Gecersiz karar_esigi: {karar_esigi}")

    cv_metrikleri = _cv_metriklerini_oku(
        model_comparison_yolu=comp_dosya,
        esik_analizi_yolu=esik_dosya,
        secim_model=model_adi,
        secim_parametreler=parametreler,
        karar_esigi=karar_esigi,
    )

    ozellikler = ozellik_isimleri_getir(beyaz_liste_dosya)
    df = veri_yukle(parquet_dosya)
    df_egitim, df_test = egitim_test_ayir(df)

    hedef_esigi = float(hedef_esigi_hesapla(df_egitim[HEDEF_HAM_SUTUNU]))
    y_egitim = hedef_uret(df_egitim[HEDEF_HAM_SUTUNU], hedef_esigi)
    y_test = hedef_uret(df_test[HEDEF_HAM_SUTUNU], hedef_esigi)

    X_egitim = ozellikleri_sec(df_egitim, ozellikler)
    X_test = ozellikleri_sec(df_test, ozellikler)

    boru = pipeline_olustur(model_olustur(model_adi, parametreler), ozellikler)
    boru.fit(X_egitim, y_egitim)

    _main_modul_nesnesi_yok_dogrula(boru)

    test_olasilik = _pozitif_olasilik_al(boru, X_test)
    test_tahmin = _esik_ile_siniflandir(test_olasilik, karar_esigi)

    ref_fire_test = df_test["ref_fire_maliyeti"].to_numpy(dtype=np.float64)
    ref_ciro_test = df_test["ref_potansiyel_ciro_kaybi"].to_numpy(dtype=np.float64)
    y_test_arr = y_test.to_numpy(dtype=int)

    model_test_metrikleri = _test_metrikleri_hesapla(
        y_true=y_test_arr,
        y_pred=test_tahmin,
        y_proba=test_olasilik,
        ref_fire_maliyeti=ref_fire_test,
        ref_potansiyel_ciro_kaybi=ref_ciro_test,
    )

    dummy_boru = dummy_pipeline_olustur(ozellikler)
    dummy_boru.fit(X_egitim, y_egitim)
    dummy_olasilik = _pozitif_olasilik_al(dummy_boru, X_test)
    dummy_tahmin = _esik_ile_siniflandir(dummy_olasilik, karar_esigi)
    dummy_test_metrikleri = _test_metrikleri_hesapla(
        y_true=y_test_arr,
        y_pred=dummy_tahmin,
        y_proba=dummy_olasilik,
        ref_fire_maliyeti=ref_fire_test,
        ref_potansiyel_ciro_kaybi=ref_ciro_test,
    )

    hep1_olasilik = np.ones(len(y_test_arr), dtype=np.float64)
    hep1_tahmin = np.ones(len(y_test_arr), dtype=int)
    hep1_test_metrikleri = _test_metrikleri_hesapla(
        y_true=y_test_arr,
        y_pred=hep1_tahmin,
        y_proba=hep1_olasilik,
        ref_fire_maliyeti=ref_fire_test,
        ref_potansiyel_ciro_kaybi=ref_ciro_test,
    )

    tampon = io.BytesIO()
    joblib.dump(boru, tampon, compress=3)
    model_bayt = tampon.getvalue()
    if len(model_bayt) >= MAKS_MODEL_BOYUT_BAYT:
        raise RuntimeError(
            f"Kaydedilen model 5 MB sinirini asiyor: {len(model_bayt)} bayt"
        )

    git_sha = git_sha_getir(kok)

    meta: dict[str, Any] = {
        "features": list(ozellikler),
        "hedef_esigi": float(hedef_esigi),
        "karar_esigi": float(karar_esigi),
        "egitim_tarih_araligi": _tarih_araligi_sozluk(df_egitim["siparis_tarihi"]),
        "test_tarih_araligi": _tarih_araligi_sozluk(df_test["siparis_tarihi"]),
        "sklearn_version": str(sklearn.__version__),
        "git_sha": str(git_sha),
        "model_surumu": MODEL_SURUMU,
        "hedef_tanimi": HEDEF_TANIMI,
        "python_version": str(platform.python_version()),
    }

    metrics: dict[str, Any] = {
        "model": model_adi,
        "parametreler": parametreler,
        "hedef_esigi": float(hedef_esigi),
        "karar_esigi": float(karar_esigi),
        "cv": cv_metrikleri,
        "test": model_test_metrikleri,
        "dummy": dummy_test_metrikleri,
        "hep_1": hep1_test_metrikleri,
    }

    model_dosya.parent.mkdir(parents=True, exist_ok=True)
    meta_dosya.parent.mkdir(parents=True, exist_ok=True)
    metrics_dosya.parent.mkdir(parents=True, exist_ok=True)

    model_dosya.write_bytes(model_bayt)
    meta_dosya.write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    metrics_dosya.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {"meta": meta, "metrics": metrics, "model_boyut_bayt": len(model_bayt)}


def main() -> int:
    sonuc = egit()
    print(f"Model kaydedildi ({sonuc['model_boyut_bayt']} bayt).")
    print(
        f"Test f1={sonuc['metrics']['test']['f1']:.6f}, "
        f"recall={sonuc['metrics']['test']['recall']:.6f}, "
        f"roc_auc={sonuc['metrics']['test']['roc_auc']}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
