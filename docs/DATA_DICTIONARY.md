# Veri Sözlüğü

> Bu dosya `scripts/generate_docs.py` ile dbt dokümantasyonundan **otomatik üretilir**; elle düzenlemeyin.
> Açıklamaları değiştirmek için `firin_dbt/models/**/_*.yml` dosyalarını güncelleyin.

Analiz ve dashboard için **`marts`** tablolarını kullanın (dosya olarak: `data/marts/<tablo>.parquet`).
Tip sütunu DuckDB'deki tipi gösterir; Parquet dosyalarında `DECIMAL` sütunlar `DOUBLE` (ondalıklı sayı) olarak yazılır.

## Tablolar

| Tablo | Şema | Sütun | Açıklama |
|---|---|---|---|
| [`fct_satislar`](#fct_satislar) | `marts` | 29 | Satış olgu tablosu. |
| [`fct_israf_ve_fire_analizi`](#fct_israf_ve_fire_analizi) | `marts` | 19 | SmartBakery 360 gıda israfı ve fire analizi tablosu. |
| [`fct_ideal_uretim_tavsiyesi`](#fct_ideal_uretim_tavsiyesi) | `marts` | 21 | SmartBakery 360 karar destek sistemi ideal günlük üretim tavsiyesi tablosu. |
| [`fct_israf_risk_egitim`](#fct_israf_risk_egitim) | `marts` | 22 | Yüksek israf riski modeli için eğitim tablosu (mağaza x ürün x gün, 16.563 satır). |
| [`dim_musteriler`](#dim_musteriler) | `marts` | 15 | Müşteri boyutu. |
| [`dim_musteri_rfm`](#dim_musteri_rfm) | `marts` | 23 | Müşteri Recency (Yenilik), Frequency (Sıklık) ve Monetary (Parasal Değer) analiz tablosu. |
| [`dim_urunler`](#dim_urunler) | `marts` | 12 | Ürün boyutu. |
| [`dim_tarih`](#dim_tarih) | `marts` | 14 | Takvim boyutu. |
| [`stg_firin_satislari`](#stg_firin_satislari) | `staging` | 43 | Temizlenmiş fırın satış verisi. |

## fct_satislar

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\fct_satislar.sql`

Satış olgu tablosu. Her satır bir siparişteki bir ürün kalemidir. Ciro, kâr ve indirim analizlerinin ana tablosudur. dim_musteriler (musteri_id), dim_urunler (urun_adi) ve dim_tarih (siparis_tarihi) ile bağlanır.

**Birincil anahtar:** `siparis_kalem_id`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `siparis_kalem_id` | VARCHAR | Satırın tekil anahtarı (siparis_id + urun_adi'ndan üretilen md5 özeti). | not_null, unique |
| `siparis_id` | VARCHAR | Sipariş numarası. Bir sipariş birden fazla kalem içerebilir. | not_null |
| `musteri_id` | VARCHAR | Müşteri numarası; dim_musteriler tablosuna bağlanır. | not_null, relationships: dim_musteriler.musteri_id |
| `urun_adi` | VARCHAR | Ürün adı; dim_urunler tablosuna bağlanır. | not_null, relationships: dim_urunler.urun_adi |
| `siparis_tarihi` | DATE | Sipariş tarihi; dim_tarih tablosuna bağlanır. | not_null, relationships: dim_tarih.tarih |
| `magaza_id` | VARCHAR | Siparişin verildiği mağaza (ST01, ST02, ST03). | accepted_values |
| `siparis_saati` | TIME | Siparişin saati (ss:dd). |  |
| `siparis_zamani` | TIMESTAMP | Sipariş tarihi ve saatinin birleşimi. |  |
| `saat` | INTEGER | Siparişin saat dilimi (7-21). |  |
| `odeme_yontemi` | VARCHAR | Ödeme yöntemi (sipariş düzeyinde sabit). |  |
| `promosyon_uygulandi_mi` | BOOLEAN | Promosyon uygulandı mı (sipariş düzeyinde sabit). |  |
| `promosyon_tipi` | VARCHAR | Promosyon tipi; promosyon yoksa 'No Promotion'. |  |
| `musteri_puani` | INTEGER | Müşterinin siparişe verdiği puan (1-5). Sipariş düzeyinde verilir; ortalama alınırken siparişler tekilleştirilmelidir (bkz. dim_musteriler.ortalama_puan). | aralık [1, 5] |
| `birim_fiyat` | DECIMAL(10,2) | İndirim öncesi birim fiyat. |  |
| `birim_maliyet` | DECIMAL(10,2) | Birim maliyet. |  |
| `indirim_orani` | DECIMAL(5,1) | İndirim yüzdesi (14.7 = %14.7). | aralık [0, 100] |
| `satis_fiyati` | DECIMAL(10,2) | İndirim sonrası birim satış fiyatı. |  |
| `adet` | INTEGER | Bu kalemde satılan ürün adedi. | >= 1 |
| `brut_tutar` | DECIMAL(12,2) | İndirim öncesi kalem tutarı (birim_fiyat * adet). |  |
| `indirim_tutari` | DECIMAL(12,2) | İndirim ile düşülen tutar (brut_tutar - toplam_tutar). |  |
| `toplam_tutar` | DECIMAL(12,2) | Kalemin net tutarı, yani ciro (satis_fiyati * adet). | >= 0 |
| `toplam_maliyet` | DECIMAL(12,2) | Kalemin toplam maliyeti (birim_maliyet * adet). |  |
| `kar` | DECIMAL(12,2) | Kalemin kârı (toplam_tutar - toplam_maliyet). Çok küçük negatif değerler olabilir. |  |
| `raf_omru_gun` | INTEGER | Ürünün raf ömrü (gün); partiden partiye değişebilir. |  |
| `uretilen_adet` | INTEGER | Üretilen adet. Satıra ait stok bilgisidir; satırlar arasında toplanmamalıdır. |  |
| `satilan_adet` | INTEGER | Satılan adet (her zaman adet'e eşit veya büyük). Toplanmamalıdır. |  |
| `satilmayan_adet` | INTEGER | Satılmayan adet (uretilen_adet - satilan_adet). |  |
| `mevcut_stok` | INTEGER | Kalan stok adedi. |  |
| `fire_orani` | DECIMAL(5,1) | Fire yüzdesi (satilmayan_adet / uretilen_adet * 100). Toplanmamalı, ortalaması alınmalıdır. | aralık [0, 100] |

## fct_israf_ve_fire_analizi

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\fct_israf_ve_fire_analizi.sql`

SmartBakery 360 gıda israfı ve fire analizi tablosu. Mağaza, ürün ve tarih bazında satılmayan adet, fire yüzdesi ve parasal fire maliyeti metriklerini hesaplar.

**Birincil anahtar:** `israf_kayit_id`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `israf_kayit_id` | VARCHAR | Tekil anahtar (magaza_id + urun_adi + siparis_tarihi md5 özeti). | not_null, unique |
| `magaza_id` | VARCHAR | Mağaza kodu (ST01, ST02, ST03). | accepted_values, not_null |
| `urun_adi` | VARCHAR | Ürün adı. | not_null, relationships: dim_urunler.urun_adi |
| `siparis_tarihi` | DATE | Satış ve israf tarihi. | not_null, relationships: dim_tarih.tarih |
| `kategori` | VARCHAR | Ürün kategorisi. |  |
| `saklama_tipi` | VARCHAR | Saklama koşulu (Dry Storage, Refrigerated, Room Temperature). |  |
| `bozulabilirlik` | VARCHAR | Bozulma hızı seviyesi (Low, Medium, High, Very High). |  |
| `raf_omru_gun` | INTEGER | Ürünün raf ömrü (gün). |  |
| `mevsim` | VARCHAR | Mevsim bilgisi. |  |
| `hava_durumu` | VARCHAR | Günlük hava durumu. |  |
| `uretilen_adet` | INTEGER | Günlük üretilen toplam ürün adedi. |  |
| `satilan_adet` | INTEGER | Günlük satılan ürün adedi. |  |
| `mevcut_stok` | INTEGER | Gün sonu kalan mevcut stok adedi. |  |
| `satilmayan_adet` | INTEGER | Gün sonunda satılamayan ve israf olan ürün adedi. | >= 0, not_null |
| `fire_orani` | DECIMAL(5,1) | Fire oranı yüzdesi (%0-100). | aralık [0, 100], not_null |
| `birim_maliyet` | DECIMAL(10,2) | Ürünün birim maliyeti. |  |
| `birim_fiyat` | DECIMAL(10,2) | Ürünün liste satış fiyatı. |  |
| `fire_maliyeti` | DECIMAL(12,2) | Parasal fire maliyeti (satılmayan_adet * birim_maliyet). | >= 0, not_null |
| `potansiyel_ciro_kaybi` | DECIMAL(12,2) | İsraf olan ürünlerin satılsaydı getireceği tahmini ciro kaybı (satılmayan_adet * birim_fiyat). |  |

## fct_ideal_uretim_tavsiyesi

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\fct_ideal_uretim_tavsiyesi.sql`

SmartBakery 360 karar destek sistemi ideal günlük üretim tavsiyesi tablosu. Mağaza, ürün ve haftanın günü bazında geçmiş satış ortalamasını ve bozulabilirlik güvenlik payını kullanarak fırın ustasına tavsiye edilen ideal üretim miktarını belirler.

**Birincil anahtar:** `tavsiye_id`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `tavsiye_id` | VARCHAR | Tekil anahtar (magaza_id + urun_adi + haftanin_gunu md5 özeti). | not_null, unique |
| `magaza_id` | VARCHAR | Mağaza kodu (ST01, ST02, ST03). | accepted_values, not_null |
| `urun_adi` | VARCHAR | Ürün adı. | not_null, relationships: dim_urunler.urun_adi |
| `kategori` | VARCHAR | Ürün kategorisi. |  |
| `bozulabilirlik` | VARCHAR | Bozulma hızı seviyesi (Low, Medium, High, Very High). |  |
| `raf_omru_gun` | DECIMAL(6,1) | Ortalama raf ömrü (gün). |  |
| `saklama_tipi` | VARCHAR | Saklama koşulu. |  |
| `haftanin_gunu` | VARCHAR | Haftanın günü. | accepted_values, not_null |
| `haftanin_gunu_no` | INTEGER | Haftanın günü sıralama numarası (1 = Pazartesi, 7 = Pazar). |  |
| `hafta_sonu_mu` | BOOLEAN | Hafta sonu mu (Cumartesi veya Pazar). |  |
| `gozlem_sayisi` | BIGINT | Geçmiş veri setinde bu gün için yapılan toplam gün gözlemi sayısı. |  |
| `ortalama_gunluk_satis` | DECIMAL(10,2) | Geçmiş ortalama günlük satış adedi. |  |
| `min_gunluk_satis` | INTEGER | Geçmişte bu günde görülen en düşük satış adedi. |  |
| `max_gunluk_satis` | INTEGER | Geçmişte bu günde görülen en yüksek satış adedi. |  |
| `ortalama_gecmis_fire_orani` | DECIMAL(5,1) | Geçmiş ortalama fire yüzdesi. |  |
| `guvenlik_stogu_orani` | DECIMAL(3,2) | Dengeli başlangıç tamponu (Very High=%5, High=%7, Medium=%10, Low=%12). Fire/raf ömrü verisiyle ayarlanmıştır; stock-out gözlemi bulunmadığından saha verisiyle doğrulanmalıdır. |  |
| `tavsiye_edilen_uretim_adedi` | INTEGER | Fırın ustasına tavsiye edilen ideal günlük üretim adedi. | >= 1, not_null |
| `ortalama_birim_maliyet` | DECIMAL(10,2) | Ortalama birim maliyet. |  |
| `ortalama_birim_fiyat` | DECIMAL(10,2) | Ortalama liste satış fiyatı. |  |
| `tahmini_uretim_maliyeti` | DECIMAL(12,2) | Tavsiye edilen üretimin toplam tahmini maliyeti (tavsiye_edilen_uretim_adedi * ortalama_birim_maliyet). |  |
| `tahmini_potansiyel_ciro` | DECIMAL(12,2) | Tavsiye edilen üretimin satılması halinde sağlayacağı tahmini ciro (tavsiye_edilen_uretim_adedi * ortalama_birim_fiyat). |  |

## fct_israf_risk_egitim

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\fct_israf_risk_egitim.sql`

Yüksek israf riski modeli için eğitim tablosu (mağaza x ürün x gün, 16.563 satır). Hedefin ham değerini, dönem etiketini, 14 özelliği ve geçmiş-pencere özelliklerini içerir. Eşik tabloda yoktur; hedef eşiğini B eğitim kümesinden hesaplar. Sözleşme: contracts/KARARLAR.md.

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `israf_kayit_id` | VARCHAR | Tekil anahtar (fct_israf_ve_fire_analizi.israf_kayit_id). Model özelliği DEĞİLDİR. | not_null |
| `siparis_tarihi` | DATE | Gözlem günü. Anahtar ve sıralama için; model özelliği DEĞİLDİR. | not_null |
| `donem` | VARCHAR | Zaman ayrımı etiketi: egitim (2023-01-01 ile 2024-09-30) veya test (2024-10-01 ile 2024-12-31). Yalnızca bölmek için; özellik DEĞİLDİR. | accepted_values, not_null |
| `hedef_ham_fire_orani` | DECIMAL(5,1) | Günlük fire oranı yüzdesi (hedefin ham değeri). B hedefi bu değer ile hedef eşiğinden üretir; özellik DEĞİLDİR. | not_null |
| `ref_fire_maliyeti` | DECIMAL(12,2) | Gerçek fire maliyeti. Yalnızca FP/FN maliyet yorumu için referans; özellik ASLA. |  |
| `ref_potansiyel_ciro_kaybi` | DECIMAL(12,2) | Potansiyel ciro kaybı. Yalnızca değerlendirme referansı; özellik ASLA. |  |
| `ref_satilan_adet` | INTEGER | Aynı gün satılan adet. Yalnızca canlı serviste gecmis_satis_ort_k5 değerini yeniden hesaplamak için; özellik ASLA (aynı gün sonucu = sızıntı). | >= 0, not_null |
| `magaza_id` | VARCHAR | Mağaza kodu (ST01, ST02, ST03). Özellik. | not_null |
| `urun_adi` | VARCHAR | Ürün adı (35 ürün). Özellik. | not_null |
| `kategori` | VARCHAR | Ürün kategorisi. Her ürün için tek değerdir; urun_adi'ndan türetilebilir. Özellik. |  |
| `saklama_tipi` | VARCHAR | Saklama koşulu. Her ürün için tek değerdir. Özellik. |  |
| `bozulabilirlik` | VARCHAR | Bozulma hızı (Low, Medium, High, Very High). Her ürün için tek değerdir. Özellik. |  |
| `raf_omru_gun` | INTEGER | Raf ömrü (gün). Tabloda durur ama v1 özellik listesinde YOKTUR: 35 ürünün 34'ünde aynı ürün için değişir ve girdi şemasında yoktur. |  |
| `haftanin_gunu` | VARCHAR | Haftanın günü, İngilizce ad (Monday-Sunday). Özellik. |  |
| `hafta_sonu_mu` | BOOLEAN | Cumartesi veya Pazar mı. Özellik. |  |
| `mevsim` | VARCHAR | Mevsim (Winter, Summer, Monsoon, Autumn). Aralık-Şubat Winter, Mart-Mayıs Summer, Haziran-Eylül Monsoon, Ekim-Kasım Autumn. Özellik. |  |
| `hava_durumu` | VARCHAR | Hava durumu (6 çeşit). Boş değer yoktur; serviste girdide zorunludur. Tahmin olarak önceden bilindiği varsayılır. Özellik. |  |
| `sicaklik` | DECIMAL(4,1) | Sıcaklık (°C, 8,1 ile 44,9). Boş değer yoktur; serviste girdide zorunludur. Özellik. |  |
| `festival_gunu_mu` | BOOLEAN | O gün festival günü mü. 2023-2024 dışında serviste 0 atanır ve uyarı verilir. Özellik. |  |
| `gecmis_fire_ort_k5` | DOUBLE | Aynı mağaza x ürünün BUGÜNDEN ÖNCEKİ son 5 gözleminin ortalama fire oranı (bugün dahil değil). 1-4 gözlemde eldeki kadarıyla ortalama; 0 gözlemde NULL. Özellik. |  |
| `gecmis_satis_ort_k5` | DOUBLE | Aynı mağaza x ürünün bugünden önceki son 5 gözleminin ortalama satılan adedi. 0 gözlemde NULL. Özellik. |  |
| `gecmis_gozlem_sayisi` | BIGINT | Pencerede kullanılan gözlem sayısı (0 ile 5); ortalamaların güvenilirlik göstergesi. Özellik. | not_null |

## dim_musteriler

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\dim_musteriler.sql`

Müşteri boyutu. Her satır bir müşteridir; demografik bilgiler ve satın alma davranışı özeti (sipariş sayısı, harcama, yenilik) içerir. Müşteri segmentasyonu veya churn modeli için temel tablodur.

**Birincil anahtar:** `musteri_id`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `musteri_id` | VARCHAR | Müşteri numarası (tekil). | not_null, unique |
| `musteri_yasi` | INTEGER | Müşterinin yaşı. | aralık [0, 120] |
| `yas_grubu` | VARCHAR | Yaş grubu (16-24, 25-34, 35-44, 45-54, 55+). Verideki en küçük yaş 16'dır. | accepted_values |
| `musteri_cinsiyeti` | VARCHAR | Müşterinin cinsiyeti (Female, Male, Other). |  |
| `musteri_segmenti` | VARCHAR | Müşteri segmenti (Family, Senior Citizen, Student, Young Professional). |  |
| `sadakat_uyesi_mi` | BOOLEAN | Sadakat programı üyesi mi. |  |
| `ilk_siparis_tarihi` | DATE | Müşterinin ilk sipariş tarihi. |  |
| `son_siparis_tarihi` | DATE | Müşterinin son sipariş tarihi. |  |
| `son_siparisten_gecen_gun` | BIGINT | Son siparişten verinin son gününe (2024-12-31) kadar geçen gün sayısı (yenilik / recency). Bugünün tarihine göre değil, veri setinin son gününe göre hesaplanır. | >= 0 |
| `siparis_sayisi` | BIGINT | Müşterinin toplam sipariş sayısı (sıklık / frequency). | >= 1 |
| `toplam_urun_adedi` | INTEGER | Müşterinin satın aldığı toplam ürün adedi. |  |
| `toplam_harcama` | DECIMAL(14,2) | Müşterinin toplam harcaması, indirim sonrası (parasal değer / monetary). |  |
| `toplam_kar` | DECIMAL(14,2) | Müşteriden elde edilen toplam kâr. |  |
| `ortalama_sepet_tutari` | DECIMAL(10,2) | Sipariş başına ortalama harcama. |  |
| `ortalama_puan` | DECIMAL(3,2) | Müşterinin siparişlerine verdiği ortalama puan (sipariş bazında). |  |

## dim_musteri_rfm

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\dim_musteri_rfm.sql`

Müşteri Recency (Yenilik), Frequency (Sıklık) ve Monetary (Parasal Değer) analiz tablosu. 500 müşterinin her birine 1-5 arası ntile puanları ve dokuz müşteri segmentinden birini atar. Eşit R/F/M değerleri `musteri_id` artan sırayla çözülür; en sık mağaza ve favori ödeme yöntemi eşitliğinde alfabetik ilk değer seçilir.

**Birincil anahtar:** `musteri_id`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `musteri_id` | VARCHAR | Müşteri numarası (tekil). | not_null, relationships: dim_musteriler.musteri_id, unique |
| `musteri_yasi` | INTEGER | Müşterinin yaşı. |  |
| `yas_grubu` | VARCHAR | Yaş grubu (16-24, 25-34, 35-44, 45-54, 55+). |  |
| `musteri_cinsiyeti` | VARCHAR | Müşterinin cinsiyeti (Female, Male, Other). |  |
| `musteri_segmenti` | VARCHAR | Müşteri segmenti (Family, Senior Citizen, Student, Young Professional). |  |
| `sadakat_uyesi_mi` | BOOLEAN | Sadakat programı üyesi mi. |  |
| `ilk_siparis_tarihi` | DATE | Müşterinin ilk sipariş tarihi. |  |
| `son_siparis_tarihi` | DATE | Müşterinin son sipariş tarihi. |  |
| `son_siparisten_gecen_gun` | BIGINT | Son siparişten bugüne (veya veri sonuna) kadar geçen gün sayısı (yenilik / recency). | >= 0, not_null |
| `siparis_sayisi` | BIGINT | Toplam sipariş sayısı (sıklık / frequency). | >= 1, not_null |
| `toplam_harcama` | DECIMAL(14,2) | Müşterinin toplam harcama tutarı (parasal değer / monetary). | >= 0, not_null |
| `toplam_kar` | DECIMAL(14,2) | Müşteriden elde edilen toplam net kâr. |  |
| `toplam_urun_adedi` | INTEGER | Müşterinin satın aldığı toplam ürün adedi. |  |
| `ortalama_sepet_tutari` | DECIMAL(10,2) | Sipariş başına ortalama harcama. |  |
| `ortalama_puan` | DECIMAL(3,2) | Müşterinin siparişlerine verdiği ortalama puan. |  |
| `favori_odeme_yontemi` | VARCHAR | En çok tercih ettiği ödeme yöntemi. |  |
| `en_sik_gidilen_magaza` | VARCHAR | En sık alışveriş yaptığı mağaza kodu. |  |
| `r_skoru` | BIGINT | Recency skoru (1-5; 5 en yeni). | aralık [1, 5], not_null |
| `f_skoru` | BIGINT | Frequency skoru (1-5; 5 en sık). | aralık [1, 5], not_null |
| `m_skoru` | BIGINT | Monetary skoru (1-5; 5 en çok harcayan). | aralık [1, 5], not_null |
| `rfm_skoru` | VARCHAR | Üç haneli birleşik RFM skor metni (örn. '555', '321'). |  |
| `rfm_ortalama_skor` | DECIMAL(3,2) | R, F ve M skorlarının aritmetik ortalaması. |  |
| `rfm_segmenti` | VARCHAR | Müşteri RFM segmenti (Şampiyonlar, Sadık Müşteriler, Yeni Müşteriler, Potansiyel Sadıklar, Gelişime Açık, Kaybedilme Riski Yüksek, Dikkat Gerektirenler, Uykudaki Değerliler, Kayıp Müşteriler). | accepted_values, not_null |

## dim_urunler

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\dim_urunler.sql`

Ürün boyutu. Her satır bir üründür; kategori ve saklama bilgileri ile satış, kâr ve fire özetini içerir.

**Birincil anahtar:** `urun_adi`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `urun_adi` | VARCHAR | Ürün adı (tekil). | not_null, unique |
| `kategori` | VARCHAR | Ürün kategorisi. | not_null |
| `saklama_tipi` | VARCHAR | Saklama koşulu (Dry Storage, Refrigerated, Room Temperature). |  |
| `bozulabilirlik` | VARCHAR | Bozulma hızı (Low, Medium, High, Very High). |  |
| `ortalama_birim_fiyat` | DECIMAL(10,2) | Ortalama indirim öncesi birim fiyat (fiyat satırdan satıra değişir). |  |
| `ortalama_birim_maliyet` | DECIMAL(10,2) | Ortalama birim maliyet. |  |
| `ortalama_raf_omru_gun` | DECIMAL(6,1) | Ortalama raf ömrü (gün). |  |
| `toplam_satis_adedi` | INTEGER | Toplam satılan adet. |  |
| `toplam_ciro` | DECIMAL(14,2) | Toplam ciro (indirim sonrası). |  |
| `toplam_kar` | DECIMAL(14,2) | Toplam kâr. |  |
| `kar_marji` | DECIMAL(5,1) | Kâr marjı yüzdesi (toplam_kar / toplam_ciro * 100). |  |
| `ortalama_fire_orani` | DECIMAL(5,1) | Ortalama fire yüzdesi. | aralık [0, 100] |

## dim_tarih

**Şema:** `marts`, **Tip:** table, **Kaynak kod:** `firin_dbt/models\marts\dim_tarih.sql`

Takvim boyutu. Veri aralığındaki (2023-01-01 ile 2024-12-31 arası) her gün için bir satır; mevsim, festival ve hava bilgisi gün düzeyinde burada tutulur.

**Birincil anahtar:** `tarih`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `tarih` | DATE | Gün (tekil). | not_null, unique |
| `yil` | INTEGER | Yıl. |  |
| `ceyrek` | INTEGER | Çeyrek (1-4). |  |
| `ay` | INTEGER | Ay (1-12). |  |
| `ay_adi` | VARCHAR | Ay adı (January-December). |  |
| `gun` | INTEGER | Ayın günü. |  |
| `haftanin_gunu` | VARCHAR | Haftanın günü (Monday-Sunday). |  |
| `haftanin_gunu_no` | INTEGER | Haftanın günü numarası (1 = Pazartesi, 7 = Pazar); sıralama için. |  |
| `hafta_sonu_mu` | BOOLEAN | Cumartesi veya Pazar mı. |  |
| `mevsim` | VARCHAR | Mevsim (Winter, Summer, Monsoon, Autumn). | not_null |
| `festival` | VARCHAR | O günkü festival; yoksa 'No Festival'. |  |
| `festival_gunu_mu` | BOOLEAN | O gün bir festival günü mü. |  |
| `hava_durumu` | VARCHAR | O günkü hava durumu. | not_null |
| `sicaklik` | DECIMAL(4,1) | O günkü sıcaklık (°C). |  |

## stg_firin_satislari

**Şema:** `staging`, **Tip:** view, **Kaynak kod:** `firin_dbt/models\staging\stg_firin_satislari.sql`

Temizlenmiş fırın satış verisi. Her satır bir siparişteki bir ürün kalemidir (siparis_id + urun_adi tekildir). Sütunlar Türkçe adlandırılmış, para ve yüzde sütunları DECIMAL'e çevrilmiş, boş festival/promosyon değerleri doldurulmuştur. Kategori değerleri kaynaktaki gibi İngilizcedir.

**Birincil anahtar:** `siparis_kalem_id`

| Sütun | Tip | Açıklama | Testler |
|---|---|---|---|
| `siparis_kalem_id` | VARCHAR | Satırın tekil anahtarı; siparis_id ve urun_adi'ndan üretilen md5 özeti. | not_null, unique |
| `siparis_id` | VARCHAR | Sipariş numarası. Bir sipariş birden fazla ürün kalemi içerebilir. | not_null |
| `musteri_id` | VARCHAR | Müşteri numarası. | not_null |
| `magaza_id` | VARCHAR | Siparişin verildiği mağaza. | accepted_values |
| `musteri_yasi` | INTEGER | Müşterinin yaşı. |  |
| `musteri_cinsiyeti` | VARCHAR | Müşterinin cinsiyeti. | accepted_values |
| `musteri_segmenti` | VARCHAR | Müşteri segmenti. | accepted_values |
| `sadakat_uyesi_mi` | BOOLEAN | Müşteri sadakat programı üyesi mi (true/false). |  |
| `siparis_tarihi` | DATE | Siparişin tarihi. | not_null |
| `siparis_saati` | TIME | Siparişin saati (ss:dd). |  |
| `siparis_zamani` | TIMESTAMP | Sipariş tarihi ve saatinin birleşimi. |  |
| `yil` | INTEGER | Sipariş yılı. |  |
| `ay` | INTEGER | Sipariş ayı (1-12). |  |
| `gun` | INTEGER | Ayın günü (1-31). |  |
| `haftanin_gunu` | VARCHAR | Haftanın günü (Monday-Sunday). |  |
| `hafta_sonu_mu` | BOOLEAN | Sipariş hafta sonu mu verildi (Cumartesi/Pazar). |  |
| `saat` | INTEGER | Siparişin verildiği günün saati (7-21). |  |
| `mevsim` | VARCHAR | Mevsim (Winter, Summer, Monsoon, Autumn). |  |
| `festival` | VARCHAR | O günkü festival; festival olmayan günlerde 'No Festival'. | not_null |
| `hava_durumu` | VARCHAR | O günkü hava durumu. |  |
| `sicaklik` | DECIMAL(4,1) | O günkü sıcaklık (°C). |  |
| `urun_adi` | VARCHAR | Satılan ürün (35 farklı ürün). | not_null |
| `kategori` | VARCHAR | Ürün kategorisi. | accepted_values |
| `raf_omru_gun` | INTEGER | Ürünün raf ömrü (gün). Aynı ürün için partiden partiye değişebilir. |  |
| `saklama_tipi` | VARCHAR | Saklama koşulu (Dry Storage, Refrigerated, Room Temperature). |  |
| `bozulabilirlik` | VARCHAR | Ürünün bozulma hızı (Low, Medium, High, Very High). |  |
| `adet` | INTEGER | Bu kalemde satılan ürün adedi. |  |
| `birim_fiyat` | DECIMAL(10,2) | İndirim öncesi birim fiyat. |  |
| `birim_maliyet` | DECIMAL(10,2) | Ürünün birim maliyeti. |  |
| `indirim_orani` | DECIMAL(5,1) | Uygulanan indirim yüzdesi (14.7 = %14.7). |  |
| `satis_fiyati` | DECIMAL(10,2) | İndirim sonrası birim satış fiyatı (birim_fiyat * (1 - indirim_orani/100)). |  |
| `toplam_tutar` | DECIMAL(12,2) | Bu kalemin tutarı (satis_fiyati * adet). Siparişin toplamı değil, kalemin toplamıdır. |  |
| `kar` | DECIMAL(12,2) | Bu kalemden elde edilen kâr ((satis_fiyati - birim_maliyet) * adet). |  |
| `odeme_yontemi` | VARCHAR | Ödeme yöntemi. | accepted_values |
| `promosyon_uygulandi_mi` | BOOLEAN | Bu kaleme promosyon uygulandı mı (true/false). |  |
| `promosyon_tipi` | VARCHAR | Promosyon tipi; promosyon yoksa 'No Promotion'. | accepted_values, not_null |
| `musteri_puani` | INTEGER | Müşterinin verdiği puan (1-5). | accepted_values |
| `uretilen_adet` | INTEGER | Ürünün üretilen adedi. Satıra ait stok bilgisidir; satırlar arasında toplanmamalıdır. |  |
| `satilan_adet` | INTEGER | Ürünün satılan adedi (her zaman adet'e eşit veya büyük). Satırlar arasında toplanmamalıdır. |  |
| `satilmayan_adet` | INTEGER | Satılmayan adet (uretilen_adet - satilan_adet). |  |
| `mevcut_stok` | INTEGER | Kalan stok adedi. |  |
| `fire_orani` | DECIMAL(5,1) | Fire yüzdesi (satilmayan_adet / uretilen_adet * 100). Toplanmamalı, ortalaması alınmalıdır. |  |
| `_yuklenme_zamani` | TIMESTAMP WITH TIME ZONE | Ham verinin DuckDB'ye yüklendiği zaman. |  |

## İş kuralı ve mutabakat testleri

Sütun testlerine ek olarak `firin_dbt/tests/` klasöründeki testler:

| Test | Açıklama |
|---|---|
| `assert_fct_israf_risk_egitim_sizinti_yok` | Sızıntı denetimi: eğitim tablosunun sütun kümesi sözleşmedeki 22 sütunla birebir aynı olmalı, geçmiş-pencere özellikleri bugünü içermeyen bağımsız k=5 hesabıyla eşleşmeli, anahtar (mağaza, ürün, tarih) tekil olmalı, dönem sınırları ve soğuk başlangıç kuralı tutmalıdır. |
| `assert_fct_staging_mutabakati` | Mutabakat: fct_satislar ile staging aynı satır sayısına ve ciroya sahip olmalıdır (dönüşümde satır kaybı veya çoğalması yok). |
| `assert_ideal_uretim_is_kurallari` | Güvenlik stoku oranı bozulabilirlik seviyesine ve önerilen üretim miktarı formüle uymalıdır. |
| `assert_musteri_harcamasi_mutabakati` | Mutabakat: dim_musteriler'deki toplam harcama ve sipariş sayısı fct_satislar ile aynı olmalıdır (müşteri özetinde join kaynaklı çoğalma yok). |
| `assert_rfm_tum_segmentler_dolu` | Dokuz RFM segmentinin her birinde en az bir müşteri bulunmalıdır. |
| `assert_tutar_ve_kar_tutarli` | İş kuralı: her kalemde toplam_tutar = satis_fiyati * adet ve kar = toplam_tutar - toplam_maliyet olmalıdır. |
