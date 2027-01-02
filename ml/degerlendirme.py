from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import pandas as pd
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import StratifiedKFold, TimeSeriesSplit
from sklearn.tree import DecisionTreeClassifier

from ml.pipeline import pipeline_olustur
from ml.veri import (
    DONEM_SUTUNU,
    EGITIM_DONEMI,
    HEDEF_HAM_SUTUNU,
    PROJE_KOKU,
    egitim_test_ayir,
    hedef_esigi_hesapla,
    hedef_uret,
    ozellik_isimleri_getir,
    ozellikleri_sec,
    veri_yukle,
)

SATISLAR_PARQUET_YOLU = PROJE_KOKU / "data" / "marts" / "fct_satislar.parquet"
RAPOR_KLASORU = PROJE_KOKU / "reports"
EGITIM_BITIS_TARIHI = date(2024, 9, 30)

RANDOM_STATE = 42
N_SPLITS = 5
SADELIK_ESIGI = 0.005

DUMMY_MODEL_ADI = "DummyClassifier"
MODEL_SADELIK_SIRASI = {
    "LogisticRegression": 0,
    "DecisionTreeClassifier": 1,
    "RandomForestClassifier": 2,
}

ESIK_ALT = 0.05
ESIK_UST = 0.95
ESIK_ADIM = 0.01
ESIKLER = np.round(np.arange(ESIK_ALT, ESIK_UST + ESIK_ADIM / 2, ESIK_ADIM), 2)

ROC_AUC_UST_SINIR = 0.95
POZITIF_ORAN_ALT_SINIR = 0.10
POZITIF_ORAN_UST_SINIR = 0.90


class DurdurmaKuraliHatasi(RuntimeError):
    """Degerlendirme durdurma kurallarindan biri tetiklendiginde firlatilir."""


@dataclass(frozen=True)
class ModelAdayi:
    model: str
    parametreler: dict[str, Any]
    aday_mi: bool = True

    @property
    def anahtar(self) -> str:
        return json.dumps(self.parametreler, sort_keys=True, ensure_ascii=False)


def model_izgarasi_olustur() -> list[ModelAdayi]:
    """Kucuk, belgelenmis ve deterministik hiperparametre izgarasini dondurur."""
    adaylar: list[ModelAdayi] = [
        ModelAdayi(
            model=DUMMY_MODEL_ADI,
            parametreler={"strategy": "most_frequent"},
            aday_mi=False,
        )
    ]

    for c_deger in (0.1, 1.0, 10.0):
        adaylar.append(
            ModelAdayi(
                model="LogisticRegression",
                parametreler={
                    "C": c_deger,
                    "max_iter": 1000,
                    "random_state": RANDOM_STATE,
                },
            )
        )

    for max_depth in (3, 5, 8):
        for min_samples_leaf in (5, 20):
            adaylar.append(
                ModelAdayi(
                    model="DecisionTreeClassifier",
                    parametreler={
                        "max_depth": max_depth,
                        "min_samples_leaf": min_samples_leaf,
                        "random_state": RANDOM_STATE,
                    },
                )
            )

    for max_depth in (5, 8, 12):
        for min_samples_leaf in (5, 20):
            adaylar.append(
                ModelAdayi(
                    model="RandomForestClassifier",
                    parametreler={
                        "n_estimators": 200,
                        "max_depth": max_depth,
                        "min_samples_leaf": min_samples_leaf,
                        "random_state": RANDOM_STATE,
                        "n_jobs": 1,
                    },
                )
            )

    return adaylar


def model_olustur(model_adi: str, parametreler: dict[str, Any]):
    """Model adina ve parametrelere gore sklearn tahmincisini olusturur."""
    if model_adi == DUMMY_MODEL_ADI:
        return DummyClassifier(**parametreler)
    if model_adi == "LogisticRegression":
        return LogisticRegression(**parametreler)
    if model_adi == "DecisionTreeClassifier":
        return DecisionTreeClassifier(**parametreler)
    if model_adi == "RandomForestClassifier":
        return RandomForestClassifier(**parametreler)
    raise ValueError(f"Desteklenmeyen model adi: {model_adi}")


def egitim_donemi_dogrula(df: pd.DataFrame) -> None:
    """CV girdisinde donem sutununun var oldugunu ve yalnizca egitim donemi icerdigini dogrular."""
    if DONEM_SUTUNU not in df.columns:
        raise ValueError(
            f"'{DONEM_SUTUNU}' sutunu eksik; CV yalnizca '{EGITIM_DONEMI}' donemi ile calistirilabilir."
        )
    if df[DONEM_SUTUNU].isna().any():
        raise ValueError(f"'{DONEM_SUTUNU}' sutununda bos deger var; yalnizca '{EGITIM_DONEMI}' kabul edilir.")
    donemler = set(df[DONEM_SUTUNU].unique())
    gecersiz = donemler - {EGITIM_DONEMI}
    if gecersiz:
        raise ValueError(
            f"CV yalnizca '{EGITIM_DONEMI}' donemi ile calistirilabilir; gecersiz donemler: {sorted(gecersiz)}"
        )


