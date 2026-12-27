from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np
import pandas as pd

PROJE_KOKU = Path(__file__).resolve().parent.parent
PARQUET_YOLU = PROJE_KOKU / "data" / "marts" / "fct_israf_risk_egitim.parquet"
BEYAZ_LISTE_YOLU = PROJE_KOKU / "contracts" / "ozellik_beyaz_liste.json"

SIRALAMA_SUTUNLARI = ["siparis_tarihi", "magaza_id", "urun_adi"]
HEDEF_HAM_SUTUNU = "hedef_ham_fire_orani"
DONEM_SUTUNU = "donem"
EGITIM_DONEMI = "egitim"
TEST_DONEMI = "test"


@dataclass(frozen=True)
class HazirVeri:
    X_egitim: pd.DataFrame
    y_egitim: pd.Series
    X_test: pd.DataFrame
    y_test: pd.Series
    hedef_esigi: float
    egitim_tarihleri: pd.Series
    test_tarihleri: pd.Series
    ozellikler: list[str]


def beyaz_liste_yukle(yol: Path | None = None) -> dict:
    """contracts/ozellik_beyaz_liste.json dosyasini yukler."""
    dosya = BEYAZ_LISTE_YOLU if yol is None else Path(yol)
    return json.loads(dosya.read_text(encoding="utf-8"))


def ozellik_isimleri_getir(yol: Path | None = None) -> list[str]:
    """Beyaz listedeki ozellik isimlerini sozlesme sirasiyla doner."""
    spec = beyaz_liste_yukle(yol)
    ozellikler = list(spec["allowed_features"])
    yasakli_sutunlar = set(spec.get("forbidden_columns", []))
    yasakli_onekler = tuple(spec.get("forbidden_prefixes", []))
    haric_tutulanlar = set(spec.get("excluded_from_v1_features", []))

    yasak_eslesme = set(ozellikler) & (yasakli_sutunlar | haric_tutulanlar)
    if yasak_eslesme:
        raise ValueError(f"Beyaz listede yasakli veya haric sutun bulundu: {sorted(yasak_eslesme)}")

    onek_eslesme = [
        kol for kol in ozellikler if any(kol.startswith(onek) for onek in yasakli_onekler)
    ]
    if onek_eslesme:
        raise ValueError(f"Beyaz listede yasakli onek tasiyan sutun bulundu: {onek_eslesme}")

    if len(ozellikler) != len(set(ozellikler)):
        raise ValueError("Beyaz listede tekrar eden ozellik adi bulundu.")

    return ozellikler


def veri_yukle(parquet_yolu: Path | None = None) -> pd.DataFrame:
    """Parquet verisini proje kokune gore okur ve deterministik siralar."""
    dosya = PARQUET_YOLU if parquet_yolu is None else Path(parquet_yolu)
    if not dosya.exists():
        raise FileNotFoundError(f"Egitim parquet dosyasi bulunamadi: {dosya}")

    df = pd.read_parquet(dosya)
    eksik_sira = [s for s in SIRALAMA_SUTUNLARI if s not in df.columns]
    if eksik_sira:
        raise ValueError(f"Siralama sutunlari eksik: {eksik_sira}")

    return df.sort_values(SIRALAMA_SUTUNLARI, kind="mergesort").reset_index(drop=True)


def egitim_test_ayir(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """donem sutununa gore zamansal egitim/test ayrimi yapar (rastgele bolme yok)."""
    if DONEM_SUTUNU not in df.columns:
        raise ValueError(f"'{DONEM_SUTUNU}' sutunu bulunamadi.")

    if df[DONEM_SUTUNU].isna().any():
        raise ValueError(f"'{DONEM_SUTUNU}' sutununda bos deger var.")

    donemler = set(df[DONEM_SUTUNU].unique())
    beklenen = {EGITIM_DONEMI, TEST_DONEMI}
    beklenmeyen = donemler - beklenen
    if beklenmeyen:
        raise ValueError(f"Beklenmeyen donem degerleri: {sorted(beklenmeyen)}")

    df_egitim = df[df[DONEM_SUTUNU] == EGITIM_DONEMI].reset_index(drop=True)
    df_test = df[df[DONEM_SUTUNU] == TEST_DONEMI].reset_index(drop=True)

    if df_egitim.empty:
        raise ValueError("Egitim donemi bos.")
    if df_test.empty:
        raise ValueError("Test donemi bos.")

    return df_egitim, df_test


def hedef_esigi_hesapla(hedef_ham_egitim: pd.Series | np.ndarray) -> float:
    """Yalnizca egitim kumesindeki hedef_ham_fire_orani 75. yuzdeligini hesaplar."""
    degerler = np.asarray(hedef_ham_egitim, dtype=np.float64)
    if degerler.size == 0:
        raise ValueError("Hedef esigi hesaplamak icin egitim verisi bos olamaz.")
    if np.isnan(degerler).any():
        raise ValueError("Egitim hedef_ham_fire_orani bos deger iceremez.")
    return float(np.quantile(degerler, 0.75))


def hedef_uret(hedef_ham: pd.Series, hedef_esigi: float) -> pd.Series:
    """Verilen hedef_esigi parametresiyle ikili hedef uretir."""
    if not np.isfinite(hedef_esigi):
        raise ValueError(f"hedef_esigi sonlu bir sayi olmalidir: {hedef_esigi}")
    if hedef_ham.isna().any():
        raise ValueError(f"{HEDEF_HAM_SUTUNU} bos deger iceremez.")
    return (hedef_ham.astype(np.float64) >= float(hedef_esigi)).astype(int)


def ozellikleri_sec(df: pd.DataFrame, beyaz_liste: list[str] | None = None) -> pd.DataFrame:
    """Yalnizca beyaz listedeki ozellikleri sozlesme sirasiyla secer."""
    ozellikler = ozellik_isimleri_getir() if beyaz_liste is None else list(beyaz_liste)
    eksik = [kol for kol in ozellikler if kol not in df.columns]
    if eksik:
        raise ValueError(f"DataFrame icinde eksik ozellikler var: {eksik}")
    return df.loc[:, ozellikler].copy()


def veri_hazirla(
    parquet_yolu: Path | None = None,
    beyaz_liste_yolu: Path | None = None,
) -> HazirVeri:
    """Veriyi okur, donemlere ayirir ve esigi yalnizca egitim kumesinden turetir."""
    ozellikler = ozellik_isimleri_getir(beyaz_liste_yolu)
    df = veri_yukle(parquet_yolu)
    df_egitim, df_test = egitim_test_ayir(df)

    hedef_esigi = hedef_esigi_hesapla(df_egitim[HEDEF_HAM_SUTUNU])
    y_egitim = hedef_uret(df_egitim[HEDEF_HAM_SUTUNU], hedef_esigi)
    y_test = hedef_uret(df_test[HEDEF_HAM_SUTUNU], hedef_esigi)

    return HazirVeri(
        X_egitim=ozellikleri_sec(df_egitim, ozellikler),
        y_egitim=y_egitim,
        X_test=ozellikleri_sec(df_test, ozellikler),
        y_test=y_test,
        hedef_esigi=hedef_esigi,
        egitim_tarihleri=df_egitim["siparis_tarihi"].copy(),
        test_tarihleri=df_test["siparis_tarihi"].copy(),
        ozellikler=ozellikler,
    )
