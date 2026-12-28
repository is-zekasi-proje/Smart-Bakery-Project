from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, StandardScaler

from ml.veri import ozellik_isimleri_getir

KATEGORIK_SUTUNLAR = [
    "magaza_id",
    "urun_adi",
    "kategori",
    "saklama_tipi",
    "bozulabilirlik",
    "haftanin_gunu",
    "mevsim",
    "hava_durumu",
]

BOOL_SUTUNLAR = [
    "hafta_sonu_mu",
    "festival_gunu_mu",
]

SAYISAL_EKSIKSIZ_SUTUNLAR = [
    "sicaklik",
    "gecmis_gozlem_sayisi",
]

SAYISAL_GECMIS_SUTUNLAR = [
    "gecmis_fire_ort_k5",
    "gecmis_satis_ort_k5",
]


def gecmis_sayisal_cevir(X: pd.DataFrame | np.ndarray) -> np.ndarray:
    """None/NaN degerlerini float64 np.nan olarak normalize eder."""
    df = pd.DataFrame(X)
    sayisal = df.apply(pd.to_numeric, errors="raise")
    return sayisal.to_numpy(dtype=np.float64, na_value=np.nan)


def bool_iki_durumlu_cevir(X: pd.DataFrame | np.ndarray) -> np.ndarray:
    """Boolean (veya 0/1) sutunlari 0/1 tam sayi dizisine donusturur."""
    df = pd.DataFrame(X)
    if df.isna().any().any():
        raise ValueError("Bool ozelliklerde bos deger bulunamaz.")

    sutunlar: list[np.ndarray] = []
    for _, seri in df.items():
        if pd.api.types.is_bool_dtype(seri):
            sutunlar.append(seri.to_numpy(dtype=np.int64))
        else:
            sayisal = pd.to_numeric(seri, errors="raise").to_numpy(dtype=np.float64)
            if not np.isin(sayisal, [0.0, 1.0]).all():
                raise ValueError("Bool ozellikler yalnizca True/False veya 0/1 olabilir.")
            sutunlar.append(sayisal.astype(np.int64))

    return np.column_stack(sutunlar)


def _sutun_gruplarini_dogrula(ozellikler: list[str]) -> tuple[list[str], list[str], list[str], list[str]]:
    """Sutun gruplarinin beyaz listeyle birebir ortustugunu dogrular."""
    tum_grup = (
        KATEGORIK_SUTUNLAR
        + BOOL_SUTUNLAR
        + SAYISAL_EKSIKSIZ_SUTUNLAR
        + SAYISAL_GECMIS_SUTUNLAR
    )
    if len(tum_grup) != len(set(tum_grup)):
        raise ValueError("Sutun gruplarinda tekrar eden ozellik var.")
    if set(tum_grup) != set(ozellikler):
        eksik = sorted(set(ozellikler) - set(tum_grup))
        fazla = sorted(set(tum_grup) - set(ozellikler))
        raise ValueError(
            f"Sutun gruplari beyaz listeyle eslesmiyor. Eksik: {eksik}, Fazla: {fazla}"
        )

    sira = {ad: i for i, ad in enumerate(ozellikler)}
    return (
        sorted(KATEGORIK_SUTUNLAR, key=sira.__getitem__),
        sorted(SAYISAL_EKSIKSIZ_SUTUNLAR, key=sira.__getitem__),
        sorted(SAYISAL_GECMIS_SUTUNLAR, key=sira.__getitem__),
        sorted(BOOL_SUTUNLAR, key=sira.__getitem__),
    )


def on_isleyici_olustur(ozellikler: list[str] | None = None) -> ColumnTransformer:
    """Sozlesmeye uygun ColumnTransformer olusturur (yalnizca gecmis ort. icin imputer)."""
    secili = ozellik_isimleri_getir() if ozellikler is None else list(ozellikler)
    kategorik, sayisal_eksiksiz, sayisal_gecmis, bool_sutunlar = _sutun_gruplarini_dogrula(secili)

    gecmis_boru = Pipeline(
        steps=[
            ("sayisal", FunctionTransformer(gecmis_sayisal_cevir, feature_names_out="one-to-one")),
            ("imputer", SimpleImputer(strategy="median")),
            ("olcek", StandardScaler()),
        ]
    )

    return ColumnTransformer(
        transformers=[
            ("kategorik", OneHotEncoder(handle_unknown="ignore"), kategorik),
            ("sayisal", StandardScaler(), sayisal_eksiksiz),
            ("gecmis", gecmis_boru, sayisal_gecmis),
            ("bool", FunctionTransformer(bool_iki_durumlu_cevir, feature_names_out="one-to-one"), bool_sutunlar),
        ],
        remainder="drop",
    )


def pipeline_olustur(model, ozellikler: list[str] | None = None) -> Pipeline:
    """On isleme ve verilen modeli tek sklearn Pipeline icinde birlestirir."""
    return Pipeline(
        steps=[
            ("on_isleme", on_isleyici_olustur(ozellikler)),
            ("model", model),
        ]
    )


def dummy_pipeline_olustur(ozellikler: list[str] | None = None) -> Pipeline:
    """most_frequent taban cizgisi modelini Pipeline icinde dondurur."""
    return pipeline_olustur(DummyClassifier(strategy="most_frequent"), ozellikler)
