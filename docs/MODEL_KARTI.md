# Model Kartı — `fct_israf_risk_egitim` (Bölüm A: Veri, Sözleşme ve Sızıntı Kanıtı)

## 1. Kapsam ve Amaç
- **Model:** `firin_dbt/models/marts/fct_israf_risk_egitim.sql` (dbt mart modeli; her satır = `magaza_id × urun_adi × siparis_tarihi`).
- **Kaynak:** `fct_israf_ve_fire_analizi` (16.563 satır) + `dim_tarih`.
- **Çıktı:** `data/marts/fct_israf_risk_egitim.parquet` (PostgreSQL aktarım listesinde yer almaz; eğitim ve canlı lookup doğrudan Parquet'ten okur).
- **Sözleşmeler:** `contracts/KARARLAR.md`, `contracts/schema.json`, `contracts/ozellik_beyaz_liste.json`.

## 2. Dönem Ayrımı ve Hacim
| Dönem | Tarih Aralığı | Satır Sayısı | Mağaza × Ürün Çifti |
|---|---|---|---|
| `egitim` | 2023-01-01 → 2024-09-30 | 14.449 | 105 |
| `test` | 2024-10-01 → 2024-12-31 | 2.114 | 105 |

## 3. Hedef Tanımı ve Sınıf Dağılımı
- **Kural:** `yuksek_israf_riski = 1` ise `fire_orani >= hedef_esigi`, değilse `0`.
- **Eşik ayrımı:** `hedef_esigi` (eğitim kümesi 75. yüzdeliği, dbt tablosunda yok; **B** tarafından `meta.json`'a yazılır) ve `karar_esigi` (CV ile seçilen olasılık eşiği).
- **Gözlenen dağılım:**
  - `egitim`: 5.606 pozitif (**%38,80**), `p75_fire_orani = 50`.
  - `test`: 822 pozitif (**%38,88**), `p75_fire_orani = 50`.
  - Toplam pozitif: **6.428** satır.

## 4. Pencere, Soğuk Başlangıç ve Sızıntı Koruması
- **Pencere tanımı:** `gecmis_fire_ort_k5` ve `gecmis_satis_ort_k5`, `(magaza_id, urun_adi)` bazında `ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING` ile hesaplanır.
- **Soğuk başlangıç / kısmi pencere doğrulaması:**
  - `gecmis_gozlem_sayisi = 0`: 105 satır, her iki ortalamada da 105 `NULL`.
  - `gecmis_gozlem_sayisi` 1, 2, 3, 4: her birinde 105 satır, `NULL` sayısı `0`.
- **Yasaklı sütunlar:** `fire_orani`, `fire_maliyeti`, `potansiyel_ciro_kaybi`, `satilan_adet`, `satilmayan_adet`, `mevcut_stok`, `uretilen_adet`, `dim_urunler.ortalama_fire_orani`, `toplam_*`, `fct_ideal_uretim_tavsiyesi.*`, `dim_musteri_rfm`, `dim_musteriler`.
- **Servis notu:** Mevsim–ay eşlemesi (`Winter`, `Summer`, `Monsoon`, `Autumn`); 2023–2024 dışında `festival_gunu_mu = 0` + uyarı.

## 5. Bilinen Sınırlılıklar
- **Hedef yoğunluğu:** Planlanan ~%25 yerine pozitif oran ~%38,8 seviyesindedir; "hep 0" taban çizgisi ≈ %61 accuracy verir.
- **Dolaylı sinyal (`100 / uretilen_adet`):** Çoğu kayıtta `satilmayan_adet = 1` olduğundan `uretilen_adet` yasaklı olsa bile dolaylı öğrenme riski Model Kartı'nda kayıtlıdır.

## 6. Kontrollü Kırılma Kanıtı (`FAIL 1`)
- **Senaryo:** `fct_israf_risk_egitim.sql` içine geçici olarak `i.fire_orani,` eklendi.
- **Kanıt:** `dbt run --select fct_israf_risk_egitim --profiles-dir .` (`PASS=1`) ardından `dbt test --select assert_fct_israf_risk_egitim_sizinti_yok --profiles-dir .` → **`FAIL 1`** (`Got 1 result`).
- **Geri alma:** `git checkout -- firin_dbt/models/marts/fct_israf_risk_egitim.sql data/marts/fct_israf_risk_egitim.parquet` sonrası `dbt build --select fct_israf_risk_egitim+ --profiles-dir .` → **`PASS=12`**.