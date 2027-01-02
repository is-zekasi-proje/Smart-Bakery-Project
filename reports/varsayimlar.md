# Varsayımlar, Maliyet Duyarlılığı ve Sınırlılıklar (PR 2)

## 1. Kapsam
- Bu rapor yalnızca `donem='egitim'` verisi ve `TimeSeriesSplit(5)` (sıralı benzersiz tarihler üzerinde) ile üretilmiştir.
- `donem='test'` satırları eğitime, CV'ye, hedef eşiğine ve karar eşiğine girmez ve bu aşamada skorlanmamıştır; veri dosyası yüklendikten sonra dönem ayrımıyla dışarıda bırakılır.
- Eğitim dönemi toplam satır sayısı: `14449`
- `TimeSeriesSplit` fold dışı (OOF) değerlendirilen satır sayısı: `12085`
- Eğitim döneminden hesaplanan `hedef_esigi`: `50.0`

## 2. Seçilen Model ve Taban Çizgisi (`TimeSeriesSplit`)
- Seçilen model: `DecisionTreeClassifier` (`{"max_depth": 8, "min_samples_leaf": 20, "random_state": 42}`)
- Seçim kuralı: En yüksek `TimeSeriesSplit` `f1_mean` değeri `DecisionTreeClassifier` (`{"max_depth": 8, "min_samples_leaf": 5, "random_state": 42}`) modeline aittir (`f1_mean = 0.637306`); en iyiye farkı `0.005` değerinden küçük adaylar arasından en sade model seçilmiştir (seçilen modelin en iyiden `f1_mean` farkı: `-0.001963`).
- Seçilen model `f1_mean` (varsayılan `0.50` eşiğinde): `0.635343` (`std`: `0.023183`)
- Seçilen model `roc_auc_mean`: `0.776720` (`std`: `0.009252`)
- `DummyClassifier` (`most_frequent`, hep 0) `f1_mean`: `0.000000` (`std`: `0.000000`)
- `DummyClassifier` (`most_frequent`, hep 0) `roc_auc_mean`: `0.500000` (`std`: `0.000000`)
- Aynı OOF satırlarında **hep 1** tahmini: `f1 = 0.553128`, `maliyet (c*FN + FP) = 7465.00` (`FP = 7465`, `FN = 0`).
- Seçilen eşikte (`0.36`) modelin OOF `f1` değeri `0.661032` (hep 1'e fark: `+0.107904`); OOF maliyeti `5052.01` (hep 1'e fark: `-2412.99`).
- Varsayılan `0.50` eşiğinde fold ortalama **hep 1** `f1 = 0.553179` (modelin `f1_mean` farkı: `+0.082164`).
- `StratifiedKFold(5, shuffle=True, random_state=42)` sonuçları yalnızca karşılaştırma amaçlıdır; model seçiminde ve eşik hesabında kullanılmamıştır.

## 3. Maliyet Tahmini ve `[VARSAYIM]`
- **FN bedeli (`fn_bedeli`):** Eğitim döneminde `y == 1` satırlarının ortalama `ref_fire_maliyeti` değeri: `79.779686`
- **`[VARSAYIM]` FN bedeli:** Kaçırılan yüksek riskli satırın (`FN`) ortalama `ref_fire_maliyeti` kadar maliyet doğurduğu varsayılmaktadır; gerçek operasyonel müdahalenin fireyi hangi oranda önlediği veriyle doğrulanmamıştır.
- **FP bedeli (`fp_bedeli`):** `data/marts/fct_satislar.parquet` içinde `siparis_tarihi <= 2024-09-30` (dahil) satırlarında ortalama `satis_fiyati - birim_maliyet`: `33.832698`
- **Maliyet oranı (`c = FN / FP`):** `2.358065`
- **`[VARSAYIM]` Bir adet az üretim:** Yanlış alarm (`FP`) durumunda üretimin 1 adet azaltıldığı ve 1 adet satış marjının (`satis_fiyati - birim_maliyet`) kaybedildiği varsayılmaktadır. Gerçek operasyonel tepki (üretim kesintisi miktarı, stok devri, müşteri kaybı) veriyle doğrudan sınanamamaktadır.
- **`ref_*` sütunları:** `ref_fire_maliyeti` ve `ref_potansiyel_ciro_kaybi` modele hiçbir aşamada özellik olarak verilmemiştir.
- **Önemli ayrım (`FP_ciro`):** `FP_ciro` (`ref_potansiyel_ciro_kaybi` toplamı) gerçek FP maliyeti değildir, eşik hesabında kullanılmaz ve `FN_fire` (`ref_fire_maliyeti` toplamı) ile doğrudan karşılaştırılamaz. Eşik hesabında kullanılan birim FP bedeli varsayımının (`fp_bedeli`) `c` senaryosundaki karşılığı `FP * fp_bedeli = 2826 * 33.832698 = 95611.20` değeridir.

