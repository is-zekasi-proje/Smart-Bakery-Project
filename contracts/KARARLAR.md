# Eğitim Tablosu Sözleşmesi: Karar Belgesi (v1 taslak)

Tablo: `fct_israf_risk_egitim` (dbt mart modeli, her satır = mağaza × ürün × gün)
Kaynak: `fct_israf_ve_fire_analizi` (16.563 satır) + `dim_tarih`

## 1. Hedef
- `yuksek_israf_riski = 1` ise günlük `fire_orani >= eşik`, değilse 0.
- Eşik, **yalnızca eğitim kümesindeki 75. yüzdelikten** hesaplanır ve `meta.json`'a yazılır. [VARSAYIM]
- Eşiği **B** hesaplar. dbt tablosu eşik içermez; ham fire oranını ve dönem etiketini verir.

## 2. Zaman ayrımı [VARSAYIM]
| Dönem | Aralık |
|---|---|
| egitim | 2023-01-01 → 2024-09-30 |
| test | 2024-10-01 → 2024-12-31 |
Rastgele ayrım yapılmaz. Tabloda `donem` sütunu bu etiketi taşır.

## 3. Sütun grupları
| Grup | Sütunlar | Kural |
|---|---|---|
| Anahtar | `israf_kayit_id`, `siparis_tarihi` | Model özelliği DEĞİL |
| Dönem | `donem` | Model özelliği DEĞİL (sadece bölmek için) |
| Hedef ham değer | `hedef_ham_fire_orani` | Sadece B hedefi üretmek için okur; özellik DEĞİL |
| Değerlendirme referansı | `ref_fire_maliyeti`, `ref_potansiyel_ciro_kaybi` | Sadece FP/FN maliyet yorumu için; özellik ASLA |
| Özellik (beyaz liste) | aşağıda | Karar anında bilinenler |

### Özellik beyaz listesi
`magaza_id`, `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`, `raf_omru_gun`,
`haftanin_gunu`, `hafta_sonu_mu`, `mevsim`, `hava_durumu`, `sicaklik`, `festival_gunu_mu`
+ geçmiş-pencere özellikleri (bölüm 4).

`hava_durumu` ve `sicaklik` için "tahmin olarak önceden bilinir" varsayımı yapılır. [VARSAYIM]

### Yasaklı sütunlar
`fire_orani`, `fire_maliyeti`, `potansiyel_ciro_kaybi` (hedef/türevi) ·
`satilan_adet`, `satilmayan_adet`, `mevcut_stok` (aynı gün sonuçları) ·
`uretilen_adet` (v1'de dışarıda) · `dim_urunler.ortalama_fire_orani`, `toplam_*` ·
`fct_ideal_uretim_tavsiyesi.*` · `dim_musteri_rfm`, `dim_musteriler`.
(Not: yasaklılar, ham adlarıyla eğitim tablosuna özellik olarak girmez; hedef/referans sütunları yukarıdaki yeniden adlandırılmış biçimde ayrı tutulur.)

## 4. Geçmiş-pencere özellikleri
Aynı mağaza × ürünün **bugünden önceki** son k gözlemi (bugün dahil DEĞİL).
- [ÖNERİ] k = 5. Sütunlar: `gecmis_fire_ort_k5`, `gecmis_satis_ort_k5`, `gecmis_gozlem_sayisi`.
- [ÖNERİ] Yeterli geçmişi olmayan satırlarda (ilk gözlemler) değerler **NULL** kalır; satır silinmez. B Pipeline içinde doldurur.
- Pencere gün değil **gözlem sayısıyla** tanımlanır (tablo seyrek).

## 5. Çıktı biçimi
`data/marts/fct_israf_risk_egitim.parquet` (dbt post-hook ile otomatik yazılır).

## 6. Değişiklik kuralı
Bu belge ve `contracts/` altındaki her dosya yalnızca **iki onaylı PR** ile değişir.
