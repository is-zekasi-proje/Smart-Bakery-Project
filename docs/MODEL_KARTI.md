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

---

# Bölüm B: Model ve Değerlendirme

## B0. İçindekiler ve Belge Bilgisi

Bu bölüm, `fct_israf_risk_egitim` veri sözleşmesi üzerinde geliştirilen **yüksek israf riski sınıflandırma modelinin (v1)** yöntemini, doğrulama ve test sonuçlarını, maliyet duyarlılığını, hata analizini, sınırlılıklarını ve işletim esaslarını belgeler. Bölüm A'da yer alan veri, sözleşme ve sızıntı kanıtı bilgileri burada tekrarlanmamış, gerekli yerlerde atıf yapılmıştır.

**İçindekiler**

- B0. İçindekiler ve Belge Bilgisi
- B1. Yönetici Özeti
- B2. İş Problemi, Amaçlanan ve Amaçlanmayan Kullanım
- B3. Veri, Hedef ve Eşik Ayrımı
- B4. Modelleme Akış Şeması
- B5. Yöntem: Ön İşleme Hattı, Aday Modeller ve Doğrulama Tasarımı
- B6. Çapraz Doğrulama Model Kıyası ve Seçim Kuralı
- B7. Karar Eşiği ve Maliyet Duyarlılığı
- B8. Test Dönemi Sonuçları
- B9. Hata Analizi
- B10. Özellik Önemi ve Yorumu
- B11. İş Yorumu
- B12. Sınırlılıklar ve Riskler
- B13. Kullanım ve İşletim
- B14. Yeniden Üretim
- B15. Gelecek Çalışmalar
- B16. Sözlük

Model ve eğitim ortamına ilişkin temel bilgiler Tablo B.1'de özetlenmiştir.

**Tablo B.1: Model kartı künyesi ve artefakt bilgileri (`models/israf_risk_v1.meta.json`, `requirements.txt`)**