def tarih_bazli_ts_bol(
    tarihler: pd.Series | np.ndarray,
    n_splits: int = N_SPLITS,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Sirali benzersiz tarihler uzerinde TimeSeriesSplit bolmeleri uretir.

    Ayni gunun tum satirlari ya train ya da validation katindadir; her fold'da
    max(train_tarih) < min(val_tarih) kosulu saglanir.
    """
    tarih_serisi = pd.to_datetime(pd.Series(tarihler)).dt.date.reset_index(drop=True)
    benzersiz_tarihler = np.array(sorted(tarih_serisi.unique()))
    if len(benzersiz_tarihler) <= n_splits:
        raise ValueError(
            f"Benzersiz tarih sayisi ({len(benzersiz_tarihler)}) n_splits ({n_splits}) degerinden buyuk olmalidir."
        )

    splitter = TimeSeriesSplit(n_splits=n_splits)
    bolmeler: list[tuple[np.ndarray, np.ndarray]] = []
    tarih_dizisi = tarih_serisi.to_numpy()

    for tr_tarih_idx, val_tarih_idx in splitter.split(benzersiz_tarihler):
        tr_tarih_kumesi = set(benzersiz_tarihler[tr_tarih_idx])
        val_tarih_kumesi = set(benzersiz_tarihler[val_tarih_idx])
        if max(tr_tarih_kumesi) >= min(val_tarih_kumesi):
            raise AssertionError("TimeSeriesSplit tarih sirasi ihlali.")

        train_idx = np.flatnonzero(np.isin(tarih_dizisi, list(tr_tarih_kumesi)))
        val_idx = np.flatnonzero(np.isin(tarih_dizisi, list(val_tarih_kumesi)))
        bolmeler.append((train_idx, val_idx))

    return bolmeler


def stratified_bol(
    y: pd.Series | np.ndarray,
    n_splits: int = N_SPLITS,
    random_state: int = RANDOM_STATE,
) -> list[tuple[np.ndarray, np.ndarray]]:
    """Karsilastirma amacli StratifiedKFold bolmeleri uretir."""
    y_arr = np.asarray(y)
    splitter = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=random_state)
    return [(tr, val) for tr, val in splitter.split(np.zeros(len(y_arr)), y_arr)]


def _pozitif_olasilik_al(boru, X: pd.DataFrame) -> np.ndarray:
    """Pipeline predict_proba ciktisindan pozitif sinif (1) olasiligini dondurur."""
    olasiliklar = boru.predict_proba(X)
    siniflar = list(boru.named_steps["model"].classes_)
    if 1 in siniflar:
        return np.asarray(olasiliklar[:, siniflar.index(1)], dtype=np.float64)
    return np.zeros(len(X), dtype=np.float64)


def _metrikleri_hesapla(y_true: np.ndarray, y_pred: np.ndarray, y_proba: np.ndarray) -> dict[str, float]:
    """Istenen bes temel degerlendirme metrigini hesaplar."""
    roc_auc = float(roc_auc_score(y_true, y_proba)) if len(np.unique(y_true)) == 2 else float("nan")
    return {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "roc_auc": roc_auc,
    }


def cv_degerlendir(
    df: pd.DataFrame,
    y: pd.Series | np.ndarray,
    ozellikler: list[str],
    yontem: str,
    adaylar: list[ModelAdayi],
    n_splits: int = N_SPLITS,
    random_state: int = RANDOM_STATE,
) -> tuple[pd.DataFrame, dict[tuple[str, str], tuple[np.ndarray, np.ndarray]]]:
    """Verilen CV yontemi ile tum aday modelleri egitim doneminde degerlendirir.

    Doner:
    - fold bazli metrik DataFrame'i
    - (model, parametreler_json) -> (oof_indices, oof_probas) sozlugu
    """
    egitim_donemi_dogrula(df)

    df_reset = df.reset_index(drop=True)
    y_arr = np.asarray(y, dtype=int)
    if len(df_reset) != len(y_arr):
        raise ValueError("df ve y uzunluklari eslesmiyor.")

    X = ozellikleri_sec(df_reset, ozellikler)
    tarih_serisi = pd.to_datetime(df_reset["siparis_tarihi"]).dt.date

    if yontem == "TimeSeriesSplit":
        bolmeler = tarih_bazli_ts_bol(tarih_serisi, n_splits=n_splits)
    elif yontem == "StratifiedKFold":
        bolmeler = stratified_bol(y_arr, n_splits=n_splits, random_state=random_state)
    else:
        raise ValueError(f"Desteklenmeyen CV yontemi: {yontem}")

    satirlar: list[dict[str, Any]] = []
    oof_haritasi: dict[tuple[str, str], tuple[np.ndarray, np.ndarray]] = {}

    for aday in adaylar:
        oof_idx_listesi: list[np.ndarray] = []
        oof_olasilik_listesi: list[np.ndarray] = []

        for fold_no, (tr_idx, val_idx) in enumerate(bolmeler, start=1):
            boru = pipeline_olustur(model_olustur(aday.model, aday.parametreler), ozellikler)
            boru.fit(X.iloc[tr_idx], y_arr[tr_idx])

            y_pred = np.asarray(boru.predict(X.iloc[val_idx]), dtype=int)
            y_proba = _pozitif_olasilik_al(boru, X.iloc[val_idx])
            metrikler = _metrikleri_hesapla(y_arr[val_idx], y_pred, y_proba)

            oof_idx_listesi.append(val_idx)
            oof_olasilik_listesi.append(y_proba)

            satir: dict[str, Any] = {
                "yontem": yontem,
                "model": aday.model,
                "parametreler": aday.anahtar,
                "aday_mi": aday.aday_mi,
                "fold": fold_no,
                "n_train": int(len(tr_idx)),
                "n_val": int(len(val_idx)),
            }
            if yontem == "TimeSeriesSplit":
                satir["train_baslangic"] = tarih_serisi.iloc[tr_idx].min().isoformat()
                satir["train_bitis"] = tarih_serisi.iloc[tr_idx].max().isoformat()
                satir["val_baslangic"] = tarih_serisi.iloc[val_idx].min().isoformat()
                satir["val_bitis"] = tarih_serisi.iloc[val_idx].max().isoformat()
            else:
                satir["train_baslangic"] = ""
                satir["train_bitis"] = ""
                satir["val_baslangic"] = ""
                satir["val_bitis"] = ""

            satir.update(metrikler)
            satirlar.append(satir)

        oof_haritasi[(aday.model, aday.anahtar)] = (
            np.concatenate(oof_idx_listesi),
            np.concatenate(oof_olasilik_listesi),
        )

    return pd.DataFrame(satirlar), oof_haritasi


def cv_ozet_olustur(cv_df: pd.DataFrame) -> pd.DataFrame:
    """Fold bazli sonuclardan yontem/model/parametre bazli ortalama ve std tablosu uretir."""
    metrik_sutunlari = ["accuracy", "precision", "recall", "f1", "roc_auc"]
    gruplar = cv_df.groupby(["yontem", "model", "parametreler", "aday_mi"], sort=True)

    ozet_satirlar: list[dict[str, Any]] = []
    for (yontem, model, parametreler, aday_mi), grp in gruplar:
        satir: dict[str, Any] = {
            "yontem": yontem,
            "model": model,
            "parametreler": parametreler,
            "aday_mi": bool(aday_mi),
        }
        for metrik in metrik_sutunlari:
            satir[f"{metrik}_mean"] = float(grp[metrik].mean())
            satir[f"{metrik}_std"] = float(grp[metrik].std(ddof=1))
        ozet_satirlar.append(satir)

    ozet_df = pd.DataFrame(ozet_satirlar)
    return ozet_df.sort_values(
        ["yontem", "f1_mean", "roc_auc_mean", "model", "parametreler"],
        ascending=[True, False, False, True, True],
        kind="mergesort",
    ).reset_index(drop=True)


def _karmasiklik_anahtari(model_adi: str, parametreler: dict[str, Any]) -> tuple[float, ...]:
    """Ayni model ailesi icinde en sade hiperparametreyi one alan siralama anahtari."""
    if model_adi == "LogisticRegression":
        return (float(parametreler["C"]),)
    if model_adi == "DecisionTreeClassifier":
        return (float(parametreler["max_depth"]), -float(parametreler["min_samples_leaf"]))
    if model_adi == "RandomForestClassifier":
        return (
            float(parametreler["max_depth"]),
            -float(parametreler["min_samples_leaf"]),
            float(parametreler["n_estimators"]),
        )
    return (0.0,)


def model_sec(ozet_df: pd.DataFrame) -> pd.Series:
    """TimeSeriesSplit ortalama f1 uzerinden sadelik kuraliyla en iyi aday modeli secer."""
    adaylar = ozet_df[
        (ozet_df["yontem"] == "TimeSeriesSplit") & (ozet_df["aday_mi"] == True)  # noqa: E712
    ].copy()
    if adaylar.empty:
        raise ValueError("Secim icin aday model bulunamadi.")

    en_iyi_f1 = float(adaylar["f1_mean"].max())
    yakin = adaylar[en_iyi_f1 - adaylar["f1_mean"] < SADELIK_ESIGI].copy()

    def sira_anahtari(row: pd.Series) -> tuple[int, tuple[float, ...], float]:
        params = json.loads(row["parametreler"])
        return (
            MODEL_SADELIK_SIRASI[row["model"]],
            _karmasiklik_anahtari(row["model"], params),
            -float(row["f1_mean"]),
        )

    secim_indeksi = min(yakin.index, key=lambda idx: sira_anahtari(yakin.loc[idx]))
    return yakin.loc[secim_indeksi]


def fn_bedeli_hesapla(y_egitim: pd.Series | np.ndarray, ref_fire_maliyeti: pd.Series | np.ndarray) -> float:
    """Egitim donemi pozitif satirlarinin ortalama ref_fire_maliyeti degerini dondurur."""
    y_arr = np.asarray(y_egitim, dtype=int)
    maliyet_arr = np.asarray(ref_fire_maliyeti, dtype=np.float64)
    if len(y_arr) != len(maliyet_arr):
        raise ValueError("y_egitim ve ref_fire_maliyeti uzunluklari eslesmiyor.")
    if np.isnan(maliyet_arr).any():
        raise ValueError("ref_fire_maliyeti bos deger iceremez.")

    pozitif = maliyet_arr[y_arr == 1]
    if pozitif.size == 0:
        raise ValueError("FN bedeli hesaplamak icin egitim doneminde pozitif satir yok.")

    fn_bedeli = float(pozitif.mean())
    if not np.isfinite(fn_bedeli) or fn_bedeli <= 0.0:
        raise ValueError(f"Gecersiz FN bedeli: {fn_bedeli}")
    return fn_bedeli


def fp_bedeli_hesapla(
    satislar_parquet_yolu: Path | None = None,
    bitis_tarihi: date = EGITIM_BITIS_TARIHI,
) -> float:
    """2024-09-30 dahil satislar uzerinden ortalama (satis_fiyati - birim_maliyet) hesaplar."""
    dosya = SATISLAR_PARQUET_YOLU if satislar_parquet_yolu is None else Path(satislar_parquet_yolu)
    if not dosya.exists():
        raise FileNotFoundError(f"Satislar parquet dosyasi bulunamadi: {dosya}")

    df = pd.read_parquet(dosya, columns=["siparis_tarihi", "satis_fiyati", "birim_maliyet"])
    tarihler = pd.to_datetime(df["siparis_tarihi"]).dt.date
    filt = df[tarihler <= bitis_tarihi]
    if filt.empty:
        raise ValueError(f"{bitis_tarihi.isoformat()} ve oncesi icin satis satiri bulunamadi.")

    marj = (filt["satis_fiyati"].astype(np.float64) - filt["birim_maliyet"].astype(np.float64)).to_numpy()
    if np.isnan(marj).any():
        raise ValueError("Satis marji hesabinda bos deger bulundu.")

    fp_bedeli = float(marj.mean())
    if not np.isfinite(fp_bedeli) or fp_bedeli <= 0.0:
        raise ValueError(f"Gecersiz FP bedeli: {fp_bedeli}")
    return fp_bedeli


def esik_tablosu_olustur(
    y_true: np.ndarray,
    y_proba: np.ndarray,
    maliyet_orani: float,
    senaryo: str = "c",
    ref_fire_maliyeti: np.ndarray | None = None,
    ref_potansiyel_ciro_kaybi: np.ndarray | None = None,
    esikler: np.ndarray | None = None,
) -> tuple[float, pd.DataFrame]:
    """OOF olasiliklari uzerinde toplam maliyeti (c*FN + 1*FP) en kucuk yapan esigi secer."""
    y_arr = np.asarray(y_true, dtype=int)
    p_arr = np.asarray(y_proba, dtype=np.float64)
    if len(y_arr) != len(p_arr):
        raise ValueError("y_true ve y_proba uzunluklari eslesmiyor.")
    if y_arr.size == 0:
        raise ValueError("Esik secimi icin veri bos olamaz.")
    if not np.isfinite(maliyet_orani) or maliyet_orani <= 0.0:
        raise ValueError(f"maliyet_orani pozitif ve sonlu olmalidir: {maliyet_orani}")

    esik_dizisi = ESIKLER if esikler is None else np.asarray(esikler, dtype=np.float64)
    esik_dizisi = np.sort(esik_dizisi)

    ref_fire = None if ref_fire_maliyeti is None else np.asarray(ref_fire_maliyeti, dtype=np.float64)
    ref_ciro = None if ref_potansiyel_ciro_kaybi is None else np.asarray(ref_potansiyel_ciro_kaybi, dtype=np.float64)

    satirlar: list[dict[str, Any]] = []
    for esik in esik_dizisi:
        y_pred = (p_arr >= esik).astype(int)
        tp = int(np.sum((y_arr == 1) & (y_pred == 1)))
        fp = int(np.sum((y_arr == 0) & (y_pred == 1)))
        tn = int(np.sum((y_arr == 0) & (y_pred == 0)))
        fn = int(np.sum((y_arr == 1) & (y_pred == 0)))

        toplam_maliyet = float(maliyet_orani) * fn + 1.0 * fp
        pozitif_oran = float(y_pred.mean())

        fn_fire_toplam = float(ref_fire[(y_arr == 1) & (y_pred == 0)].sum()) if ref_fire is not None else float("nan")
        fp_ciro_toplam = float(ref_ciro[(y_arr == 0) & (y_pred == 1)].sum()) if ref_ciro is not None else float("nan")

        satirlar.append(
            {
                "senaryo": senaryo,
                "maliyet_orani": float(maliyet_orani),
                "esik": float(esik),
                "tp": tp,
                "fp": fp,
                "tn": tn,
                "fn": fn,
                "pozitif_tahmin_orani": pozitif_oran,
                "toplam_maliyet": toplam_maliyet,
                "fn_ref_fire_maliyeti_toplam": fn_fire_toplam,
                "fp_ref_potansiyel_ciro_kaybi_toplam": fp_ciro_toplam,
                "secili_mi": False,
            }
        )

    tablo = pd.DataFrame(satirlar)
    en_iyi_idx = int(tablo["toplam_maliyet"].idxmin())
    tablo.loc[en_iyi_idx, "secili_mi"] = True
    secili_esik = float(tablo.loc[en_iyi_idx, "esik"])
    return secili_esik, tablo


def _varsayimlar_md_olustur(
    hedef_esigi: float,
    secilen: pd.Series,
    dummy: pd.Series,
    fn_bedeli: float,
    fp_bedeli: float,
    maliyet_orani: float,
    karar_esigi: float,
    oof_satir_sayisi: int,
    egitim_satir_sayisi: int,
    duyarlilik_ozeti: list[dict[str, Any]],
    durdurma_nedenleri: list[str],
    y_oof: np.ndarray,
    oof_proba: np.ndarray,
    ozet_df: pd.DataFrame,
    hep1_fold_f1_ort: float | None = None,
) -> str:
    """reports/varsayimlar.md icerigini zaman damgasiz uretir; tum sayilar veriden hesaplanir."""
    secili_satir_c = next(item for item in duyarlilik_ozeti if item["senaryo"] == "c")

    y_oof_arr = np.asarray(y_oof, dtype=int)
    p_oof_arr = np.asarray(oof_proba, dtype=np.float64)
    y_oof_pred = (p_oof_arr >= karar_esigi).astype(int)

    tp_c = int(secili_satir_c["tp"])
    fp_c = int(secili_satir_c["fp"])
    fn_c = int(secili_satir_c["fn"])
    precision_c = float(tp_c / (tp_c + fp_c)) if (tp_c + fp_c) > 0 else 0.0
    recall_c = float(tp_c / (tp_c + fn_c)) if (tp_c + fn_c) > 0 else 0.0
    poz_oran_c = float(secili_satir_c["pozitif_tahmin_orani"])
    fp_tahmini_maliyet_c = float(fp_c * fp_bedeli)

    model_oof_f1_c = float(f1_score(y_oof_arr, y_oof_pred, zero_division=0))
    hep1_oof_f1 = float(f1_score(y_oof_arr, np.ones_like(y_oof_arr), zero_division=0))
    hep1_oof_fp = int(np.sum(y_oof_arr == 0))
    hep1_oof_maliyet = float(hep1_oof_fp)
    model_oof_maliyet_c = float(secili_satir_c["toplam_maliyet"])
    oof_f1_fark = model_oof_f1_c - hep1_oof_f1
    oof_maliyet_fark = model_oof_maliyet_c - hep1_oof_maliyet

    esik_degerleri = [float(item["esik"]) for item in duyarlilik_ozeti]
    poz_oran_degerleri = [float(item["pozitif_tahmin_orani"]) for item in duyarlilik_ozeti]
    min_esik = min(esik_degerleri)
    max_esik = max(esik_degerleri)
    esik_oynama = max_esik - min_esik
    min_poz_oran = min(poz_oran_degerleri)
    max_poz_oran = max(poz_oran_degerleri)
    poz_oran_oynama = max_poz_oran - min_poz_oran

    ts_adaylar = ozet_df[
        (ozet_df["yontem"] == "TimeSeriesSplit") & (ozet_df["aday_mi"] == True)  # noqa: E712
    ].sort_values(["f1_mean", "roc_auc_mean", "model", "parametreler"], ascending=[False, False, True, True])
    en_iyi_satir = ts_adaylar.iloc[0]
    secilen_en_iyi_f1_fark = float(secilen["f1_mean"]) - float(en_iyi_satir["f1_mean"])

    ts_daha_yuksek_auc = ozet_df[
        (ozet_df["yontem"] == "TimeSeriesSplit")
        & (ozet_df["aday_mi"] == True)  # noqa: E712
        & (ozet_df["roc_auc_mean"] > float(secilen["roc_auc_mean"]))
    ].sort_values(["roc_auc_mean", "f1_mean", "model", "parametreler"], ascending=[False, False, True, True])

    satirlar = [
        "# Varsayımlar, Maliyet Duyarlılığı ve Sınırlılıklar (PR 2)",
        "",
        "## 1. Kapsam",
        "- Bu rapor yalnızca `donem='egitim'` verisi ve `TimeSeriesSplit(5)` (sıralı benzersiz tarihler üzerinde) ile üretilmiştir.",
        "- `donem='test'` satırları eğitime, CV'ye, hedef eşiğine ve karar eşiğine girmez ve bu aşamada skorlanmamıştır; veri dosyası yüklendikten sonra dönem ayrımıyla dışarıda bırakılır.",
        f"- Eğitim dönemi toplam satır sayısı: `{egitim_satir_sayisi}`",
        f"- `TimeSeriesSplit` fold dışı (OOF) değerlendirilen satır sayısı: `{oof_satir_sayisi}`",
        f"- Eğitim döneminden hesaplanan `hedef_esigi`: `{hedef_esigi}`",
        "",
        "## 2. Seçilen Model ve Taban Çizgisi (`TimeSeriesSplit`)",
        f"- Seçilen model: `{secilen['model']}` (`{secilen['parametreler']}`)",
        f"- Seçim kuralı: En yüksek `TimeSeriesSplit` `f1_mean` değeri `{en_iyi_satir['model']}` (`{en_iyi_satir['parametreler']}`) "
        f"modeline aittir (`f1_mean = {float(en_iyi_satir['f1_mean']):.6f}`); en iyiye farkı `{SADELIK_ESIGI}` değerinden küçük adaylar "
        f"arasından en sade model seçilmiştir (seçilen modelin en iyiden `f1_mean` farkı: `{secilen_en_iyi_f1_fark:+.6f}`).",
        f"- Seçilen model `f1_mean` (varsayılan `0.50` eşiğinde): `{secilen['f1_mean']:.6f}` (`std`: `{secilen['f1_std']:.6f}`)",
        f"- Seçilen model `roc_auc_mean`: `{secilen['roc_auc_mean']:.6f}` (`std`: `{secilen['roc_auc_std']:.6f}`)",
        f"- `DummyClassifier` (`most_frequent`, hep 0) `f1_mean`: `{dummy['f1_mean']:.6f}` (`std`: `{dummy['f1_std']:.6f}`)",
        f"- `DummyClassifier` (`most_frequent`, hep 0) `roc_auc_mean`: `{dummy['roc_auc_mean']:.6f}` (`std`: `{dummy['roc_auc_std']:.6f}`)",
        f"- Aynı OOF satırlarında **hep 1** tahmini: `f1 = {hep1_oof_f1:.6f}`, `maliyet (c*FN + FP) = {hep1_oof_maliyet:.2f}` (`FP = {hep1_oof_fp}`, `FN = 0`).",
        f"- Seçilen eşikte (`{karar_esigi:.2f}`) modelin OOF `f1` değeri `{model_oof_f1_c:.6f}` (hep 1'e fark: `{oof_f1_fark:+.6f}`); "
        f"OOF maliyeti `{model_oof_maliyet_c:.2f}` (hep 1'e fark: `{oof_maliyet_fark:+.2f}`).",
    ]

    if hep1_fold_f1_ort is not None:
        satirlar.append(
            f"- Varsayılan `0.50` eşiğinde fold ortalama **hep 1** `f1 = {hep1_fold_f1_ort:.6f}` "
            f"(modelin `f1_mean` farkı: `{float(secilen['f1_mean']) - hep1_fold_f1_ort:+.6f}`)."
        )

    satirlar.extend(
        [
            "- `StratifiedKFold(5, shuffle=True, random_state=42)` sonuçları yalnızca karşılaştırma amaçlıdır; model seçiminde ve eşik hesabında kullanılmamıştır.",
            "",
            "## 3. Maliyet Tahmini ve `[VARSAYIM]`",
            "- **FN bedeli (`fn_bedeli`):** Eğitim döneminde `y == 1` satırlarının ortalama `ref_fire_maliyeti` değeri: "
            f"`{fn_bedeli:.6f}`",
            "- **`[VARSAYIM]` FN bedeli:** Kaçırılan yüksek riskli satırın (`FN`) ortalama `ref_fire_maliyeti` kadar maliyet doğurduğu varsayılmaktadır; gerçek operasyonel müdahalenin fireyi hangi oranda önlediği veriyle doğrulanmamıştır.",
            "- **FP bedeli (`fp_bedeli`):** `data/marts/fct_satislar.parquet` içinde `siparis_tarihi <= 2024-09-30` (dahil) satırlarında ortalama `satis_fiyati - birim_maliyet`: "
            f"`{fp_bedeli:.6f}`",
            "- **Maliyet oranı (`c = FN / FP`):** " f"`{maliyet_orani:.6f}`",
            "- **`[VARSAYIM]` Bir adet az üretim:** Yanlış alarm (`FP`) durumunda üretimin 1 adet azaltıldığı ve 1 adet satış marjının (`satis_fiyati - birim_maliyet`) kaybedildiği varsayılmaktadır. Gerçek operasyonel tepki (üretim kesintisi miktarı, stok devri, müşteri kaybı) veriyle doğrudan sınanamamaktadır.",
            "- **`ref_*` sütunları:** `ref_fire_maliyeti` ve `ref_potansiyel_ciro_kaybi` modele hiçbir aşamada özellik olarak verilmemiştir.",
            "- **Önemli ayrım (`FP_ciro`):** `FP_ciro` (`ref_potansiyel_ciro_kaybi` toplamı) gerçek FP maliyeti değildir, eşik hesabında kullanılmaz ve `FN_fire` (`ref_fire_maliyeti` toplamı) ile doğrudan karşılaştırılamaz. "
            f"Eşik hesabında kullanılan birim FP bedeli varsayımının (`fp_bedeli`) `c` senaryosundaki karşılığı `FP * fp_bedeli = {fp_c} * {fp_bedeli:.6f} = {fp_tahmini_maliyet_c:.2f}` değeridir.",
            "",
            "## 4. `c/2`, `c`, `2c` Duyarlılık Tablosu (Yalnızca OOF Satırları)",
            "- Tahmin kuralı: `olasilik >= karar_esigi`.",
            "- Aşağıdaki `FN` ve `FP` referans tutar toplamları **yalnızca `TimeSeriesSplit` fold dışı (OOF) satırlarını** (`"
            f"{oof_satir_sayisi}` satır) kapsar; tüm eğitim dönemini kapsamaz.",
            "",
            "| Senaryo | Maliyet Oranı | En İyi Eşik | TP | FP | TN | FN | Pozitif Tahmin Oranı | Toplam Maliyet (`c*FN + FP`) | FN `ref_fire_maliyeti` Toplamı (OOF) | FP `ref_potansiyel_ciro_kaybi` Toplamı (OOF) |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )

    for item in duyarlilik_ozeti:
        satirlar.append(
            f"| `{item['senaryo']}` | {item['maliyet_orani']:.6f} | {item['esik']:.2f} | "
            f"{item['tp']} | {item['fp']} | {item['tn']} | {item['fn']} | "
            f"{item['pozitif_tahmin_orani']:.4f} | {item['toplam_maliyet']:.2f} | "
            f"{item['fn_ref_fire_maliyeti_toplam']:.2f} | {item['fp_ref_potansiyel_ciro_kaybi_toplam']:.2f} |"
        )

    satirlar.extend(
        [
            "",
            f"- Seçilen `karar_esigi` (`c` senaryosu): `{karar_esigi:.2f}`",
            f"- Seçilen eşikte (`c`) performans ve alarm yükü: riskli işaretlenen satır oranı **`{poz_oran_c:.4f}` (`%{poz_oran_c * 100:.2f}`)**, "
            f"`precision = {precision_c:.4f}`, `recall = {recall_c:.4f}` (`TP = {tp_c}`, `FP = {fp_c}`, `FN = {fn_c}`).",
            f"- **İş açısından anlamı (alarm yükü):** Her 100 mağaza × ürün × gün gözleminin yaklaşık `{poz_oran_c * 100:.1f}` tanesi yüksek israf riskli olarak işaretlenir; "
            f"bu alarmların yaklaşık `%{precision_c * 100:.1f}`'i gerçek pozitif, yaklaşık `%{(1.0 - precision_c) * 100:.1f}`'i yanlış alarmdır "
            f"(gerçek risklerin yaklaşık `%{recall_c * 100:.1f}`'i yakalanır).",
            f"- **Maliyet duyarlılığı oynaklığı (`c/2`, `c`, `2c`):** En iyi eşik `{min_esik:.2f}` ile `{max_esik:.2f}` arasında "
            f"`{esik_oynama:.2f}` birim oynamaktadır; buna karşılık riskli işaretlenen satır oranı "
            f"`%{min_poz_oran * 100:.2f}` ile `%{max_poz_oran * 100:.2f}` arasında `{(poz_oran_oynama * 100):.2f}` yüzde puan değişmektedir.",
            f"- `c` senaryosu OOF kaçırılan israf (`FN`) toplam `ref_fire_maliyeti`: `{secili_satir_c['fn_ref_fire_maliyeti_toplam']:.2f}`",
            f"- `c` senaryosu OOF yanlış alarm (`FP`) toplam `ref_potansiyel_ciro_kaybi` (yorum amaçlı, eşik hesabında kullanılmaz): `{secili_satir_c['fp_ref_potansiyel_ciro_kaybi_toplam']:.2f}`",
            "",
            "## 5. `ROC-AUC` Karşılaştırması ve Sınırlılıklar",
        ]
    )

    if not ts_daha_yuksek_auc.empty:
        satirlar.append(
            f"- `TimeSeriesSplit` ortalama `roc_auc` değeri seçilen modelden (`{float(secilen['roc_auc_mean']):.6f}`) daha yüksek **`{len(ts_daha_yuksek_auc)}` aday model** vardır; "
            "seçim ölçütü `f1_mean` olduğu için bu modeller seçilmemiştir:"
        )
        for _, row in ts_daha_yuksek_auc.iterrows():
            auc_fark = float(row["roc_auc_mean"]) - float(secilen["roc_auc_mean"])
            f1_fark = float(row["f1_mean"]) - float(secilen["f1_mean"])
            satirlar.append(
                f"  - `{row['model']}` (`{row['parametreler']}`): `roc_auc_mean = {float(row['roc_auc_mean']):.6f}` "
                f"(fark `{auc_fark:+.6f}`), `f1_mean = {float(row['f1_mean']):.6f}` (fark `{f1_fark:+.6f}`)."
            )
    else:
        satirlar.append(
            f"- `TimeSeriesSplit` ortalama `roc_auc` değeri seçilen modelden (`{float(secilen['roc_auc_mean']):.6f}`) daha yüksek başka aday model yoktur."
        )

    satirlar.extend(
        [
            "- **Eşik uyuşmazlığı sınırlılığı:** Aday modeller varsayılan `0.50` olasılık eşiğindeki `f1_mean` skoruna göre seçilmekte, `karar_esigi` ise sonrasında maliyet fonksiyonuyla belirlenmektedir. Bu nedenle sıralama gücü (`roc_auc`) daha yüksek olan bir model, `0.50`'deki `f1_mean` farkı nedeniyle elenmiş olabilir.",
            "- Hiperparametre seçimi, model seçimi ve `karar_esigi` seçimi aynı `TimeSeriesSplit(5)` CV çıktıları üzerinde yapıldığı için raporlanan skorlar iyimser (optimistic bias) olabilir.",
            "- `hedef_esigi` doğrulama katları dahil tüm eğitim döneminden (`donem='egitim'`) hesaplanmaktadır.",
            "- `TimeSeriesSplit` yapısında ilk eğitim bloğundaki satırlar hiçbir doğrulama katında yer almaz; OOF metrikleri ve `ref_*` tutar toplamları yalnızca doğrulama katlarına giren satırları kapsar.",
            "- Pozitif sınıf ve `uretilen_adet` ilişkisi (`contracts/KARARLAR.md` §7) nedeniyle model dolaylı sinyaller öğrenebilir; hedef ve özellikler v1 sözleşmesi gereği değiştirilmemiştir.",
        ]
    )

    if durdurma_nedenleri:
        satirlar.extend(["", "## 6. Tetiklenen Durdurma Kuralları"])
        for neden in durdurma_nedenleri:
            satirlar.append(f"- {neden}")
        satirlar.append("- Durdurma kuralı tetiklendiği için `reports/secim.json` yazılmamıştır.")

    return "\n".join(satirlar) + "\n"


def calistir(
    parquet_yolu: Path | None = None,
    satislar_parquet_yolu: Path | None = None,
    beyaz_liste_yolu: Path | None = None,
    rapor_klasoru: Path | None = None,
) -> dict[str, Any]:
    """PR 2 model kiyasi ve karar esigi surecini yalnizca egitim donemiyle calistirir."""
    ozellikler = ozellik_isimleri_getir(beyaz_liste_yolu)
    df = veri_yukle(parquet_yolu)
    df_egitim, _ = egitim_test_ayir(df)
    del df

    egitim_donemi_dogrula(df_egitim)

    hedef_esigi = hedef_esigi_hesapla(df_egitim[HEDEF_HAM_SUTUNU])
    y_egitim = hedef_uret(df_egitim[HEDEF_HAM_SUTUNU], hedef_esigi)

    adaylar = model_izgarasi_olustur()

    ts_df, ts_oof = cv_degerlendir(
        df=df_egitim,
        y=y_egitim,
        ozellikler=ozellikler,
        yontem="TimeSeriesSplit",
        adaylar=adaylar,
        n_splits=N_SPLITS,
        random_state=RANDOM_STATE,
    )
    skf_df, _ = cv_degerlendir(
        df=df_egitim,
        y=y_egitim,
        ozellikler=ozellikler,
        yontem="StratifiedKFold",
        adaylar=adaylar,
        n_splits=N_SPLITS,
        random_state=RANDOM_STATE,
    )

    cv_df = pd.concat([ts_df, skf_df], ignore_index=True)
    ozet_df = cv_ozet_olustur(cv_df)

    secilen = model_sec(ozet_df)
    ozet_df["secildi_mi"] = (
        (ozet_df["yontem"] == "TimeSeriesSplit")
        & (ozet_df["model"] == secilen["model"])
        & (ozet_df["parametreler"] == secilen["parametreler"])
    )

    dummy_satir = ozet_df[
        (ozet_df["yontem"] == "TimeSeriesSplit") & (ozet_df["model"] == DUMMY_MODEL_ADI)
    ].iloc[0]

    secilen_anahtar = (str(secilen["model"]), str(secilen["parametreler"]))
    oof_idx, oof_proba = ts_oof[secilen_anahtar]
    y_oof = y_egitim.to_numpy(dtype=int)[oof_idx]
    ref_fire_oof = df_egitim["ref_fire_maliyeti"].to_numpy(dtype=np.float64)[oof_idx]
    ref_ciro_oof = df_egitim["ref_potansiyel_ciro_kaybi"].to_numpy(dtype=np.float64)[oof_idx]

    fn_bedeli = fn_bedeli_hesapla(y_egitim, df_egitim["ref_fire_maliyeti"])
    fp_bedeli = fp_bedeli_hesapla(satislar_parquet_yolu=satislar_parquet_yolu, bitis_tarihi=EGITIM_BITIS_TARIHI)
    maliyet_orani = float(fn_bedeli / fp_bedeli)

    esik_tablolari: list[pd.DataFrame] = []
    duyarlilik_ozeti: list[dict[str, Any]] = []
    karar_esigi = float("nan")
    secili_pozitif_oran = float("nan")

    for senaryo, oran in (("c/2", maliyet_orani / 2.0), ("c", maliyet_orani), ("2c", maliyet_orani * 2.0)):
        secili_esik, tablo = esik_tablosu_olustur(
            y_true=y_oof,
            y_proba=oof_proba,
            maliyet_orani=oran,
            senaryo=senaryo,
            ref_fire_maliyeti=ref_fire_oof,
            ref_potansiyel_ciro_kaybi=ref_ciro_oof,
            esikler=ESIKLER,
        )
        esik_tablolari.append(tablo)
        secili_satir = tablo[tablo["secili_mi"]].iloc[0]
        duyarlilik_ozeti.append(
            {
                "senaryo": senaryo,
                "maliyet_orani": float(oran),
                "esik": float(secili_esik),
                "tp": int(secili_satir["tp"]),
                "fp": int(secili_satir["fp"]),
                "tn": int(secili_satir["tn"]),
                "fn": int(secili_satir["fn"]),
                "pozitif_tahmin_orani": float(secili_satir["pozitif_tahmin_orani"]),
                "toplam_maliyet": float(secili_satir["toplam_maliyet"]),
                "fn_ref_fire_maliyeti_toplam": float(secili_satir["fn_ref_fire_maliyeti_toplam"]),
                "fp_ref_potansiyel_ciro_kaybi_toplam": float(secili_satir["fp_ref_potansiyel_ciro_kaybi_toplam"]),
            }
        )
        if senaryo == "c":
            karar_esigi = float(secili_esik)
            secili_pozitif_oran = float(secili_satir["pozitif_tahmin_orani"])

    esik_analizi_df = pd.concat(esik_tablolari, ignore_index=True)

    durdurma_nedenleri: list[str] = []
    if float(secilen["f1_mean"]) <= float(dummy_satir["f1_mean"]):
        durdurma_nedenleri.append(
            f"Secilen model ({secilen['model']}) TimeSeriesSplit ortalama f1 ({secilen['f1_mean']:.6f}) "
            f"degerinde DummyClassifier ({dummy_satir['f1_mean']:.6f}) modelini gecemedi."
        )
    if float(secilen["roc_auc_mean"]) <= float(dummy_satir["roc_auc_mean"]):
        durdurma_nedenleri.append(
            f"Secilen model ({secilen['model']}) TimeSeriesSplit ortalama roc_auc ({secilen['roc_auc_mean']:.6f}) "
            f"degerinde DummyClassifier ({dummy_satir['roc_auc_mean']:.6f}) modelini gecemedi."
        )
    if float(secilen["roc_auc_mean"]) > ROC_AUC_UST_SINIR:
        durdurma_nedenleri.append(
            f"Secilen model ({secilen['model']}) TimeSeriesSplit ortalama roc_auc ({secilen['roc_auc_mean']:.6f}) "
            f"> {ROC_AUC_UST_SINIR:.2f}."
        )
    if secili_pozitif_oran > POZITIF_ORAN_UST_SINIR or secili_pozitif_oran < POZITIF_ORAN_ALT_SINIR:
        durdurma_nedenleri.append(
            f"Secilen karar_esigi ({karar_esigi:.2f}) icin OOF pozitif tahmin orani ({secili_pozitif_oran:.4f}) "
            f"[{POZITIF_ORAN_ALT_SINIR:.2f}, {POZITIF_ORAN_UST_SINIR:.2f}] araliginin disinda."
        )

    cikti_klasoru = RAPOR_KLASORU if rapor_klasoru is None else Path(rapor_klasoru)
    cikti_klasoru.mkdir(parents=True, exist_ok=True)

    cv_df.to_csv(cikti_klasoru / "cv_results.csv", index=False)
    ozet_df.to_csv(cikti_klasoru / "model_comparison.csv", index=False)
    esik_analizi_df.to_csv(cikti_klasoru / "esik_analizi.csv", index=False)

    ts_bolmeler = tarih_bazli_ts_bol(df_egitim["siparis_tarihi"], n_splits=N_SPLITS)
    hep1_fold_f1_ort = float(
        np.mean(
            [
                f1_score(
                    y_egitim.to_numpy(dtype=int)[val_idx],
                    np.ones(len(val_idx), dtype=int),
                    zero_division=0,
                )
                for _, val_idx in ts_bolmeler
            ]
        )
    )

    varsayimlar_icerik = _varsayimlar_md_olustur(
        hedef_esigi=hedef_esigi,
        secilen=secilen,
        dummy=dummy_satir,
        fn_bedeli=fn_bedeli,
        fp_bedeli=fp_bedeli,
        maliyet_orani=maliyet_orani,
        karar_esigi=karar_esigi,
        oof_satir_sayisi=int(len(oof_idx)),
        egitim_satir_sayisi=int(len(df_egitim)),
        duyarlilik_ozeti=duyarlilik_ozeti,
        durdurma_nedenleri=durdurma_nedenleri,
        y_oof=y_oof,
        oof_proba=oof_proba,
        ozet_df=ozet_df,
        hep1_fold_f1_ort=hep1_fold_f1_ort,
    )
    (cikti_klasoru / "varsayimlar.md").write_text(varsayimlar_icerik, encoding="utf-8")

    secim = {
        "model": str(secilen["model"]),
        "parametreler": json.loads(str(secilen["parametreler"])),
        "karar_esigi": float(karar_esigi),
        "maliyet_orani": float(maliyet_orani),
        "fn_bedeli": float(fn_bedeli),
        "fp_bedeli": float(fp_bedeli),
    }

    if durdurma_nedenleri:
        secim_yolu = cikti_klasoru / "secim.json"
        if secim_yolu.exists():
            secim_yolu.unlink()
        raise DurdurmaKuraliHatasi("\n".join(durdurma_nedenleri))

    (cikti_klasoru / "secim.json").write_text(
        json.dumps(secim, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    return {
        "secim": secim,
        "dummy": dummy_satir.to_dict(),
        "secilen_ozet": secilen.to_dict(),
        "duyarlilik_ozeti": duyarlilik_ozeti,
        "oof_satir_sayisi": int(len(oof_idx)),
        "egitim_satir_sayisi": int(len(df_egitim)),
    }


def main() -> int:
    try:
        sonuc = calistir()
    except DurdurmaKuraliHatasi as exc:
        print("DURDURMA KURALI TETIKLENDI:")
        print(str(exc))
        return 2

    print("PR 2 degerlendirme tamamlandi.")
    print(json.dumps(sonuc["secim"], indent=2, ensure_ascii=False))
    print(f"Dummy TS f1_mean={sonuc['dummy']['f1_mean']:.6f}, roc_auc_mean={sonuc['dummy']['roc_auc_mean']:.6f}")
    print(
        f"Secilen TS f1_mean={sonuc['secilen_ozet']['f1_mean']:.6f}, "
        f"roc_auc_mean={sonuc['secilen_ozet']['roc_auc_mean']:.6f}"
    )
    print(f"OOF satir sayisi: {sonuc['oof_satir_sayisi']} / egitim: {sonuc['egitim_satir_sayisi']}")
    for item in sonuc["duyarlilik_ozeti"]:
        print(
            f"  {item['senaryo']}: c={item['maliyet_orani']:.6f}, esik={item['esik']:.2f}, "
            f"poz_oran={item['pozitif_tahmin_orani']:.4f}, maliyet={item['toplam_maliyet']:.2f}, "
            f"FN_fire={item['fn_ref_fire_maliyeti_toplam']:.2f}, FP_ciro={item['fp_ref_potansiyel_ciro_kaybi_toplam']:.2f}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
