from __future__ import annotations

import math
import unittest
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
                self.skipTest("Parquet henuz ref_satilan_adet icermiyor (Adim 5 bekleniyor).")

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


if __name__ == "__main__":
    unittest.main(verbosity=2)