| Alan | Değer |
|---|---|
| Model adı / dosyası | `israf_risk_v1` (`models/israf_risk_v1.joblib`) |
| Model sürümü | `v1` |
| Seçilen algoritma | `DecisionTreeClassifier` (`max_depth=8`, `min_samples_leaf=20`, `random_state=42`) |
| Eğitim Git SHA | `a92ff6eb830860f42600f518ae9ad1f61f6ad8f9` |
| Hedef eşiği (`hedef_esigi`) | `50,0` (eğitim kümesi 75. yüzdeliği; `meta.json`'da kayıtlı) |
| Karar eşiği (`karar_esigi`) | `0,36` (eğitim `TimeSeriesSplit(5)` fold dışı maliyet optimizasyonu) |
| Eğitim dönemi | `2023-01-01` – `2024-09-30` (14.449 satır; 5.606 pozitif, %38,8) |
| Test dönemi | `2024-10-01` – `2024-12-31` (2.114 satır; 822 pozitif, %38,9) |
| `python_version` | `3.14.7` (eğitim ortamı; Python `3.12` ile de yüklenmektedir) |
| `scikit-learn` / `joblib` | `1.10.0` / `1.6.0` |
| `pandas` / `pyarrow` / `pytest` | `3.1.0` / `26.0.0` / `9.2.0` |
| Rapor kaynakları | `reports/cv_results.csv`, `reports/model_comparison.csv`, `reports/esik_analizi.csv`, `reports/secim.json`, `reports/metrics.json`, `reports/varsayimlar.md` |

*Yorum:* `models/israf_risk_v1.meta.json` içindeki `features` listesi, `hedef_esigi`, `karar_esigi` ve `sklearn_version` değerleri sözleşme ve eğitim çıktılarıyla uyumludur; bu tutarlılık `tests/test_ml_model.py` içindeki testlerle doğrulanabilmektedir. `Python 3.12` yükleme uyumluluğu repoda betiği bulunmayan tek seferlik bir kontrolle doğrulanmıştır.

---

## B1. Yönetici Özeti

- **Amaç:** Mağaza × ürün × gün düzeyinde, karar anında bilinen 14 özellik kullanılarak gün sonunda yüksek israf riski (`fire_orani >= 50,0`) oluşma olasılığını tahmin etmek ve operasyon ekibine erken uyarı sinyali sunmaktır.
- **Test sonucu (`2024-10-01` – `2024-12-31`, 2.114 satır, `karar_esigi = 0,36`):** Seçilen `DecisionTreeClassifier` modeli `F1 = 0,649`, `recall = 0,742`, `precision = 0,576`, `accuracy = 0,687` ve `ROC-AUC = 0,765` elde etmiştir. Aynı dönemde `DummyClassifier` (`hep 0`) `F1 = 0,000` ve `hep 1` taban çizgisi `F1 = 0,560` vermiştir.
- **En önemli iki sınırlılık:**
  1. **Basit kural karşısında ek katkı görülmemiştir:** Yalnızca `urun_adi` risk oranı kuralı (`0,36` eşiğinde) eğitim foldlarında `F1 = 0,666` / `ROC-AUC = 0,785` (model: `0,661` / `0,777`), testte `F1 = 0,656` / `ROC-AUC = 0,765` (model: `0,649` / `0,765`) üretmiştir. Model bu basit kuraldan daha iyi değildir. *(Kural ve kategori kırılımı değerleri repoda betiği olmayan tek seferlik kontrollerdendir.)*
  2. **Bazı kategorilerde yüksek riskli ürünler kaçırılmaktadır:** Testte `Indian Bakery` ve `Savoury Bakery` kategorilerinde `recall = 0,000`, `Pastry & Sweet` kategorisinde `recall = 0,176` olmuştur.
- **Kullanım önerisi:** v1 modeli **otomatik üretim kısma veya sipariş kararı için kullanılmamalıdır**. Yalnızca uçtan uca tahmin hattının doğrulanması, iş birimleriyle uyarı ekranı denemesi ve gelecekteki veri/hedef iyileştirmeleri için karşılaştırma temeli (baseline) olarak konumlandırılmalıdır.

---

## B2. İş Problemi, Amaçlanan ve Amaçlanmayan Kullanım

Fırın operasyonlarında günlük üretimin bir bölümü gün sonunda satılamayarak fire maliyetine yol açmaktadır. Karar vericilerin, gün başlamadan önce hangi mağaza × ürün çiftlerinde yüksek fire oranı yaşanacağını önceden görmesi, üretim ve takip planlamasında önceliklendirme yapılmasına yardımcı olur.

- **Hedef kullanıcı:** Fırın operasyon yöneticileri, mağaza sorumluları ve veri/ürün ekibi (karar destek amaçlı uyarı tüketicileri).
- **Amaçlanan kullanım:**
  - `magaza_id`, `urun_adi`, `tarih`, `hava_durumu` ve `sicaklik` girdileri `contracts/schema.json` ile doğrulandıktan sonra olasılık tabanlı **erken uyarı** üretmek.
  - Veri hattı, model servisi ve arayüz entegrasyonunu uçtan uca çalıştıran v1 referans modeli olarak hizmet vermek.
  - Sonraki model sürümleri (hedef yeniden tanımı, özellik mühendisliği, kalibrasyon) için ölçülebilir kıyas noktası sağlamak.
- **Amaçlanmayan kullanım:**
  - İnsan onayı olmaksızın doğrudan üretim adedi düşürme, satın alma iptali veya stok kapatma otomasyonu.
  - Ürün fiyatlandırması, personel planlaması veya mağaza kapatma gibi modelin kapsamadığı stratejik kararlar.
  - `2023–2024` dönemi ve şemadaki 3 mağaza / 35 ürün dışındaki yeni ortamlarda doğrulamasız kullanım.
  - `Indian Bakery`, `Savoury Bakery` ve `Pastry & Sweet` kategorilerinde tek başına risk eleme aracı olarak kullanım.

---

## B3. Veri, Hedef ve Eşik Ayrımı

Veri kaynağı (`fct_israf_risk_egitim.parquet`), dönem ayrımı, 14 özelliklik beyaz liste, yasaklı sütunlar, `k = 5` geçmiş pencere tanımı, soğuk başlangıç gözlemleri ve sızıntı kırılma kanıtı (`FAIL 1`) **Bölüm A**'da ayrıntılı olarak verilmiştir (`docs/MODEL_KARTI.md` Bölüm A ve `contracts/KARARLAR.md`).

Modelleme ve değerlendirme açısından iki farklı eşik kavramı kesin olarak ayrılır:

- **`hedef_esigi` (`50,0`):** Eğitim kümesindeki `hedef_ham_fire_orani` sütununun 75. yüzdeliğidir (`np.quantile(..., 0.75)`). Sürekli fire oranını ikili hedefe dönüştürür (`yuksek_israf_riski = 1` ise `hedef_ham_fire_orani >= hedef_esigi`, değilse `0`). Yalnızca eğitim kümesinden hesaplanır; dbt tablosunda ve servis çıktısında yer almaz, `meta.json` içinde saklanır. `[VARSAYIM]` (`contracts/KARARLAR.md` Bölüm 1).
- **`karar_esigi` (`0,36`):** Eğitilen modelin ürettiği pozitif sınıf olasılığını (`risk_olasiligi`) 0/1 kararına çeviren eşiktir (`olasilik >= karar_esigi`). Eğitim dönemi `TimeSeriesSplit(5)` fold dışı olasılıkları üzerinde maliyet fonksiyonuyla seçilir (test verisine bakılmaz) ve servis çıktısında `karar_esigi` alanında döndürülür.

`hedef_esigi` problemin etiketini, `karar_esigi` ise modelin alarm hassasiyetini belirler. Test kümesinin 75. yüzdeliği yalnızca bilgi amaçlı kontrol edilmiştir; hiçbir eğitim veya seçim adımına girmemiştir.

---

## B4. Modelleme Akış Şeması

Eğitim, doğrulama, eşik seçimi, final eğitim ve test değerlendirme adımlarının uçtan uca akışı Şekil B.1'de gösterilmektedir.

```mermaid
flowchart TD
    A["Parquet eğitim tablosu (fct_israf_risk_egitim.parquet)"] --> B["Dönem ayrımı (donem = egitim / test)"]
    B --> C["Eğitim dönemi (14.449 satır, 2023-01-01 - 2024-09-30)"]
    B --> D["Test dönemi (2.114 satır, 2024-10-01 - 2024-12-31)"]
    C --> E["hedef_esigi = 75. yüzdelik (50,0)"]
    E --> F["İkili hedef üretimi (hedef_ham_fire_orani >= 50,0)"]
    F --> G["Özellik seçimi (14 beyaz liste özelliği)"]
    G --> H["Pipeline (OneHot / StandardScaler / Median Imputer)"]
    H --> I["TimeSeriesSplit(5) CV (12.085 OOF satırı)"]
    H --> J["StratifiedKFold(5) (yalnızca karşılaştırma)"]
    I --> K["Model seçimi (0,50 eşiğinde F1 + 0,005 sadelik kuralı)"]
    K --> L["Maliyet duyarlılığı (c = FN / FP = 2,358)"]
    L --> M["karar_esigi = 0,36 (c/2 - c - 2c kontrolü)"]
    M --> N["Final eğitim (yalnızca eğitim dönemi)"]
    N --> P["Tek seferlik test skorlama"]
    D --> P
    E --> P
    P --> O["Artefaktlar (joblib, meta.json, metrics.json)"]
```

**Şekil B.1:** Eğitimden test değerlendirmesi ve model artefaktı üretimine kadar olan akış.

---

## B5. Yöntem: Ön İşleme Hattı, Aday Modeller ve Doğrulama Tasarımı

### B5.1. Ön İşleme Hattı (`ml/pipeline.py`)

- **Ne yapıldı:** Tüm ön işleme adımları tek bir `scikit-learn` `Pipeline` (`ColumnTransformer` + tahminci) içinde kapsüllendi:
  - 8 kategorik özellik (`magaza_id`, `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`, `haftanin_gunu`, `mevsim`, `hava_durumu`): `OneHotEncoder(handle_unknown="ignore")`.
  - 2 eksiksiz sayısal özellik (`sicaklik`, `gecmis_gozlem_sayisi`): `StandardScaler()`.
  - 2 geçmiş pencere ortalaması (`gecmis_fire_ort_k5`, `gecmis_satis_ort_k5`): `gecmis_sayisal_cevir` → `SimpleImputer(strategy="median")` → `StandardScaler()`.
  - 2 ikili özellik (`hafta_sonu_mu`, `festival_gunu_mu`): `bool_iki_durumlu_cevir` (0/1 tam sayı doğrulaması; boş değer kabul edilmez).
  - `remainder="drop"` ile beyaz liste dışındaki her sütun dışlanır.
- **Neden:** Her doğrulama katında (ve final eğitimde) ölçekleme, medyan doldurma ve kategori kodlamasının yalnızca ilgili eğitim alt kümesine uygulanmasını (`fit`) garanti ederek sızıntıyı önler ve serviste tek nesne (`joblib`) ile aynı dönüşümlerin çalışmasını sağlar.
- **Alternatifi:** Özellik dönüşümlerini eğitimden önce tüm tablo üzerinde uygulamak veya `hava_durumu`/`sicaklik` için imputer kurmak.
- **Bedeli:** `handle_unknown="ignore"` sayesinde şemada olmayan bir kategori geldiğinde model hata vermez, tüm ikili kod (dummy) sütunları 0 olur; bu nedenle girdi doğrulaması servis/uygulama katmanında zorunludur (bkz. B13). Ayrıca `DecisionTreeClassifier` ve `RandomForestClassifier` için `StandardScaler` zorunlu değildir ancak aynı hattın doğrusal modelle (`LogisticRegression`) adil kıyaslanmasını sağlar.

### B5.2. Aday Modeller ve Hiperparametre Izgarası (`ml/degerlendirme.py`)

Sınıflandırma görevi için küçük, belgelenmiş ve deterministik (`random_state=42`) bir ızgara kurulmuştur. Tüm yapılandırmalar Tablo B.2'de listelenmiştir.

**Tablo B.2: Değerlendirilen aday modeller ve hiperparametre ızgarası (`ml/degerlendirme.py`, toplam 16 yapılandırma)**

| Model ailesi | Yapılandırma sayısı | Parametreler | Aday mı? |
|---|---:|---|---|
| `DummyClassifier` | 1 | `strategy="most_frequent"` (hep 0) | Hayır (taban çizgisi) |
| `LogisticRegression` | 3 | `C ∈ {0,1; 1,0; 10,0}`, `max_iter=1000`, `random_state=42` | Evet |
| `DecisionTreeClassifier` | 6 | `max_depth ∈ {3, 5, 8}`, `min_samples_leaf ∈ {5, 20}`, `random_state=42` | Evet |
| `RandomForestClassifier` | 6 | `n_estimators=200`, `max_depth ∈ {5, 8, 12}`, `min_samples_leaf ∈ {5, 20}`, `n_jobs=1`, `random_state=42` | Evet |

*Yorum:* Üç farklı model ailesi (doğrusal, tek ağaç, topluluk ağaç) ile yorumlanabilirlik, doğrusal olmayan etkileşimleri yakalama ve varyans kontrolü arasında dengeli bir kıyas hedeflenmiştir. `RandomForestClassifier` için `n_jobs=1` deterministikliği ve küçük veri boyutunda tekrarlanabilirliği korumak için seçilmiştir.

### B5.3. Doğrulama Tasarımı: `TimeSeriesSplit(5)` ve `StratifiedKFold(5)`

- **Ne yapıldı:** Sıralı benzersiz tarihler üzerinde çalışan 5 katlı genişleyen pencereli `TimeSeriesSplit(5)` birincil doğrulama yöntemi olarak kuruldu (`tarih_bazli_ts_bol`). Aynı günün tüm satırları aynı katta tutulur ve her katta `max(train_tarih) < min(val_tarih)` koşulu kod içinde `AssertionError` ile zorunlu kılınır. Kat sınırları Tablo B.3'tedir.
- **Neden:** Üretimde model yalnızca geçmiş veriyi görerek gelecekteki günleri tahmin edecektir. Tarih tabanlı bölme, gelecekteki hava/talep örüntülerinin veya aynı güne ait diğer mağaza/ürün kayıtlarının eğitim katına sızmasını engeller.
- **Alternatifi:** `StratifiedKFold(5, shuffle=True, random_state=42)` (karşılaştırma amaçlı çalıştırıldı; seçimde ve eşik hesabında kullanılmadı).
- **Bedeli:** İlk eğitim bloğu (2.364 satır, `2023-01-01` – `2023-04-19`) hiçbir doğrulama katında yer almaz; bu nedenle fold dışı (OOF) değerlendirme 14.449 eğitim satırının `12.085`'ini kapsar. İlk katlar görece küçük eğitim pencerelerine sahiptir.

**Tablo B.3: `TimeSeriesSplit(5)` kat sınırları (eğitim dönemi, 14.449 satır, 12.085 OOF satırı)**

| Kat (Fold) | Eğitim aralığı | Eğitim satır (`n_train`) | Doğrulama aralığı | Doğrulama satır (`n_val`) |
|---:|---|---:|---|---:|
| 1 | `2023-01-01` – `2023-04-19` | 2.364 | `2023-04-20` – `2023-08-03` | 2.286 |
| 2 | `2023-01-01` – `2023-08-03` | 4.650 | `2023-08-04` – `2023-11-17` | 2.534 |
| 3 | `2023-01-01` – `2023-11-17` | 7.184 | `2023-11-18` – `2024-03-02` | 2.415 |
| 4 | `2023-01-01` – `2024-03-02` | 9.599 | `2024-03-03` – `2024-06-16` | 2.433 |
| 5 | `2023-01-01` – `2024-06-16` | 12.032 | `2024-06-17` – `2024-09-30` | 2.417 |

*Yorum:* Tüm doğrulama katları 2.286–2.534 satır arasında dengelidir ve farklı mevsim dönemlerini kapsamaktadır. Karşılaştırma amacıyla çalıştırılan `StratifiedKFold(5)` düzeninde ilk 4 kat `11.559` eğitim / `2.890` doğrulama, 5. kat `11.560` eğitim / `2.889` doğrulama satırına sahiptir.

---

## B6. Çapraz Doğrulama Model Kıyası ve Seçim Kuralı

Tüm aday modellerin `0,50` varsayılan olasılık eşiğindeki fold ortalama ve standart sapma sonuçları Tablo B.4 (`TimeSeriesSplit(5)`) ve Tablo B.5'te (`StratifiedKFold(5)`) verilmiştir.

**Tablo B.4: `TimeSeriesSplit(5)` model kıyası (eğitim dönemi, 0,50 olasılık eşiği, 5 kat ortalaması ± std)**

| Model | Parametreler | Accuracy | Precision | Recall | F1 | ROC-AUC | Seçildi mi? |
|---|---|---:|---:|---:|---:|---:|---|
| `DecisionTreeClassifier` | `depth=8, leaf=5` | `0,695` ± `0,012` | `0,584` ± `0,008` | `0,703` ± `0,051` | `0,637` ± `0,019` | `0,769` ± `0,007` | Hayır |
| **`DecisionTreeClassifier`** | **`depth=8, leaf=20`** | **`0,699` ± `0,019`** | **`0,593` ± `0,014`** | **`0,687` ± `0,056`** | **`0,635` ± `0,023`** | **`0,777` ± `0,009`** | **Evet** |
| `LogisticRegression` | `C=10,0` | `0,714` ± `0,011` | `0,623` ± `0,015` | `0,640` ± `0,060` | `0,630` ± `0,023` | `0,793` ± `0,007` | Hayır |
| `LogisticRegression` | `C=1,0` | `0,715` ± `0,012` | `0,627` ± `0,014` | `0,635` ± `0,058` | `0,629` ± `0,023` | `0,794` ± `0,007` | Hayır |
| `LogisticRegression` | `C=0,1` | `0,713` ± `0,009` | `0,630` ± `0,013` | `0,607` ± `0,056` | `0,617` ± `0,027` | `0,792` ± `0,006` | Hayır |
| `RandomForestClassifier` | `depth=12, leaf=20` | `0,715` ± `0,015` | `0,660` ± `0,019` | `0,534` ± `0,080` | `0,587` ± `0,040` | `0,790` ± `0,007` | Hayır |
| `RandomForestClassifier` | `depth=12, leaf=5` | `0,712` ± `0,015` | `0,651` ± `0,016` | `0,539` ± `0,082` | `0,586` ± `0,041` | `0,791` ± `0,008` | Hayır |
| `RandomForestClassifier` | `depth=8, leaf=20` | `0,714` ± `0,015` | `0,683` ± `0,033` | `0,482` ± `0,101` | `0,558` ± `0,051` | `0,788` ± `0,006` | Hayır |
| `RandomForestClassifier` | `depth=8, leaf=5` | `0,713` ± `0,014` | `0,685` ± `0,032` | `0,473` ± `0,093` | `0,554` ± `0,048` | `0,789` ± `0,007` | Hayır |
| `RandomForestClassifier` | `depth=5, leaf=20` | `0,712` ± `0,016` | `0,707` ± `0,034` | `0,430` ± `0,080` | `0,530` ± `0,046` | `0,782` ± `0,007` | Hayır |
| `RandomForestClassifier` | `depth=5, leaf=5` | `0,711` ± `0,014` | `0,708` ± `0,036` | `0,428` ± `0,082` | `0,528` ± `0,048` | `0,782` ± `0,007` | Hayır |
| `DecisionTreeClassifier` | `depth=5, leaf=5` | `0,691` ± `0,027` | `0,738` ± `0,114` | `0,394` ± `0,236` | `0,468` ± `0,102` | `0,755` ± `0,009` | Hayır |
| `DecisionTreeClassifier` | `depth=5, leaf=20` | `0,691` ± `0,028` | `0,743` ± `0,121` | `0,393` ± `0,236` | `0,467` ± `0,103` | `0,757` ± `0,009` | Hayır |
| `DecisionTreeClassifier` | `depth=3, leaf=5` | `0,682` ± `0,023` | `0,735` ± `0,114` | `0,369` ± `0,256` | `0,438` ± `0,121` | `0,734` ± `0,012` | Hayır |
| `DecisionTreeClassifier` | `depth=3, leaf=20` | `0,682` ± `0,023` | `0,735` ± `0,114` | `0,369` ± `0,256` | `0,438` ± `0,121` | `0,734` ± `0,012` | Hayır |
| `DummyClassifier` | `most_frequent` | `0,617` ± `0,021` | `0,000` ± `0,000` | `0,000` ± `0,000` | `0,000` ± `0,000` | `0,500` ± `0,000` | — |

*Yorum:* `0,50` eşiğinde en yüksek `F1` skorunu `DecisionTreeClassifier (depth=8, leaf=5)` (`0,637`) almıştır. Buna karşılık **9 aday model** (`LogisticRegression` 3 yapılandırma ve `RandomForestClassifier` 6 yapılandırma) seçilen ağaçtan daha yüksek `ROC-AUC` (`0,782`–`0,794`) üretmiştir. `0,50` eşiğindeki `RandomForest` düşük `recall` (`0,428`–`0,539`) nedeniyle `F1` sıralamasında geride kalmıştır. Aynı katlarda `hep 1` tahmini fold ortalamasında `F1 = 0,553` üretmiştir (seçilen ağacın `0,50` eşiğindeki farkı `+0,082`).

**Tablo B.5: `StratifiedKFold(5, shuffle=True)` model kıyası (eğitim dönemi, 0,50 olasılık eşiği, yalnızca karşılaştırma amaçlı)**

| Model | Parametreler | Accuracy | Precision | Recall | F1 | ROC-AUC |
|---|---|---:|---:|---:|---:|---:|
| `LogisticRegression` | `C=10,0` | `0,718` ± `0,011` | `0,646` ± `0,015` | `0,604` ± `0,026` | `0,624` ± `0,018` | `0,797` ± `0,010` |
| `LogisticRegression` | `C=1,0` | `0,718` ± `0,013` | `0,647` ± `0,017` | `0,603` ± `0,028` | `0,624` ± `0,021` | `0,797` ± `0,010` |
| `LogisticRegression` | `C=0,1` | `0,716` ± `0,010` | `0,645` ± `0,014` | `0,597` ± `0,024` | `0,620` ± `0,016` | `0,796` ± `0,009` |
| `DecisionTreeClassifier` | `depth=8, leaf=20` | `0,706` ± `0,005` | `0,638` ± `0,066` | `0,616` ± `0,141` | `0,612` ± `0,062` | `0,782` ± `0,006` |
| `DecisionTreeClassifier` | `depth=8, leaf=5` | `0,705` ± `0,006` | `0,638` ± `0,070` | `0,614` ± `0,147` | `0,610` ± `0,066` | `0,777` ± `0,009` |
| `RandomForestClassifier` | `depth=12, leaf=5` | `0,713` ± `0,012` | `0,680` ± `0,020` | `0,491` ± `0,037` | `0,570` ± `0,027` | `0,794` ± `0,008` |
| `RandomForestClassifier` | `depth=12, leaf=20` | `0,710` ± `0,012` | `0,680` ± `0,018` | `0,479` ± `0,036` | `0,562` ± `0,028` | `0,794` ± `0,008` |
| `RandomForestClassifier` | `depth=8, leaf=20` | `0,710` ± `0,008` | `0,716` ± `0,017` | `0,418` ± `0,013` | `0,528` ± `0,015` | `0,791` ± `0,008` |
| `RandomForestClassifier` | `depth=8, leaf=5` | `0,710` ± `0,010` | `0,719` ± `0,017` | `0,414` ± `0,022` | `0,525` ± `0,022` | `0,792` ± `0,008` |
| `RandomForestClassifier` | `depth=5, leaf=5` | `0,706` ± `0,009` | `0,730` ± `0,018` | `0,385` ± `0,020` | `0,504` ± `0,020` | `0,783` ± `0,008` |
| `RandomForestClassifier` | `depth=5, leaf=20` | `0,707` ± `0,010` | `0,740` ± `0,022` | `0,379` ± `0,021` | `0,501` ± `0,022` | `0,783` ± `0,008` |
| `DecisionTreeClassifier` | `depth=5, leaf=5` | `0,699` ± `0,013` | `0,768` ± `0,052` | `0,322` ± `0,038` | `0,453` ± `0,036` | `0,760` ± `0,011` |
| `DecisionTreeClassifier` | `depth=5, leaf=20` | `0,699` ± `0,013` | `0,775` ± `0,053` | `0,318` ± `0,035` | `0,449` ± `0,034` | `0,761` ± `0,010` |
| `DecisionTreeClassifier` | `depth=3, leaf=20` | `0,689` ± `0,006` | `0,741` ± `0,068` | `0,318` ± `0,059` | `0,440` ± `0,044` | `0,738` ± `0,008` |
| `DecisionTreeClassifier` | `depth=3, leaf=5` | `0,689` ± `0,006` | `0,741` ± `0,068` | `0,318` ± `0,059` | `0,440` ± `0,044` | `0,738` ± `0,008` |
| `DummyClassifier` | `most_frequent` | `0,612` ± `0,000` | `0,000` ± `0,000` | `0,000` ± `0,000` | `0,000` ± `0,000` | `0,500` ± `0,000` |

*Yorum (`TimeSeriesSplit` ile `StratifiedKFold` farkı):* Tablo B.4 ve Tablo B.5 birlikte incelendiğinde iki belirgin fark görülmektedir. İlk olarak, `StratifiedKFold`'da `ROC-AUC` skorları hemen tüm modellerde hafifçe daha yüksektir (`DT (8, 20)`: `0,782` vs `0,777`; `LR C=1,0`: `0,797` vs `0,794`; `RF (12, 5)`: `0,794` vs `0,791`). İkinci olarak, `0,50` eşiğindeki `F1` sıralaması değişmektedir: `StratifiedKFold`'da en yüksek `F1` skoru `LogisticRegression` ailesindedir (`0,624`), `TimeSeriesSplit`'te ise `DecisionTreeClassifier` öne geçmektedir (`0,637` ve `0,635`). Ayrıca `DT (8, 20)` için `F1` standart sapması `StratifiedKFold`'da (`0,062`) `TimeSeriesSplit`'e (`0,023`) göre çok daha yüksektir. Bu sonuç, doğrulama bölmesinin yalnızca skoru değil, `0,50` eşiğindeki model sıralamasını da etkilediğini göstermektedir.

### B6.1. Seçim Kuralı ve Maliyette Daha İyi Modeller

- **Ne yapıldı:** `TimeSeriesSplit(5)` `f1_mean` (`0,50` eşiğinde) en yüksek değere (`DT (8, 5)`: `0,637`) `0,005`'ten (`SADELIK_ESIGI`) daha yakın olan adaylar arasından en sade model seçildi (`LogisticRegression < DecisionTreeClassifier < RandomForestClassifier`; ağaç içinde küçük `max_depth` ve büyük `min_samples_leaf`). Böylece `DT (8, 20)` (`F1 = 0,635`, en iyiden fark `-0,002`) seçildi. `0,36` karar eşiğinde aynı modelin birleşik fold dışı `F1` değeri `0,661` (`recall = 0,796`) olmuştur.
- **Neden:** Tek bir sabit olasılık eşiğinde yüksek F1 veren modeller arasında aşırı öğrenmeyi azaltmak ve daha sade/düzenlileştirilmiş yapıyı (`min_samples_leaf=20`) tercih etmek amaçlanmıştır.
- **Alternatifi:** Modelleri `ROC-AUC` veya doğrudan optimize edilmiş maliyet (`c × FN + FP`) skoruna göre seçmek.
- **Bedeli (eşik uyuşmazlığı):** Model seçimi `0,50` eşiğindeki `F1` ile, karar eşiği ise sonradan maliyet fonksiyonuyla belirlenmiştir. Repoda betiği bulunmayan tek seferlik doğrulama kontrollerinde, her model kendi optimum eşiğinde değerlendirildiğinde aşağıdaki modellerin **daha düşük maliyet** ve **daha yüksek genel ayrım gücü (`ROC-AUC`)** verdiği görülmüştür:
  - **Ortalama birim maliyet oranlı toplam maliyet (`c × FN + FP`, fold dışı, her model kendi eşiğinde):** `DecisionTreeClassifier (8, 20)` `5.052,0` (`0,36`; Tablo B.8'deki iki ondalıklı karşılığı `5.052,01`); `LogisticRegression (C=10,0)` `4.934,0` (`0,32`); `RandomForestClassifier (max_depth=12, min_samples_leaf=20)` `4.977,3` (`0,36`).
  - **Satır bazlı fire maliyeti ve marj:** `DecisionTreeClassifier (8, 20)` `112.745` (`0,36`); `LogisticRegression (C=1,0)` `108.477` (`0,42`).

### B6.2. Eğitim Fold Dışı Kategori Kıyası: Karar Ağacı ve `LogisticRegression (C=10,0)`

Algoritma değişikliğinin zayıf kategorilerdeki sorunu çözüp çözmediğini görmek amacıyla yapılan (repoda betiği bulunmayan) tek seferlik kontrolde `DecisionTreeClassifier (8, 20)` ile `LogisticRegression (C=10,0)` karşılaştırılmıştır. Genel metrikler Tablo B.6'da, kategori bazlı `recall` değerleri Tablo B.7'dedir.

**Tablo B.6: Eğitim fold dışı genel kıyas (`TimeSeriesSplit(5)`, 12.085 OOF satırı; AUC fold ortalaması, F1 ve recall birleşik)**

| Model | Karar eşiği | ROC-AUC (fold ort.) | F1 (OOF birleşik) | Recall (OOF birleşik) |
|---|---:|---:|---:|---:|
| `DecisionTreeClassifier (8, 20)` | `0,36` | `0,777` | `0,661` | `0,796` |
| `LogisticRegression (C=10,0)` | `0,36` | `0,793` | `0,668` | `0,784` |
| `LogisticRegression (C=10,0)` | `0,42` | `0,793` | `0,669` | `0,760` |

*Yorum:* `LogisticRegression (C=10,0)` genel `ROC-AUC` (`+0,017`; yuvarlanmamış değerlerden hesaplanmıştır) ve `F1` (`+0,007` ile `+0,008`) değerlerinde hafifçe öndedir; buna karşılık `DecisionTreeClassifier` `0,36` eşiğinde biraz daha yüksek genel `recall` (`0,796`) vermektedir. *(Kaynak: repoda betiği olmayan tek seferlik kontrol.)*

**Tablo B.7: Eğitim fold dışı kategori bazlı recall kıyası (`TimeSeriesSplit(5)`, 12.085 OOF satırı; repoda betiği olmayan tek seferlik kontrol)**

| Kategori | Satır (`n`) | Pozitif oranı | Recall: Ağaç (`0,36`) | Recall: LR `C=10,0` (`0,36`) | Recall: LR `C=10,0` (`0,42`) | Ağaç alarm oranı (`0,36`) |
|---|---:|---:|---:|---:|---:|---:|
| Beverages | 1.971 | %46,7 | `0,886` | `0,912` | `0,909` | %83,7 |
| Bread & Daily | 1.589 | %35,3 | `0,907` | `0,930` | `0,911` | %62,3 |
| Cakes | 1.436 | %75,1 | `0,981` | `0,984` | `0,983` | %96,5 |
| Dairy & Spreads | 2.259 | %51,8 | `0,885` | `0,806` | `0,796` | %79,0 |
| Indian Bakery | 1.903 | %9,9 | `0,196` | `0,079` | `0,032` | %7,1 |
| Pastry & Sweet | 2.321 | %28,8 | `0,330` | `0,359` | `0,247` | %23,8 |
| Savoury Bakery | 606 | %5,3 | `0,000` | `0,000` | `0,000` | %0,8 |

*Yorum:* `LogisticRegression` genel `ROC-AUC` ve `F1`'de hafif önde olmasına karşın `Indian Bakery` kategorisinde karar ağacından belirgin biçimde daha zayıftır (`0,079` ve `0,032` karşısında `0,196`), `Dairy & Spreads`'te de daha düşük `recall` üretmektedir (`0,806` ve `0,796` karşısında `0,885`). `Pastry & Sweet`'te yalnızca `0,36` eşiğinde biraz daha iyidir (`0,359` karşısında `0,330`). `Savoury Bakery` üç durumda da `0,000` vermektedir. Bu tablo, karşılaştırılan iki model arasında algoritma değiştirmenin zayıf kategori sorununu tek başına çözmediğini göstermektedir.

---

## B7. Karar Eşiği ve Maliyet Duyarlılığı

### B7.1. Maliyet Formülü ve Birim Bedel Varsayımları

Olasılık eşiği `karar_esigi`, seçilen modelin `TimeSeriesSplit(5)` fold dışı olasılıkları (`12.085` satır) üzerinde `0,05`–`0,95` aralığında (`0,01` adımlarla) aşağıdaki toplam maliyeti en küçük yapan değer olarak seçilmiştir:

$$\text{Toplam Maliyet} = c \cdot \text{FN} + 1 \cdot \text{FP}, \qquad c = \frac{\text{FN bedeli}}{\text{FP bedeli}}$$

- **`fn_bedeli` (`79,78`; tam değer `79,779686`):** Eğitim döneminde `y == 1` satırlarının ortalama `ref_fire_maliyeti` değeridir. **`[VARSAYIM]`**: Kaçırılan yüksek riskli satırın ortalama `ref_fire_maliyeti` kadar maliyet doğurduğu varsayılmaktadır; gerçek operasyonel müdahalenin fireyi hangi oranda önlediği veriyle doğrulanmamıştır.
- **`fp_bedeli` (`33,83`; tam değer `33,832698`):** `data/marts/fct_satislar.parquet` içinde `siparis_tarihi <= 2024-09-30` (dahil) satırlarının ortalama `satis_fiyati - birim_maliyet` (birim satış marjı) değeridir. **`[VARSAYIM]`**: Yanlış alarm durumunda üretimin bir adet azaltıldığı ve bir adet kayıp satış marjı oluştuğu varsayılmaktadır.
- **Maliyet oranı `c = FN / FP = 2,358` (`2,358065`):** Hem pay hem payda varsayımlara dayandığından maliyet oranı **`[VARSAYIM]`** niteliğindedir. *(Not: Yuvarlanmış `79,78 / 33,83` yerine `reports/secim.json`'daki tam hassasiyetli değer kullanılmıştır.)*
- **Karar gerekçesi:**
  - *Ne yapıldı:* `0,50` yerine maliyet oranına (`c = 2,358`) göre en düşük toplam maliyetli eşik (`0,36`) seçildi.
  - *Neden:* Kaçırılan yüksek riskli günlerin (FN) varsayılan birim maliyeti yanlış alarmlardan (FP) daha yüksektir.
  - *Alternatifi:* `0,50` varsayılan eşiği, F1 maksimizasyonu veya sabit bir alarm oranı hedeflemek.
  - *Bedeli:* Alarm yükü `%44,4`'ten (`0,50` eşiğindeki OOF oranı) `%53,8`'e yükselir ve sonuç, varsayılan `c` değerine oldukça duyarlıdır.

### B7.2. `c/2`, `c`, `2c` Duyarlılık Analizi

Varsayılan maliyet oranının belirsizliğini ölçmek için `c/2`, `c` ve `2c` senaryoları Tablo B.8'de karşılaştırılmıştır.

**Tablo B.8: Maliyet oranı duyarlılık analizi (eğitim OOF, 12.085 satır, `DecisionTreeClassifier (8, 20)`)**

| Senaryo | Maliyet oranı | En iyi eşik | TP | FP | TN | FN | Alarm oranı | Toplam maliyet (`c·FN + FP`) | FN `ref_fire_maliyeti` (OOF) | FP `ref_potansiyel_ciro_kaybi` (OOF)* |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `c/2` | `1,179` | `0,44` | 3.343 | 2.323 | 5.142 | 1.277 | %46,9 | `3.828,62` | `40.053,18` | `209.546,17` |
| **`c`** | **`2,358`** | **`0,36`** | **3.676** | **2.826** | **4.639** | **944** | **%53,8** | **`5.052,01`** | **`24.435,34`** | **`240.468,15`** |
| `2c` | `4,716` | `0,14` | 4.431 | 5.113 | 2.352 | 189 | %79,0 | `6.004,35` | `5.541,27` | `356.864,20` |

*\*`FP ref_potansiyel_ciro_kaybi` yalnızca referans bilgisidir; gerçek FP maliyeti değildir, eşik hesabında kullanılmaz ve `FN ref_fire_maliyeti` ile doğrudan karşılaştırılamaz (bkz. B11).*

*Yorum:* Maliyet oranı `c/2`–`2c` aralığında değiştirildiğinde en iyi eşik `0,14` ile `0,44` arasında `0,30` birim oynamakta, alarm oranı ise `%46,9` ile `%79,0` arasında `32,1` yüzde puan değişmektedir. Seçilen `c` senaryosunda (`0,36`) model, aynı OOF satırlarındaki `hep 1` taban çizgisine göre (`F1 = 0,553`, maliyet `7.465,00`, `FP = 7.465`, `FN = 0`) **`+0,108` daha yüksek F1** (`0,661`) ve **`-2.412,99` daha düşük toplam maliyet** (`5.052,01`) elde etmiştir.

---

## B8. Test Dönemi Sonuçları

Model ve karar eşiği (`0,36`) sabitlendikten sonra test dönemi (`2024-10-01` – `2024-12-31`, `2.114` satır, `822` pozitif / `%38,9`) yalnızca bir kez skorlanmıştır (`reports/metrics.json`). Sonuçlar Tablo B.9'da, karmaşıklık matrisi Tablo B.10'da, CV ile test karşılaştırması ise Tablo B.11'de sunulmaktadır.

**Tablo B.9: Test dönemi performans sonuçları ve taban çizgileri (test dönemi, 2.114 satır, `karar_esigi = 0,36`)**

| Yöntem | Accuracy | Precision | Recall | F1 | ROC-AUC | Alarm oranı | FN `ref_fire_maliyeti` toplamı | FP `ref_potansiyel_ciro_kaybi` toplamı* |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`DecisionTreeClassifier (8, 20)`** | **`0,687`** | **`0,576`** | **`0,742`** | **`0,649`** | **`0,765`** | **%50,1** | **`6.988,29`** | **`39.413,36`** |
| `DummyClassifier` (`hep 0`) | `0,611` | `0,000` | `0,000` | `0,000` | `0,500` | %0,0 | `64.454,12` | `0,00` |
| `Hep 1` | `0,389` | `0,389` | `1,000` | `0,560` | `0,500` | %100,0 | `0,00` | `98.247,45` |

*\*`FP ref_potansiyel_ciro_kaybi` gerçek FP maliyeti değildir; `FN ref_fire_maliyeti` ile kıyaslanmamalıdır. Veri setinde para birimi tanımlı değildir.*

*Yorum:* Model, `DummyClassifier` (`F1 = 0,000`, `ROC-AUC = 0,500`) ve `hep 1` (`F1 = 0,560`, `ROC-AUC = 0,500`) taban çizgilerini geride bırakmıştır. Ancak B12'de belirtildiği üzere yalnızca `urun_adi` risk oranı kuralı aynı test kümesinde `F1 = 0,656` ve `ROC-AUC = 0,765` üretmektedir *(repoda betiği olmayan tek seferlik kontrol)*.

**Tablo B.10: Test dönemi karmaşıklık matrisi (test dönemi, 2.114 satır, `DecisionTreeClassifier (8, 20)`, `karar_esigi = 0,36`)**

| Gerçek \ Tahmin | Tahmin: 0 (Düşük risk) | Tahmin: 1 (Yüksek risk) | Toplam |
|---|---:|---:|---:|
| **Gerçek: 0 (Düşük risk)** | TN = `843` | FP = `449` | `1.292` |
| **Gerçek: 1 (Yüksek risk)** | FN = `212` | TP = `610` | `822` |
| **Toplam** | `1.055` | `1.059` | `2.114` |

*Yorum:* Testte üretilen `1.059` alarmın `610`'u doğru (`%57,6`), `449`'u yanlış alarmdır (`%42,4`). Gerçek yüksek riskli `822` gözlemin `610`'u yakalanmış (`%74,2`), `212`'si kaçırılmıştır (`%25,8`).

**Tablo B.11: Eğitim OOF (`0,36`) ve test (`0,36`) metrik karşılaştırması (`DecisionTreeClassifier (8, 20)`)**

| Metrik | Eğitim OOF (12.085 satır, `0,36`) | Test (2.114 satır, `0,36`) | Fark (Test − CV) |
|---|---:|---:|---:|
| F1 | `0,661` | `0,649` | `-0,012` |
| Recall | `0,796` | `0,742` | `-0,054` |
| Precision | `0,565` | `0,576` | `+0,011` |
| Alarm oranı | %53,8 | %50,1 | `-3,7` yüzde puan |
| ROC-AUC* | `0,777` | `0,765` | `-0,012` |

*\*`ROC-AUC` satırında CV değeri 5 kat ortalamasıdır (`model_comparison.csv`); test değeri tüm 2.114 satır üzerinden hesaplanmıştır.*

*Yorum:* Test `F1` (`-0,012`) ve `ROC-AUC` (`-0,012`) düşüşleri sınırlıdır; ancak `recall` CV'ye göre `0,054` daha düşük gerçekleşmiştir (`0,796` → `0,742`). Testte alarm oranı da daha düşüktür (`%53,8` → `%50,1`). Test sonucuna bakılarak model, eşik veya hedef üzerinde hiçbir değişiklik yapılmamıştır.

---

## B9. Hata Analizi

Modelin performansı mağaza, kategori ve hafta sonu kırılımlarında incelenmiştir. Test kırılımları Tablo B.12'de, eğitim fold dışı kategori kırılımı ise Tablo B.7'de (ağaç için `recall` ve alarm oranı sütunları) verilmiştir. *(Her iki tablo da repoda betiği bulunmayan tek seferlik kontrollerden alınmıştır.)*

**Tablo B.12: Test dönemi kırılım analizi (test dönemi, 2.114 satır, `DecisionTreeClassifier (8, 20)`, `karar_esigi = 0,36`)**

| Kırılım | Alt grup | Satır (`n`) | Pozitif oranı | Precision | Recall | F1 | Alarm oranı |
|---|---|---:|---:|---:|---:|---:|---:|
| Mağaza | ST01 | 771 | %36,6 | `0,531` | `0,748` | `0,622` | %51,5 |
| Mağaza | ST02 | 657 | %41,7 | `0,608` | `0,730` | `0,663` | %50,1 |
| Mağaza | ST03 | 686 | %38,8 | `0,598` | `0,748` | `0,664` | %48,5 |
| Kategori | Beverages | 318 | %50,3 | `0,535` | `0,906` | `0,673` | %85,2 |
| Kategori | Bread & Daily | 308 | %33,8 | `0,467` | `0,875` | `0,609` | %63,3 |
| Kategori | Cakes | 253 | %70,8 | `0,743` | `0,955` | `0,836` | %90,9 |
| Kategori | Dairy & Spreads | 412 | %49,0 | `0,593` | `0,896` | `0,714` | %74,0 |
| Kategori | Indian Bakery | 336 | %14,3 | `0,000` | `0,000` | `0,000` | %0,6 |
| Kategori | Pastry & Sweet | 403 | %31,0 | `0,415` | `0,176` | `0,247` | %13,2 |
| Kategori | Savoury Bakery | 84 | %4,8 | `0,000` | `0,000` | `0,000` | %3,6 |
| Gün tipi | Hafta içi | 1.365 | %38,4 | `0,559` | `0,737` | `0,635` | %50,6 |
| Gün tipi | Hafta sonu | 749 | %39,8 | `0,609` | `0,752` | `0,673` | %49,1 |

*Yorum:* Mağazalar arasında `recall` değerleri oldukça dengelidir (`0,730`–`0,748`); `ST01` biraz daha düşük `precision` (`0,531`) ve `F1` (`0,622`) göstermiştir. Hafta sonu `F1` (`0,673`) hafta içinden (`0,635`) yüksektir. Buna karşılık kategori kırılımında keskin bir kutuplaşma vardır: `Cakes`, `Beverages`, `Dairy & Spreads` ve `Bread & Daily` yüksek `recall` (`0,875`–`0,955`) ve yüksek alarm oranı (`%63,3`–`%90,9`) alırken; `Indian Bakery` (`n=336`) ve `Savoury Bakery` (`n=84`) hiç pozitif yakalamamış (`recall = 0,000`), `Pastry & Sweet` (`n=403`) ise `0,176` `recall` düzeyinde kalmıştır.

Kategori düzeyindeki kutuplaşma yalnızca test dönemine özgü değildir: eğitim fold dışında da `Indian Bakery` (`0,196`), `Pastry & Sweet` (`0,330`) ve `Savoury Bakery` (`0,000`) belirgin biçimde zayıftır. Olası neden ve sınırlılık değerlendirmesi için bkz. B12.

---

## B10. Özellik Önemi ve Yorumu

Final `DecisionTreeClassifier (max_depth=8, min_samples_leaf=20)` modelinin safsızlık temelli (Gini/impurity-based) özellik önemleri Tablo B.13'te özetlenmiştir. *(Kaynak: repoda betiği olmayan tek seferlik kontrol.)*

**Tablo B.13: Safsızlık temelli özellik önemi (eğitim dönemi, `DecisionTreeClassifier (8, 20)`)**

| Özellik | Önem değeri |
|---|---:|
| `gecmis_fire_ort_k5` | `0,445` |
| `kategori` | `0,204` |
| `urun_adi` | `0,155` |
| `festival_gunu_mu` | `0,069` |
| `gecmis_satis_ort_k5` | `0,060` |
| `saklama_tipi` | `0,032` |
| `sicaklik` | `0,012` |
| Diğer 7 özellik (her biri) | `≤ 0,005` |

*Yorum:* Ağaç bölünmelerinin büyük bölümü geçmiş fire ortalaması (`gecmis_fire_ort_k5`, `0,445`) ile ürün kimliği/grubu (`kategori`, `0,204`; `urun_adi`, `0,155`) üzerinden gerçekleşmektedir. Bu örüntü, yalnızca `urun_adi` risk oranına dayanan basit kuralın modelle aynı düzeyde performans vermesiyle (bkz. B12) tutarlıdır. Safsızlık temelli önem ölçütünün sürekli ve yüksek kardinaliteli özelliklere doğru yanlı olabileceği unutulmamalıdır; bu nedenle değerler nedensel etki olarak yorumlanmamalıdır.

---

## B11. İş Yorumu

- **Yanlış pozitif (`FP`) ne anlama gelir?** Model yüksek israf riski uyarısı verir ancak gerçekte `fire_orani < 50,0` kalır. Operasyon ekibi gereksiz kontrol yapar veya varsayım altındaki gibi üretimi azaltırsa satış kaybı riski doğabilir. Testte `FP = 449` (%42,4 alarm hatası).
- **Yanlış negatif (`FN`) ne anlama gelir?** Model düşük risk öngörür ancak gün sonunda `fire_orani >= 50,0` gerçekleşir; erken müdahale fırsatı kaçırılır. Testte `FN = 212` (gerçek risklerin `%25,8`'i).
- **Alarm yükü:** Test döneminde her 100 mağaza × ürün × gün gözleminin yaklaşık `50,1`'i (OOF'ta `53,8`'i) yüksek riskli olarak işaretlenmektedir. Bu yüksek uyarı hacmi, kullanıcıların alarmları göz ardı etmesine (alarm yorgunluğu) yol açabilir. Kategori bazında alarm yükü `Cakes`'te `%90,9` iken `Indian Bakery`'de `%0,6` ve `Savoury Bakery`'de `%3,6`'dır.
- **`FP` ciro toplamı ve `FN` fire toplamı karşılaştırılamaz:** `reports/metrics.json` ve `reports/varsayimlar.md` içindeki `FP ref_potansiyel_ciro_kaybi` toplamı (testte `39.413,36`; OOF'ta `240.468,15`), **gerçek FP maliyeti değildir**, eşik hesabında kullanılmamıştır ve `FN ref_fire_maliyeti` toplamıyla (testte `6.988,29`; OOF'ta `24.435,34`) **doğrudan karşılaştırılamaz**. Eşik hesabında kullanılan birim marj varsayımının (`fp_bedeli = 33,83`) OOF `c` senaryosundaki karşılığı `FP × fp_bedeli = 2.826 × 33,832698 = 95.611,20` değeridir (`reports/varsayimlar.md`).

---

## B12. Sınırlılıklar ve Riskler

Model v1'in doğrulanmış sınırlılıkları, etkileri ve önerilen önlemler Tablo B.14'te özetlenmiştir.

**Tablo B.14: Model v1 sınırlılıkları, etkileri ve önlemler**

| Sınırlılık | Etki | Önlem / Durum |
|---|---|---|
| **Zayıf kategoriler:** Testte `Indian Bakery` ve `Savoury Bakery` recall `0,000`, `Pastry & Sweet` `0,176`; eğitim fold dışında sırasıyla `0,196`, `0,000` ve `0,330`. | Bu kategorilerdeki yüksek israf riskli günlerin büyük bölümü veya tamamı kaçırılır. | Mevcut sürümde bu kategorilerde model tek başına kullanılmamalı; sonraki sürümde kategori bazlı eşik veya ayrı strateji sınanmalıdır (**Öneri**). |
| **Olası neden (sınanmadı):** Kategoriler arasında pozitif oran farkı büyük (`Cakes` `%75,1`, `Savoury Bakery` `%5,3`) ve tek bir genel eşik (`0,36`) kullanılıyor. | Düşük baz oranlı kategorilerin olasılıkları tek eşik altında kalabilir. | Kesin neden olarak kabul edilmez; kontrollü ablasyonla sınanması önerilir (**Öneri**). |
| **Basit kural eşdeğerliği:** Yalnızca `urun_adi` risk oranı kuralı (`0,36` eşiğinde) eğitim foldlarında `F1 = 0,666`, `AUC = 0,785` (model `0,661` ve `0,777`); testte `F1 = 0,656`, `AUC = 0,765` (model `0,649` ve `0,765`). *(Tek seferlik kontrol; repoda betiği yok.)* | Model bu basit kuraldan daha iyi değildir; karmaşıklık artışı ek tahmin gücü getirmemiştir. | v1 otomatik karar için kullanılmamalı; gelecek sürümlerde basit ürün kuralı zorunlu taban çizgisi olarak tutulmalıdır (**Öneri**). |
| **Soğuk başlangıç ölçülmedi:** Test dönemindeki tüm satırlarda `gecmis_gozlem_sayisi = 5` *(tek seferlik kontrol)*. | Yeni ürün veya mağaza çiftlerinde (`0–4` gözlem) test performansı bilinmemektedir. | Yeni ürün devreye alınırken çıktılar insan kontrolüyle izlenmelidir (**Öneri**). |
| **Hedef tanımı (`KARARLAR.md` Bölüm 7):** Eğitimde `fire_orani` 75. yüzdeliği `50,0` (aynı zamanda en yüksek değer); pozitif oran `%38,8`. Çoğu satırda `satilmayan_adet = 1` olduğundan `fire_orani` fiilen `100 / uretilen_adet` olup pozitif sınıf `uretilen_adet = 2` olan satırlara (tüm veride `6.428`, yalnızca eğitimde `5.606`) denk gelir. | `uretilen_adet` özellik olarak verilmese de model bunu `urun_adi` gibi özelliklerden dolaylı öğrenebilir. | v1 sözleşmesi gereği hedef değiştirilmemiştir; alternatif hedef tanımları (ör. mutlak israf adedi/tutarı) sonraki sürümde ele alınmalıdır. |
| **Maliyet varsayımları:** `FN` bedeli `[VARSAYIM]`. `FP` bedeli "bir adet az üretim = bir kayıp satış" `[VARSAYIM]`; eğitimde her satırda `satilmayan_adet` en az `1` olduğundan bu bedel gerçekte olduğundan yüksek olabilir. | `c = FN / FP` oranı ve seçilen `0,36` eşiği gerçek operasyonel maliyetten sapabilir (`c/2`–`2c` aralığında alarm oranı `32,1` yüzde puan oynuyor). | Operasyon ekibinden gerçek müdahale ve stok tükenmesi verisi toplanıp maliyet katsayıları güncellenmelidir (**Öneri**). |
| **Aynı CV ve iyimserlik riski:** Model ve eşik aynı `TimeSeriesSplit(5)` CV ile seçildi; `hedef_esigi` tüm eğitim döneminden hesaplandı. | Raporlanan CV skorları iyimser (optimistic bias) olabilir. | Sonraki sürümde iç içe (nested) doğrulama veya ayrı bir eşik/kalibrasyon penceresi kullanılmalıdır (**Öneri**). |
| **Test seti dokunulmazlığı:** Test sonucuna bakılarak model, eşik veya hedef değiştirilmedi. | Test skoru tarafsız kalmıştır; ancak testte görülen `recall` düşüşü (`-0,054`) ve zayıf kategoriler v1'de düzeltilmemiştir. | İyileştirmeler yalnızca eğitim dönemi üzerinde v2 çalışması olarak planlanmalıdır. |

*Yorum:* Özellikle basit ürün kuralının modelle aynı performansı vermesi ve zayıf kategorilerin üçünde `recall` değerlerinin çok düşük olması, v1'in bir "üretimde karar veren sistem" değil, bir "sözleşme doğrulama ve referans (baseline) sürümü" olarak görülmesi gerektiğini göstermektedir.

---

## B13. Kullanım ve İşletim

- **Girdi doğrulaması (`contracts/schema.json`):** Canlı tahminde `magaza_id`, `urun_adi`, `tarih`, `hava_durumu` ve `sicaklik` girdileri modele gönderilmeden önce **uygulama/servis katmanında** `contracts/schema.json` ile doğrulanmalıdır. Model tüm şema ihlallerini yakalamaz: bilinmeyen kategorik değerler (ör. `magaza_id`, `urun_adi`, `hava_durumu`) `OneHotEncoder(handle_unknown="ignore")` nedeniyle hata vermeden sıfır kodlanır, aralık dışı `sicaklik` de hata vermeden ölçeklenir. İkili özelliklerde boş veya geçersiz değerler ise `ValueError` üretir.
- **Kısmi pencere ve aralık dışı tarih:** `gecmis_fire_ort_k5` ve `gecmis_satis_ort_k5` hesaplamaları `contracts/KARARLAR.md` Bölüm 4 uyarınca tarihten önceki son 5 gözlemden alınır (`scripts/gecmis_pencere.py`). `2023–2024` dışındaki tarihlerde `festival_gunu_mu = 0` atanır ve uyarı üretilir. Test döneminde `festival_gunu_mu = 1` olan `11` gün (`388` satır) incelendiğinde gerçek pozitif oranı `%25,0` (`97/388`), modelin alarm oranı `%17,3` (`67/388`; `FP = 32`), aynı satırlarda `festival_gunu_mu = 0` yapıldığında alarm oranı `%54,6` (`212/388`; `FP = 131`) olarak hesaplanmıştır; bu nedenle `2023–2024` dışındaki tarihlerde `festival_gunu_mu` hep `0` atandığından gerçek festival günlerinde yanlış alarm artabilir.
- **Çıktı biçimi:** Servis `yuksek_israf_riski` (`0`/`1`), `risk_olasiligi` (`0–1`), `karar_esigi` (`0,36`) ve `model_surumu` (`v1`) alanlarını döner; `hedef_esigi` servis çıktısında yer almaz.
- **İzleme (`Öneri`):** Repoda otomatik bir izleme veya alarm altyapısı bulunmamaktadır. Canlı kullanıma geçilmesi halinde günlük alarm oranı, `gecmis_gozlem_sayisi < 5` oranı, şema dışı/sınır dışı girdi sayısı ve gecikmeli gerçek fire oranlarının (özellikle zayıf kategorilerde) haftalık/aylık izlenmesi önerilir.
- **Yeniden eğitim (`Öneri`):** Repoda otomatik yeniden eğitim planlayıcısı yoktur. Yeni veri dönemleri (ör. 2025+) biriktiğinde veya mevsimsel/operasyonel dağılım kayması gözlendiğinde `ml.degerlendirme` → `ml.egit` akışının yeniden çalıştırılması ve yeni sürümün (`v2`) aynı test/kural kıyasından geçirilmesi önerilir.

---

## B14. Yeniden Üretim

Model ve değerlendirme çıktıları temiz bir çalışma ağacı (`ml/`, `contracts/`, `data/`, `requirements.txt` altında commit edilmemiş veya izlenmeyen dosya olmamalı) ve sabit sürümlerle aşağıdaki sırayla yeniden üretilebilir:

- **Sürüm ve Git bilgisi:**
  - `git_sha`: `a92ff6eb830860f42600f518ae9ad1f61f6ad8f9`
  - Eğitim ortamı: Python `3.14.7` (model Python `3.12` ile de yüklenmektedir)
  - Temel paketler (`requirements.txt`): `scikit-learn==1.10.0`, `joblib==1.6.0`, `pandas==3.1.0`, `pyarrow==26.0.0`, `pytest==9.2.0`
- **Komutlar:**
  1. `python -m ml.degerlendirme` → `reports/cv_results.csv`, `reports/model_comparison.csv`, `reports/esik_analizi.csv`, `reports/varsayimlar.md` ve `reports/secim.json` dosyalarını üretir. *(Durdurma kuralı tetiklenirse `reports/secim.json` silinir ve çıkış kodu `2` döner.)*
  2. `python -m ml.egit` → temiz çalışma ağacı kontrolünden geçtikten sonra `models/israf_risk_v1.joblib`, `models/israf_risk_v1.meta.json` ve `reports/metrics.json` dosyalarını yeniden yazar.
     `dbt build` sonrasında `data/marts/*.parquet` dosyaları git'te değişmiş görünebileceğinden, temiz çalışma ağacı gerektiren `ml.egit` çalıştırılmadan önce bu değişikliklerin geri alınması gerekir (`git checkout -- data/marts`).
  3. `python -m pytest tests -v` → sözleşme ve model tutarlılık testlerini çalıştırır.
- **Defter (notebook):** `notebooks/01_model_karsilastirma.ipynb` dosyası `reports/` ve `models/` çıktılarını salt okunur biçimde görselleştirir. Yeniden çalıştırmak için `requirements.txt`'de bulunmayan `jupyter` ve `matplotlib` ayrıca kurulmalıdır (`python -m pip install jupyter matplotlib`).
- **Tek seferlik kontroller:** Bu bölümde *"repoda betiği olmayan tek seferlik kontrol"* olarak işaretlenen değerler (`Python 3.12` yükleme testi, `urun_adi` risk oranı kuralı, model bazlı optimum maliyet kıyası, kategori bazlı eğitim/test kırılımları safsızlık temelli özellik önemleri, testteki `gecmis_gozlem_sayisi` dağılımı ve eğitimde en küçük `satilmayan_adet` değeri) v1 tesliminde ayrıca çalıştırılmış olup yeniden üretim betikleri repoda yer almamaktadır.

---

## B15. Gelecek Çalışmalar

`contracts/KARARLAR.md` Bölüm 7 ve B12'deki sınırlılıklarla uyumlu öncelikli iyileştirme başlıkları:

1. **Hedef tanımının gözden geçirilmesi (`KARARLAR.md` §7):** `fire_orani >= 50,0` ikili hedefinin `uretilen_adet = 2` ile örtüşmesi nedeniyle mutlak israf adedi/tutarı gibi alternatif hedeflerin ve `uretilen_adet` ablasyonunun değerlendirilmesi.
2. **Basit kuralın zorunlu taban çizgisi yapılması (`Öneri`):** `urun_adi` (veya `magaza_id × urun_adi`) tarihsel risk oranı kuralının değerlendirme hattına resmî bir taban çizgisi olarak eklenmesi; yeni modellerin bu kuralı geçmesi koşuluyla seçilmesi.
3. **Model ve eşik seçiminin hizalanması (`Öneri`):** Modellerin `0,50` eşiğindeki `F1` yerine `ROC-AUC` veya iç içe doğrulamada optimize edilmiş maliyet skoruna göre seçilmesi; eşik seçiminin ayrı bir doğrulama penceresinde yapılması.
4. **Kategoriye göre eşik (`sınanacak öneri`):** Düşük pozitif oranlı kategorilerde (`Indian Bakery`, `Savoury Bakery`, `Pastry & Sweet`) görülen düşük `recall` sorununu azaltmak için kategori bazlı karar eşiği veya olasılık kalibrasyonu **sınanacak bir öneridir**; genelleme riski nedeniyle eğitim döneminde zamansal doğrulamayla test edilmeden uygulanmamalıdır.
5. **Maliyet ve operasyon verisi iyileştirmesi (`Öneri`):** Stok tükenmesi (stock-out) ve gerçek müdahale tepkisi verileri toplanarak `fn_bedeli` ve `fp_bedeli` varsayımlarının güncellenmesi.
6. **Ek doğrulama ve özellik önem analizi (`Öneri`):** Safsızlık temelli önem yerine permütasyon önemi ve daha fazla geçmiş dönemi kapsayan test pencereleriyle soğuk başlangıç (`gecmis_gozlem_sayisi < 5`) performansının ölçülmesi.

---

## B16. Sözlük

- **Alarm oranı (pozitif tahmin oranı):** Modelin `1` (yüksek risk) olarak işaretlediği gözlemlerin toplam gözlemlere oranı.
- **Basit ürün kuralı (`urun_adi` risk oranı kuralı):** Yalnızca ürünün geçmiş pozitif risk oranını `0,36` eşiğiyle karşılaştırarak karar veren tek değişkenli referans kural.
- **`DecisionTreeClassifier`:** Özellikler üzerinde dallanan karar kurallarıyla sınıflandırma yapan ağaç modeli (`v1`'de `max_depth=8`, `min_samples_leaf=20`).
- **Eşik uyuşmazlığı:** Modellerin `0,50` olasılık eşiğinde kıyaslanıp seçilmesi, karar eşiğinin ise sonradan maliyet fonksiyonuyla farklı bir değere (`0,36`) ayarlanması durumu.
- **FN (Yanlış Negatif):** Gerçekte yüksek riskli (`1`) olduğu hâlde modelin düşük risk (`0`) dediği gözlem.
- **FP (Yanlış Pozitif):** Gerçekte düşük riskli (`0`) olduğu hâlde modelin yüksek risk (`1`) uyarısı verdiği gözlem.
- **`hedef_esigi`:** Eğitim kümesi `hedef_ham_fire_orani` sütununun 75. yüzdeliği (`50,0`); ikili hedef etiketini üretir, serviste dönmez.
- **`karar_esigi`:** Model olasılığını `0`/`1` tahminine dönüştüren eşik (`0,36`); eğitim OOF maliyet optimizasyonuyla seçilir, serviste döner.
- **Maliyet oranı (`c`):** `fn_bedeli / fp_bedeli` oranı (`2,358`); `[VARSAYIM]` niteliğindedir.
- **OOF (Out-of-Fold / fold dışı):** Her doğrulama katının eğitim dışında bırakılan satırları üzerinde üretilen birleşik tahminler (`TimeSeriesSplit(5)` için `12.085` satır).
- **`Pipeline`:** Ön işleme adımları ile sınıflandırıcıyı tek bir nesnede birleştiren `scikit-learn` yapısı.
- **Precision (Kesinlik):** Yüksek riskli diye işaretlenen gözlemlerin kaçta kaçının gerçekten yüksek riskli olduğu (`TP / (TP + FP)`).
- **Recall (Duyarlılık):** Gerçek yüksek riskli gözlemlerin kaçta kaçının yakalandığı (`TP / (TP + FN)`).
- **ROC-AUC:** Farklı olasılık eşikleri boyunca pozitif ve negatif sınıfları ayırt etme gücünü ölçen sıralama metriği (`0,500` rastgele, `1,000` kusursuz ayrım).
- **Soğuk başlangıç:** `(magaza_id, urun_adi)` çiftinin geçmiş gözlem sayısının 0 (veya kısmi pencerede 1–4) olması durumu.
- **`[VARSAYIM]`:** Mevcut veriyle doğrudan doğrulanamayan, modelleme veya maliyet hesabında açıkça kabul edilen ön koşul.
