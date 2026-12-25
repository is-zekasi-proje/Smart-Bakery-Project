# Model Kartı — `fct_israf_risk_egitim` (Bölüm A: Veri, Sözleşme ve Sızıntı Kanıtı)

## 1. Kapsam ve Amaç

- **Model:** `firin_dbt/models/marts/fct_israf_risk_egitim.sql` (dbt mart modeli; her satır = `magaza_id × urun_adi × siparis_tarihi`).
- **Kaynak:** `fct_israf_ve_fire_analizi` (16.563 satır) + `dim_tarih`.
- **Çıktı:** `data/marts/fct_israf_risk_egitim.parquet` (PostgreSQL aktarım listesinde yer almaz; eğitim ve canlı lookup doğrudan Parquet'ten okur).
- **Sözleşmeler:** `contracts/KARARLAR.md`, `contracts/schema.json`, `contracts/ozellik_beyaz_liste.json`.

## 2. Dönem Ayrımı ve Hacim

| Dönem | Tarih Aralığı | Satır Sayısı | Mağaza × Ürün Çifti |
|---|---|---:|---:|
| `egitim` | 2023-01-01 → 2024-09-30 | 14.449 | 105 |
| `test` | 2024-10-01 → 2024-12-31 | 2.114 | 105 |

## 3. Hedef Tanımı ve Sınıf Dağılımı

- **Kural:** `yuksek_israf_riski = 1` ise `fire_orani >= hedef_esigi`, değilse `0`.
- **Eşik ayrımı:** `hedef_esigi` (eğitim kümesinin 75. yüzdeliği; dbt tablosunda bulunmaz, B tarafından `meta.json` dosyasına yazılır) ve `karar_esigi` (CV ile seçilen olasılık eşiği).
- **Gözlenen dağılım:**
  - **Eğitim:** 5.606 pozitif (%38,80), `p75_fire_orani = 50`.
  - **Test:** 822 pozitif (%38,88), `p75_fire_orani = 50` (**bilgi amaçlıdır**; hedef eşiği yalnızca eğitim kümesinden hesaplanır).
  - **Toplam:** 6.428 pozitif satır.

## 4. Özellik Beyaz Listesi ve Varsayımlar

- v1 özellik beyaz listesi **14 özellik** içerir:
  `magaza_id`, `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`,
  `haftanin_gunu`, `hafta_sonu_mu`, `mevsim`, `hava_durumu`, `sicaklik`,
  `festival_gunu_mu`, `gecmis_fire_ort_k5`, `gecmis_satis_ort_k5`,
  `gecmis_gozlem_sayisi`.
- `raf_omru_gun`, eğitim verisinde aynı ürün içinde değişken değerler aldığı için (ör. `Biscuit` için 120, `Butter` için 61 farklı değer) v1 beyaz listesinden çıkarılmıştır.
- `kategori`, `saklama_tipi` ve `bozulabilirlik` sütunları eğitim tablosunda ürün başına tek değerlidir; `urun_adi` üzerinden türetilebilir.
- **Zaman ayrımı [VARSAYIM]:** Eğitim/test ayrımı zamansal olarak yapılmıştır. Gelecekteki veri dağılımının geçmiş dönemlerdeki dağılımla benzer kalacağı varsayılır.
- **`hava_durumu` / `sicaklik` [VARSAYIM]:** Tahmin anında bu iki değerin kullanıcı veya güvenilir bir kaynaktan eksiksiz girileceği varsayılır (`nullable: false`).
- **Pencere tanımı:** `gecmis_fire_ort_k5` ve `gecmis_satis_ort_k5`, `(magaza_id, urun_adi)` bazında `ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING` ile hesaplanır.
- **Soğuk başlangıç / kısmi pencere doğrulaması:**
  - `gecmis_gozlem_sayisi = 0`: 105 satır bulunur; her iki geçmiş ortalaması da 105 satırda `NULL` değerindedir.
  - `gecmis_gozlem_sayisi` 1, 2, 3 veya 4 olduğunda her değer için 105 satır bulunur ve `NULL` sayısı 0'dır.
- **Yasaklı sütunlar:** `fire_orani`, `fire_maliyeti`, `potansiyel_ciro_kaybi`, `satilan_adet`, `satilmayan_adet`, `mevcut_stok`, `uretilen_adet`, `dim_urunler.ortalama_fire_orani`, `toplam_*`, `fct_ideal_uretim_tavsiyesi.*`, `dim_musteri_rfm`, `dim_musteriler`.
- **Servis notu:** Mevsim–ay eşlemesi `Winter`, `Summer`, `Monsoon` ve `Autumn` değerlerini kullanır. 2023–2024 dönemi dışındaki tarihlerde `festival_gunu_mu = 0` atanır ve uyarı verilir.

## 5. Bilinen Sınırlılıklar

- **Hedef yoğunluğu:** Planlanan yaklaşık %25 yerine pozitif sınıf oranı yaklaşık %38,8 seviyesindedir. Her tahminde 0 üreten taban çizgisi yaklaşık %61 accuracy verir.
- **Dolaylı sinyal (`100 / uretilen_adet`):** Çoğu kayıtta `satilmayan_adet = 1` olduğundan `uretilen_adet` doğrudan özellik olarak kullanılmasa bile modelin diğer değişkenler üzerinden bu bilgiyi dolaylı öğrenme riski vardır. Bu risk Model Kartı'nda kayıt altına alınmıştır.

## 6. Kontrollü Kırılma Kanıtı (`FAIL 1`)

- **Senaryo:** `fct_israf_risk_egitim.sql` dosyasına geçici olarak `i.fire_orani,` eklenmiştir.
- **Kanıt:** `dbt run --select fct_israf_risk_egitim --profiles-dir .` komutu `PASS=1` ile tamamlanmış; ardından `dbt test --select assert_fct_israf_risk_egitim_sizinti_yok --profiles-dir .` komutu **`FAIL 1`** (`Got 1 result`) üretmiştir.
- **Geri alma:** `git checkout -- firin_dbt/models/marts/fct_israf_risk_egitim.sql data/marts/fct_israf_risk_egitim.parquet` komutunun ardından `dbt build --select fct_israf_risk_egitim+ --profiles-dir .` çalıştırılmış ve **`PASS=12`** sonucu alınmıştır.
