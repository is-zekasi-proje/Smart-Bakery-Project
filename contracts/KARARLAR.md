# Eğitim Tablosu Sözleşmesi: Karar Belgesi (v1)

Tablo: `fct_israf_risk_egitim` (dbt mart modeli, her satır = mağaza × ürün × gün)
Kaynak: `fct_israf_ve_fire_analizi` (16.563 satır) + `dim_tarih`

## 1. Hedef
- `yuksek_israf_riski = 1` ise günlük `fire_orani >= hedef_esigi`, değilse 0.
- `hedef_esigi`: eğitim kümesinden (2023-01-01 → 2024-09-30) türetilen hedef eşiği (75. yüzdelik). dbt tablosunda ve servis çıktısında yer almaz; B tarafından hesaplanır ve yalnızca Model Kartı ile `meta.json`'a yazılır. [VARSAYIM]
- `karar_esigi`: modelin olasılık çıktısını 0/1 kararına çeviren eşiktir. B tarafından CV üzerinde seçilir (test üzerinde değil) ve servis çıktısında döner.
- dbt tablosu eşik içermez; ham fire oranını ve dönem etiketini verir.

## 2. Zaman ayrımı [VARSAYIM]
| Dönem | Aralık |
|---|---|
| egitim | 2023-01-01 → 2024-09-30 |
| test | 2024-10-01 → 2024-12-31 |

Rastgele ayrım yapılmaz. Tabloda `donem` sütunu bu etiketi taşır.

## 3. Sütun grupları, özellikler ve servis kaynakları
| Grup | Sütunlar | Kural |
|---|---|---|
| Anahtar | `israf_kayit_id`, `siparis_tarihi` | Model özelliği DEĞİL |
| Dönem | `donem` | Model özelliği DEĞİL (sadece bölmek için) |
| Hedef ham değer | `hedef_ham_fire_orani` | Sadece B hedefi üretmek için okur; özellik DEĞİL |
| Değerlendirme referansı | `ref_fire_maliyeti`, `ref_potansiyel_ciro_kaybi` | Sadece FP/FN maliyet yorumu için; özellik ASLA |
| Servis referansı | `ref_satilan_adet` | Yalnızca canlı serviste `gecmis_satis_ort_k5` yeniden hesabı için; özellik ASLA |
| Özellik (beyaz liste) | aşağıda | Karar anında bilinenler |

### Özellik beyaz listesi (14 özellik)
`magaza_id`, `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`,
`haftanin_gunu`, `hafta_sonu_mu`, `mevsim`, `hava_durumu`, `sicaklik`, `festival_gunu_mu`,
`gecmis_fire_ort_k5`, `gecmis_satis_ort_k5`, `gecmis_gozlem_sayisi`.

- **`raf_omru_gun` v1 özellik listesinde yoktur.** Sütun eğitim tablosunda durur, ancak 35 ürünün 34'ünde aynı ürün için değişir ve girdi şemasında yoktur; serviste hangi değerin kullanılacağı belirsizdir.
- **`kategori`, `saklama_tipi`, `bozulabilirlik`** eğitim tablosunda her ürün için tek değer taşır (35 üründe 0 değişim, dbt sorgusuyla doğrulandı); `urun_adi`'ndan türetilebilir. Serviste ürün tablosundan (`dim_urunler`) alınır.
- **`hava_durumu` ve `sicaklik`:** eğitim tablosunda boş değer yoktur, sıcaklık aralığı 8,1–44,9, 6 hava durumu çeşidi vardır. Girdide zorunludur (`nullable: false`); eksik girdi için hata verilir, imputer kurulmaz. "Tahmin olarak önceden bilinir" varsayımı yapılır. [VARSAYIM]
- **Mevsim–ay eşlemesi (`dim_tarih`, veriden doğrulandı):** Aralık–Şubat `Winter`, Mart–Mayıs `Summer`, Haziran–Eylül `Monsoon`, Ekim–Kasım `Autumn`.
- **`haftanin_gunu`** İngilizce gün adı olarak tutulur (Monday–Sunday); sayısal kodlama yoktur.
- **Aralık dışı tarih kuralı:** 2023–2024 dışındaki tarihlerde `festival_gunu_mu` için `0` atanır ve uyarı verilir (servis tarafında uygulanır).

