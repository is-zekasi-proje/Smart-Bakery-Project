# Eğitim Tablosu Sözleşmesi: Karar Belgesi (v1 taslak)

Tablo: `fct_israf_risk_egitim` (dbt mart modeli, her satır = mağaza × ürün × gün)
Kaynak: `fct_israf_ve_fire_analizi` (16.563 satır) + `dim_tarih`

## 1. Hedef
- `yuksek_israf_riski = 1` ise günlük `fire_orani >= hedef_esigi`, değilse 0.
- `hedef_esigi`: Eğitim kümesinden (2023-01-01 → 2024-09-30) türetilen hedef eşiği (75. yüzdelik); dbt tablosunda yer almaz.
- `karar_esigi`: Çapraz doğrulamada (CV) seçilen olasılık eşiği.
- Eşiği **B** hesaplar; `meta.json`'a yazılır. [VARSAYIM]

## 2. Zaman ayrımı [VARSAYIM]
| Dönem | Aralık |
|---|---|
| egitim | 2023-01-01 → 2024-09-30 |
| test | 2024-10-01 → 2024-12-31 |

Rastgele ayrım yapılmaz. Tabloda `donem` sütunu bu etiketi taşır.

## 3. Sütun grupları ve mevsim–ay eşlemesi
| Grup | Sütunlar | Kural |
|---|---|---|
| Anahtar | `israf_kayit_id`, `siparis_tarihi` | Model özelliği DEĞİL |
| Dönem | `donem` | Model özelliği DEĞİL (sadece bölmek için) |
| Hedef ham değer | `hedef_ham_fire_orani` | Sadece B hedefi üretmek için okur; özellik DEĞİL |
| Değerlendirme referansı | `ref_fire_maliyeti`, `ref_potansiyel_ciro_kaybi` | Sadece FP/FN maliyet yorumu için; özellik ASLA |
| Servis referansı | `ref_satilan_adet` | Yalnızca canlı serviste `gecmis_satis_ort_k5` yeniden hesabı için; özellik ASLA |
| Özellik (beyaz liste) | aşağıda | Karar anında bilinenler |

- Mevsim–ay eşlemesi: Aralık–Şubat `Winter`, Mart–Mayıs `Summer`, Haziran–Eylül `Monsoon`, Ekim–Kasım `Autumn`.
- 2023–2024 dışında `festival_gunu_mu = 0` + uyarı (servis tarafında uygulanır).

### Özellik beyaz listesi
`magaza_id`, `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`, `raf_omru_gun`,
`haftanin_gunu`, `hafta_sonu_mu`, `mevsim`, `hava_durumu`, `sicaklik`, `festival_gunu_mu`,
`gecmis_fire_ort_k5`, `gecmis_satis_ort_k5`, `gecmis_gozlem_sayisi`.

`hava_durumu` ve `sicaklik` için "tahmin olarak önceden bilinir" varsayımı yapılır. [VARSAYIM]

### Yasaklı sütunlar
`fire_orani`, `fire_maliyeti`, `potansiyel_ciro_kaybi` (hedef/türevi) ·
`satilan_adet`, `satilmayan_adet`, `mevcut_stok` (aynı gün sonuçları) ·
`uretilen_adet` (v1'de dışarıda) · `dim_urunler.ortalama_fire_orani`, `toplam_*` ·
`fct_ideal_uretim_tavsiyesi.*` · `dim_musteri_rfm`, `dim_musteriler`.

## 4. Canlı Kullanım (Inference), Kısmi Pencere ve Soğuk Başlangıç
- **Kısmi pencere (1–4 gözlem):** `gecmis_fire_ort_k5` ve `gecmis_satis_ort_k5` sütunları `ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING` penceresiyle hesaplanır; 0 gözlemde `NULL` bırakılır.
- **Canlıda geçmiş-pencere değerleri:** Tahmin anında `(magaza_id, urun_adi)` bazında son 5 gözlemin özeti `data/marts/fct_israf_risk_egitim.parquet` üzerinden lookup ile alınır.
- **Soğuk başlangıç:** Geçmiş kaydı olmayan çiftlerde `gecmis_gozlem_sayisi = 0` ve ortalama sütunlar `NULL` döner.
- **Özellik listesi ve sızıntı önleme:** `hedef_ham_*`, `ref_*`, `israf_kayit_id`, `siparis_tarihi` ve `donem` özellik değildir; model tarafı listeyi `contracts/ozellik_beyaz_liste.json` ile eşleştirir.

## 5. Çıktı biçimi
`data/marts/fct_israf_risk_egitim.parquet` (dbt post-hook ile otomatik yazılır).

## 6. Değişiklik kuralı
Bu belge ve `contracts/` altındaki her dosya yalnızca **iki onaylı PR** ile değişir.

## 7. Bilinen sınırlılıklar
- **Hedef tanımı:** Eğitim kümesinde `fire_orani` 75. yüzdeliği 50,0'dır ve bu aynı zamanda en yüksek değerdir. `>=` kuralıyla pozitif oran ≈ %38,8'dir (plandaki ~%25 varsayımı tutmadı); "hep 0 de" taban çizgisi ≈ %61 accuracy verir.
- **Sebep:** Satırların büyük çoğunluğunda `satilmayan_adet = 1` olduğundan `fire_orani` fiilen `100 / uretilen_adet`'tir. Pozitif sınıf, `uretilen_adet = 2` olan satırlara (6.428 satır) denk gelir. `uretilen_adet` v1'de yasaklı olduğundan model bunu dolaylı öğrenebilir.
- **Karar:** Hedef tanımı v1'de değiştirilmez; sınırlılık Model Kartı'nda raporlanır. Alternatifler (mutlak israf hedefi, `uretilen_adet` ablasyonu) sonraki sürüme bırakılır.
- **Şema genişletmesi:** Plandaki çıktıdaki tek `esik` alanı bilinçli olarak `hedef_esigi` ve `karar_esigi` olarak ikiye ayrılmıştır.