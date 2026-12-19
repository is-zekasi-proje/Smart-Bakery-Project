from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class GecmisPencereOzet:
    gecmis_fire_ort_k5: float | None
    gecmis_satis_ort_k5: float | None
    gecmis_gozlem_sayisi: int


def hesapla_gecmis_pencere(
    gecmis_fire_oranlari: Iterable[float | None],
    gecmis_satis_adetleri: Iterable[float | None],
    k: int = 5,
) -> GecmisPencereOzet:
    """Son k gecmis gozlemden (mevcut satir haric) kismi/tam pencere ortalamasi uretir.

    - 0 gozlem: ortalamalar None, gecmis_gozlem_sayisi = 0
    - 1..k gozlem: eldeki gozlemlerle ortalama
    """
    if k <= 0:
        raise ValueError("k pozitif bir tam sayi olmalidir.")

    fire_pencere = deque(list(gecmis_fire_oranlari)[-k:], maxlen=k)
    satis_pencere = deque(list(gecmis_satis_adetleri)[-k:], maxlen=k)

    fire_degerler = [float(x) for x in fire_pencere if x is not None]
    satis_degerler = [float(x) for x in satis_pencere if x is not None]

    n = min(len(fire_degerler), len(satis_degerler))
    if n == 0:
        return GecmisPencereOzet(
            gecmis_fire_ort_k5=None,
            gecmis_satis_ort_k5=None,
            gecmis_gozlem_sayisi=0,
        )

    return GecmisPencereOzet(
        gecmis_fire_ort_k5=sum(fire_degerler[-n:]) / n,
        gecmis_satis_ort_k5=sum(satis_degerler[-n:]) / n,
        gecmis_gozlem_sayisi=n,
    )