### Yasaklı sütunlar
`fire_orani`, `fire_maliyeti`, `potansiyel_ciro_kaybi` (hedef/türevi) ·
`satilan_adet`, `satilmayan_adet`, `mevcut_stok` (aynı gün sonuçları) ·
`uretilen_adet` (v1'de dışarıda) · `dim_urunler.ortalama_fire_orani`, `toplam_*` ·
`fct_ideal_uretim_tavsiyesi.*` · `dim_musteri_rfm`, `dim_musteriler`.

## 4. Canlı Kullanım (Inference), Kısmi Pencere ve Soğuk Başlangıç
- **Kısmi pencere (1–4 gözlem):** `gecmis_fire_ort_k5` ve `gecmis_satis_ort_k5` sütunları `ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING` penceresiyle hesaplanır (bugün dahil değildir); 1–4 gözlemde eldeki gözlemlerle ortalama alınır, 0 gözlemde `NULL` bırakılır. Boş değerleri B Pipeline içinde doldurur.
- **Canlıda geçmiş-pencere değerleri:** Tahmin anında `(magaza_id, urun_adi)` bazında tarihten önceki son 5 gözlem `data/marts/fct_israf_risk_egitim.parquet` üzerinden alınır; hesap için `hedef_ham_fire_orani` ve `ref_satilan_adet` kullanılır. Referans uygulama: `scripts/gecmis_pencere.py`.
- **Soğuk başlangıç:** Geçmiş kaydı olmayan çiftlerde `gecmis_gozlem_sayisi = 0` ve ortalama sütunlar `NULL` döner.
- **Özellik listesi ve sızıntı önleme:** `hedef_ham_*`, `ref_*`, `israf_kayit_id`, `siparis_tarihi` ve `donem` özellik değildir; model tarafı listeyi `contracts/ozellik_beyaz_liste.json` ile eşleştirir.

## 5. Çıktı biçimi
- **Tablo:** `data/marts/fct_israf_risk_egitim.parquet` (dbt post-hook ile otomatik yazılır).
- **Servis çıktısı** (`contracts/schema.json`, `output` bölümü): `yuksek_israf_riski` (0 veya 1), `risk_olasiligi` (0–1), `karar_esigi`, `model_surumu`. `hedef_esigi` servis çıktısında yoktur.

## 6. Değişiklik kuralı
Bu belge ve `contracts/` altındaki her dosya yalnızca **iki onaylı PR** ile değişir.

## 7. Bilinen sınırlılıklar
- **Hedef tanımı:** Eğitim kümesinde `fire_orani` 75. yüzdeliği 50,0'dır ve bu aynı zamanda en yüksek değerdir. `>=` kuralıyla pozitif oran ≈ %38,8'dir (plandaki ~%25 varsayımı tutmadı); "hep 0 de" taban çizgisi ≈ %61 accuracy verir.
- **Sebep:** Satırların büyük çoğunluğunda `satilmayan_adet = 1` olduğundan `fire_orani` fiilen `100 / uretilen_adet`'tir. Pozitif sınıf, `uretilen_adet = 2` olan satırlara (6.428 satır) denk gelir. `uretilen_adet` özellik olarak verilmese de model bunu `urun_adi` gibi diğer özelliklerden dolaylı öğrenebilir.
- **Karar:** Hedef tanımı v1'de değiştirilmez; sınırlılık Model Kartı'nda raporlanır. Alternatifler (mutlak israf hedefi, `uretilen_adet` ablasyonu) sonraki sürüme bırakılır.
- **Şema genişletmesi:** Plandaki çıktıdaki tek `esik` alanı bilinçli olarak `karar_esigi` olarak değiştirilmiştir; `hedef_esigi` Model Kartı ve `meta.json`'da kalır.
- Ürün türetimi teyidi: kategori, saklama_tipi ve bozulabilirlik eğitim tablosunda ürün başına tekildir (urun_adi türetilebilir); raf_omru_gun değişkendir ve v1 beyaz listesinden çıkarılmıştır.
## 8. `meta.json` Spesifikasyonu (`models/israf_risk_v1.meta.json`)

Egitim ciktisi olarak uretilecek `models/israf_risk_v1.meta.json` dosyasinda asagidaki alanlar zorunludur:

- `features` (list[str]): Egitimde kullanilan ozellik listesi (`contracts/ozellik_beyaz_liste.json` ile birebir eslesmelidir).
- `hedef_esigi` (float): Egitim kumesinden hesaplanan 75. yuzdelik hedef esigi (v1: `50.0`).
- `karar_esigi` (float): CV / dogrulama ile secilen olasilik karar esigi.
- `egitim_tarih_araligi` (object): `{"baslangic": "YYYY-MM-DD", "bitis": "YYYY-MM-DD"}` biciminde ISO tarih araligi nesnesi.
- `test_tarih_araligi` (object): `{"baslangic": "YYYY-MM-DD", "bitis": "YYYY-MM-DD"}` biciminde ISO tarih araligi nesnesi.
- `sklearn_version` (str): Egitimde kullanilan `scikit-learn` surumu.
- `git_sha` (str): Egitimin uretildigi Git commit SHA degeri.
- `model_surumu` (str): Model surum etiketi (or. `v1`).
