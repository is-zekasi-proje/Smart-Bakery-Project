# EÄŸitim Tablosu SÃ¶zleÅŸmesi: Karar Belgesi (v1 taslak)

Tablo: `fct_israf_risk_egitim` (dbt mart modeli, her satÄ±r = maÄŸaza Ã— Ã¼rÃ¼n Ã— gÃ¼n)
Kaynak: `fct_israf_ve_fire_analizi` (16.563 satÄ±r) + `dim_tarih`

## 1. Hedef
- `yuksek_israf_riski = 1` ise gÃ¼nlÃ¼k `fire_orani >= eÅŸik`, deÄŸilse 0.
- EÅŸik, **yalnÄ±zca eÄŸitim kÃ¼mesindeki 75. yÃ¼zdelikten** hesaplanÄ±r ve `meta.json`'a yazÄ±lÄ±r. [VARSAYIM]
- EÅŸiÄŸi **B** hesaplar. dbt tablosu eÅŸik iÃ§ermez; ham fire oranÄ±nÄ± ve dÃ¶nem etiketini verir.

## 2. Zaman ayrÄ±mÄ± [VARSAYIM]
| DÃ¶nem | AralÄ±k |
|---|---|
| egitim | 2023-01-01 â†’ 2024-09-30 |
| test | 2024-10-01 â†’ 2024-12-31 |
Rastgele ayrÄ±m yapÄ±lmaz. Tabloda `donem` sÃ¼tunu bu etiketi taÅŸÄ±r.

## 3. SÃ¼tun gruplarÄ±
| Grup | SÃ¼tunlar | Kural |
|---|---|---|
| Anahtar | `israf_kayit_id`, `siparis_tarihi` | Model Ã¶zelliÄŸi DEÄÄ°L |
| DÃ¶nem | `donem` | Model Ã¶zelliÄŸi DEÄÄ°L (sadece bÃ¶lmek iÃ§in) |
| Hedef ham deÄŸer | `hedef_ham_fire_orani` | Sadece B hedefi Ã¼retmek iÃ§in okur; Ã¶zellik DEÄÄ°L |
| DeÄŸerlendirme referansÄ± | `ref_fire_maliyeti`, `ref_potansiyel_ciro_kaybi` | Sadece FP/FN maliyet yorumu iÃ§in; Ã¶zellik ASLA |
| Servis referansı | `ref_satilan_adet` | Yalnızca canlı serviste `gecmis_satis_ort_k5` yeniden hesabı için; özellik ASLA | Hesap için hedef_ham_fire_orani ve ref_satilan_adet kullanılır.
| Ã–zellik (beyaz liste) | aÅŸaÄŸÄ±da | Karar anÄ±nda bilinenler |

### Ã–zellik beyaz listesi
`magaza_id`, `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`, `raf_omru_gun`,
`haftanin_gunu`, `hafta_sonu_mu`, `mevsim`, `hava_durumu`, `sicaklik`, `festival_gunu_mu`
+ geÃ§miÅŸ-pencere Ã¶zellikleri (bÃ¶lÃ¼m 4).

`hava_durumu` ve `sicaklik` iÃ§in "tahmin olarak Ã¶nceden bilinir" varsayÄ±mÄ± yapÄ±lÄ±r. [VARSAYIM]

### YasaklÄ± sÃ¼tunlar
`fire_orani`, `fire_maliyeti`, `potansiyel_ciro_kaybi` (hedef/tÃ¼revi) Â·
`satilan_adet`, `satilmayan_adet`, `mevcut_stok` (aynÄ± gÃ¼n sonuÃ§larÄ±) Â·
`uretilen_adet` (v1'de dÄ±ÅŸarÄ±da) Â· `dim_urunler.ortalama_fire_orani`, `toplam_*` Â·
`fct_ideal_uretim_tavsiyesi.*` Â· `dim_musteri_rfm`, `dim_musteriler`.
(Not: yasaklÄ±lar, ham adlarÄ±yla eÄŸitim tablosuna Ã¶zellik olarak girmez; hedef/referans sÃ¼tunlarÄ± yukarÄ±daki yeniden adlandÄ±rÄ±lmÄ±ÅŸ biÃ§imde ayrÄ± tutulur.)
## 4. Canlı Kullanım (Inference), Kısmi Pencere ve Soğuk Başlangıç

- **Kısmi pencere (1–4 gözlem):** `gecmis_fire_ort_k5` ve `gecmis_satis_ort_k5` sütunları `ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING` penceresiyle hesaplanır. 1–4 arası geçmiş gözlem varsa ortalama **eldeki gözlemlerle** alınır. Yalnızca geçmişi olmayan (`gecmis_gozlem_sayisi = 0`) satırlarda ortalama sütunlar `NULL` bırakılır. Hesap için hedef_ham_fire_orani ve ref_satilan_adet kullanılır.
- **Canlıda geçmiş-pencere değerleri:** Tahmin anında `(magaza_id, urun_adi)` bazında son 5 gözlemin özeti `data/marts/fct_israf_risk_egitim.parquet` (veya aynı şemadaki güncel özet tablosu) üzerinden lookup ile alınır.
- **Soğuk başlangıç (yeni mağaza veya ürün):** Lookup'ta geçmiş kaydı bulunmayan yeni `(magaza_id, urun_adi)` çiftleri için `gecmis_gozlem_sayisi = 0`, `gecmis_fire_ort_k5 = NULL` ve `gecmis_satis_ort_k5 = NULL` verilir. Bu `NULL` değerler B'nin Pipeline'ında yalnızca eğitim kümesinden öğrenilen değerlerle doldurulur. Hesap için hedef_ham_fire_orani ve ref_satilan_adet kullanılır.
- **Özellik listesi ve sızıntı önleme:** `hedef_ham_*`, `ref_*`, `israf_kayit_id`, `siparis_tarihi` ve `donem` sütunları özellik değildir. Model tarafı özellik listesini beyaz listeden kurar ve `meta.json` ile eşleştirir.