## 4. `c/2`, `c`, `2c` Duyarlılık Tablosu (Yalnızca OOF Satırları)
- Tahmin kuralı: `olasilik >= karar_esigi`.
- Aşağıdaki `FN` ve `FP` referans tutar toplamları **yalnızca `TimeSeriesSplit` fold dışı (OOF) satırlarını** (`12085` satır) kapsar; tüm eğitim dönemini kapsamaz.

| Senaryo | Maliyet Oranı | En İyi Eşik | TP | FP | TN | FN | Pozitif Tahmin Oranı | Toplam Maliyet (`c*FN + FP`) | FN `ref_fire_maliyeti` Toplamı (OOF) | FP `ref_potansiyel_ciro_kaybi` Toplamı (OOF) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `c/2` | 1.179032 | 0.44 | 3343 | 2323 | 5142 | 1277 | 0.4688 | 3828.62 | 40053.18 | 209546.17 |
| `c` | 2.358065 | 0.36 | 3676 | 2826 | 4639 | 944 | 0.5380 | 5052.01 | 24435.34 | 240468.15 |
| `2c` | 4.716129 | 0.14 | 4431 | 5113 | 2352 | 189 | 0.7897 | 6004.35 | 5541.27 | 356864.20 |

- Seçilen `karar_esigi` (`c` senaryosu): `0.36`
- Seçilen eşikte (`c`) performans ve alarm yükü: riskli işaretlenen satır oranı **`0.5380` (`%53.80`)**, `precision = 0.5654`, `recall = 0.7957` (`TP = 3676`, `FP = 2826`, `FN = 944`).
- **İş açısından anlamı (alarm yükü):** Her 100 mağaza × ürün × gün gözleminin yaklaşık `53.8` tanesi yüksek israf riskli olarak işaretlenir; bu alarmların yaklaşık `%56.5`'i gerçek pozitif, yaklaşık `%43.5`'i yanlış alarmdır (gerçek risklerin yaklaşık `%79.6`'i yakalanır).
- **Maliyet duyarlılığı oynaklığı (`c/2`, `c`, `2c`):** En iyi eşik `0.14` ile `0.44` arasında `0.30` birim oynamaktadır; buna karşılık riskli işaretlenen satır oranı `%46.88` ile `%78.97` arasında `32.09` yüzde puan değişmektedir.
- `c` senaryosu OOF kaçırılan israf (`FN`) toplam `ref_fire_maliyeti`: `24435.34`
- `c` senaryosu OOF yanlış alarm (`FP`) toplam `ref_potansiyel_ciro_kaybi` (yorum amaçlı, eşik hesabında kullanılmaz): `240468.15`

## 5. `ROC-AUC` Karşılaştırması ve Sınırlılıklar
- `TimeSeriesSplit` ortalama `roc_auc` değeri seçilen modelden (`0.776720`) daha yüksek **`9` aday model** vardır; seçim ölçütü `f1_mean` olduğu için bu modeller seçilmemiştir:
  - `LogisticRegression` (`{"C": 1.0, "max_iter": 1000, "random_state": 42}`): `roc_auc_mean = 0.793516` (fark `+0.016796`), `f1_mean = 0.629109` (fark `-0.006235`).
  - `LogisticRegression` (`{"C": 10.0, "max_iter": 1000, "random_state": 42}`): `roc_auc_mean = 0.793249` (fark `+0.016529`), `f1_mean = 0.629791` (fark `-0.005553`).
  - `LogisticRegression` (`{"C": 0.1, "max_iter": 1000, "random_state": 42}`): `roc_auc_mean = 0.792081` (fark `+0.015361`), `f1_mean = 0.616925` (fark `-0.018418`).
  - `RandomForestClassifier` (`{"max_depth": 12, "min_samples_leaf": 5, "n_estimators": 200, "n_jobs": 1, "random_state": 42}`): `roc_auc_mean = 0.790626` (fark `+0.013906`), `f1_mean = 0.586463` (fark `-0.048880`).
  - `RandomForestClassifier` (`{"max_depth": 12, "min_samples_leaf": 20, "n_estimators": 200, "n_jobs": 1, "random_state": 42}`): `roc_auc_mean = 0.790485` (fark `+0.013765`), `f1_mean = 0.586873` (fark `-0.048471`).
  - `RandomForestClassifier` (`{"max_depth": 8, "min_samples_leaf": 5, "n_estimators": 200, "n_jobs": 1, "random_state": 42}`): `roc_auc_mean = 0.788967` (fark `+0.012246`), `f1_mean = 0.553807` (fark `-0.081536`).
  - `RandomForestClassifier` (`{"max_depth": 8, "min_samples_leaf": 20, "n_estimators": 200, "n_jobs": 1, "random_state": 42}`): `roc_auc_mean = 0.788411` (fark `+0.011691`), `f1_mean = 0.558424` (fark `-0.076919`).
  - `RandomForestClassifier` (`{"max_depth": 5, "min_samples_leaf": 5, "n_estimators": 200, "n_jobs": 1, "random_state": 42}`): `roc_auc_mean = 0.782491` (fark `+0.005771`), `f1_mean = 0.527776` (fark `-0.107567`).
  - `RandomForestClassifier` (`{"max_depth": 5, "min_samples_leaf": 20, "n_estimators": 200, "n_jobs": 1, "random_state": 42}`): `roc_auc_mean = 0.781945` (fark `+0.005225`), `f1_mean = 0.529790` (fark `-0.105553`).
- **Eşik uyuşmazlığı sınırlılığı:** Aday modeller varsayılan `0.50` olasılık eşiğindeki `f1_mean` skoruna göre seçilmekte, `karar_esigi` ise sonrasında maliyet fonksiyonuyla belirlenmektedir. Bu nedenle sıralama gücü (`roc_auc`) daha yüksek olan bir model, `0.50`'deki `f1_mean` farkı nedeniyle elenmiş olabilir.
- Hiperparametre seçimi, model seçimi ve `karar_esigi` seçimi aynı `TimeSeriesSplit(5)` CV çıktıları üzerinde yapıldığı için raporlanan skorlar iyimser (optimistic bias) olabilir.
- `hedef_esigi` doğrulama katları dahil tüm eğitim döneminden (`donem='egitim'`) hesaplanmaktadır.
- `TimeSeriesSplit` yapısında ilk eğitim bloğundaki satırlar hiçbir doğrulama katında yer almaz; OOF metrikleri ve `ref_*` tutar toplamları yalnızca doğrulama katlarına giren satırları kapsar.
- Pozitif sınıf ve `uretilen_adet` ilişkisi (`contracts/KARARLAR.md` §7) nedeniyle model dolaylı sinyaller öğrenebilir; hedef ve özellikler v1 sözleşmesi gereği değiştirilmemiştir.
