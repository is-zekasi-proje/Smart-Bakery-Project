# PR Notu: `fct_israf_risk_egitim` (eğitim tablosu, sözleşme, sızıntı koruması)

## Özet
- **Tablo:** `fct_israf_risk_egitim`, grain `magaza_id × urun_adi × siparis_tarihi`, 16.563 satır (egitim 14.449, test 2.114), 22 sütun.
- **Pencere:** `gecmis_*` özellikleri `ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING` ile hesaplanır (bugün dahil değil). 0 gözlemde `NULL` (105 satır, %0,6); 1–4 gözlemde kısmi ortalama. Tabloda hiçbir değer doldurulmaz.
- **Beyaz liste:** 14 özellik (`contracts/ozellik_beyaz_liste.json`). `raf_omru_gun` tabloda durur, v1 özellik listesinde yoktur.
- **Doğrulama:** `dbt build` → 112/112 PASS. Sızıntı testi `assert_fct_israf_risk_egitim_sizinti_yok` modele `fire_orani` eklenince `FAIL 1`, geri alınca PASS verir.

## Plandan bilinçli sapmalar
- Çıktıdaki tek `esik` alanı `karar_esigi` olarak değiştirildi; `hedef_esigi` yalnızca Model Kartı ve `meta.json`'da kalır.
- Hedef sınıf oranı planın ~%25'i yerine ≈ %38,8 (75. yüzdelik 50,0 ve aynı zamanda maksimum değer); "hep 0 de" taban çizgisi ≈ %61. Sebep ve karar: `contracts/KARARLAR.md` Bölüm 7. Hedef tanımı v1'de değiştirilmedi.
- `schema.json`: `hava_durumu` ve `sicaklik` `nullable: false`; `output` bölümü eklendi.

## C için servis entegrasyon notu
1. **Geçmiş pencere:** `serving/predict.py` içinde `scripts/gecmis_pencere.py::hesapla_gecmis_pencere` kullanılmalı. Kaynak: `data/marts/fct_israf_risk_egitim.parquet`; `(magaza_id, urun_adi)` için seçilen tarihten ÖNCEKİ son 5 gözlem, hesap `hedef_ham_fire_orani` ve `ref_satilan_adet` ile yapılır.
2. **Soğuk başlangıç:** geçmişi olmayan çiftte `gecmis_gozlem_sayisi = 0`, ortalamalar `NULL`; Pipeline doldurur. Arayüzde "düşük güvenilirlik" uyarısı önerilir.
3. **Girdi doğrulaması** (`contracts/schema.json`): `magaza_id` ve `urun_adi` izinli değerlerde olmalı; `tarih`, `hava_durumu`, `sicaklik` zorunlu (`nullable: false`), sıcaklık 8,1–44,9. Bilinmeyen mağaza/ürün ve eksik alan için net hata mesajı; uygulama çökmemeli.
4. **Türetilen özellikler:** `haftanin_gunu` ve `hafta_sonu_mu` tarihten; `mevsim` ve `festival_gunu_mu` `dim_tarih`'ten; `kategori`, `saklama_tipi`, `bozulabilirlik` ürün tablosundan (ürün başına tek değer, doğrulandı). Mevsim–ay eşlemesi KARARLAR Bölüm 3'tedir. 2023–2024 dışında `festival_gunu_mu = 0` ve uyarı.
5. **Çıktı:** `yuksek_israf_riski`, `risk_olasiligi`, `karar_esigi`, `model_surumu`.
6. `ref_*` sütunları ve `hedef_ham_fire_orani` model girdisi olarak asla kullanılmaz.