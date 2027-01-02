# Smart Bakery

Üç mağazalı bir fırının 2023-2024 satış verisi üzerinde kurulan uçtan uca veri projesi. Veri DuckDB'ye
yüklenir, dbt ile temizlenip analize hazır tablolara dönüştürülür; bu tablolar PostgreSQL'e aktarılarak
Apache Superset dashboard'ları ve tahmin modelleri için kullanılır.

## Veri

Eğitmen onaylı fırın satış veri seti: `data/raw/bakery_sales_dataset.csv`

Doğrulanan satış özeti: 19.321 sipariş kalemi, 6.576 sipariş, 500 müşteri, 35 ürün ve 3 mağaza;
2023-01-01 ile 2024-12-31 arasını kapsar. Sütun açıklamaları `docs/DATA_DICTIONARY.md` dosyasındadır.

## Veri akışı ve dbt Veri Ambarı Mimarisi

Proje, dbt ile modellenen **toplam 9 modelden** (1 staging, 8 mart) oluşur:

1. `scripts/load_raw_data.py`, CSV dosyasını DuckDB'deki `raw.bakery_sales` tablosuna yükler.
2. **dbt Staging Katmanı (`staging`)**:
   - `stg_firin_satislari`: Ham fırın satış verilerini temizler, sütun adlarını standartlaştırır, tipleri dönüştürür ve boş değerleri doldurur.
3. **dbt Mart Katmanı (`marts`) — 8 analitik model.** PostgreSQL'deki mevcut satır sayıları ve kolonlar dbt SQL'iyle kontrol edildi:
   - `fct_satislar`: Sipariş kalemi düzeyi satış olgusu (19.321 satır). Ciro, maliyet, kâr ve indirim analizlerinde kullanılır.
     - **dbt SQL çıktı kolonları:** `siparis_kalem_id`, `siparis_id`, `musteri_id`, `urun_adi`, `siparis_tarihi`, `magaza_id`, `siparis_saati`, `siparis_zamani`, `saat`, `odeme_yontemi`, `promosyon_uygulandi_mi`, `promosyon_tipi`, `musteri_puani`, `birim_fiyat`, `birim_maliyet`, `indirim_orani`, `satis_fiyati`, `adet`, `brut_tutar`, `indirim_tutari`, `toplam_tutar`, `toplam_maliyet`, `kar`, `raf_omru_gun`, `uretilen_adet`, `satilan_adet`, `satilmayan_adet`, `mevcut_stok`, `fire_orani`.
     - `satilmayan_adet`, `mevcut_stok` ve `fire_orani` sipariş satırındaki stok bilgisidir; satırlar arasında toplanmamalıdır.
     - **Beslediği Superset grafikleri (`viz_type`):** `Gerçekleşen Toplam Ciro` (`big_number_total`), `Ortalama Sepet Tutarı` (`big_number_total`), `Toplam Kâr` (`big_number_total`), `Mağaza Bazlı Ciro` (`echarts_timeseries_bar`), `Promosyon Tipine Göre Performans` (`echarts_timeseries_bar`).
   - `fct_israf_ve_fire_analizi`: Mağaza × ürün × gün düzeyinde israf/fire olgusu (16.563 satır).
     - **dbt SQL çıktı kolonları:** `israf_kayit_id`, `magaza_id`, `urun_adi`, `siparis_tarihi`, `kategori`, `saklama_tipi`, `bozulabilirlik`, `raf_omru_gun`, `mevsim`, `hava_durumu`, `uretilen_adet`, `satilan_adet`, `mevcut_stok`, `satilmayan_adet`, `fire_orani`, `birim_maliyet`, `birim_fiyat`, `fire_maliyeti`, `potansiyel_ciro_kaybi`.
     - `fire_maliyeti`, satılmayan adet ile ortalama birim maliyetin; `potansiyel_ciro_kaybi`, satılmayan adet ile ortalama birim fiyatın çarpımıdır (gruplama düzeyinde).
     - **Beslediği Superset grafikleri (`viz_type`):** `Ortalama İsraf Oranı` (`big_number_total`), `Toplam Fire Maliyeti` (`big_number_total`), `Satılamayan Ürün Adedi` (`big_number_total`), `En Çok İsraf Edilen Top 10 Ürün` (`echarts_timeseries_bar`), `Kategori Bazlı İsraf Maliyeti Dağılımı` (`pie`), `Haftanın Günlerine Göre İsraf Risk Haritası (%)` (`heatmap_v2`), `Günlük Fire Maliyeti ve İsraf Trendi` (`echarts_area`).
   - `fct_ideal_uretim_tavsiyesi`: Mağaza × ürün × haftanın günü düzeyinde üretim tavsiyesi (735 satır).
     - **dbt SQL çıktı kolonları:** `tavsiye_id`, `magaza_id`, `urun_adi`, `kategori`, `bozulabilirlik`, `raf_omru_gun`, `saklama_tipi`, `haftanin_gunu`, `haftanin_gunu_no`, `hafta_sonu_mu`, `gozlem_sayisi`, `ortalama_gunluk_satis`, `min_gunluk_satis`, `max_gunluk_satis`, `ortalama_gecmis_fire_orani`, `guvenlik_stogu_orani`, `tavsiye_edilen_uretim_adedi`, `ortalama_birim_maliyet`, `ortalama_birim_fiyat`, `tahmini_uretim_maliyeti`, `tahmini_potansiyel_ciro`.
     - `guvenlik_stogu_orani` başlangıç politikasıdır: Very High %5, High %7, Medium %10, Low %12. `tavsiye_edilen_uretim_adedi`, geçmiş günlük satış ortalamasına bu oran uygulanıp yukarı yuvarlanarak hesaplanır.
     - **Oran gerekçesi:** `fct_israf_ve_fire_analizi` günlük mağaza × ürün gözlemlerindeki ortalama raf ömrü ve üretim ağırlıklı fire oranı (`100 * SUM(satilmayan_adet) / SUM(uretilen_adet)`) Very High için 2,1 gün / %27,68; High için 4,2 gün / %32,98; Medium için 46,9 gün / %35,27; Low için 179,6 gün / %30,54'tür. Veride stock-out ölçümü bulunmadığından tampon oranları başlangıç politikasıdır; saha verisiyle izlenmelidir.
     - **Beslediği Superset grafikleri (`viz_type`):** `Tavsiye Edilen Günlük Üretim Adedi` (`big_number_total`), `Haftanın Günlerine Göre Akıllı Üretim Tavsiyesi` (`echarts_timeseries_bar`).
   - `fct_israf_risk_egitim`: İsraf riski tahmin modelinin eğitim tablosu (mağaza × ürün × gün, 16.563 satır). Veri sözleşmesi: `contracts/KARARLAR.md`.
     - **dbt SQL çıktı kolonları (22):** `israf_kayit_id`, `siparis_tarihi`, `donem`, `hedef_ham_fire_orani`, `ref_fire_maliyeti`, `ref_potansiyel_ciro_kaybi`, `ref_satilan_adet`, `magaza_id`, `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`, `raf_omru_gun`, `haftanin_gunu`, `hafta_sonu_mu`, `mevsim`, `hava_durumu`, `sicaklik`, `festival_gunu_mu`, `gecmis_fire_ort_k5`, `gecmis_satis_ort_k5`, `gecmis_gozlem_sayisi`.
     - `hedef_ham_fire_orani` hedefin ham değeridir, model özelliği değildir. `ref_*` sütunları yalnızca değerlendirme ve servis hesabı içindir, özellik olarak kullanılmaz. `donem` sütunu (`egitim`/`test`) zaman ayrımını taşır.
     - `gecmis_*` sütunları aynı mağaza × ürünün **bugünden önceki** son 5 gözleminden hesaplanır (bugün dahil değildir); 1–4 gözlemde eldeki gözlemlerle ortalama alınır, 0 gözlemde `NULL` kalır.
     - Hedef eşiği (`hedef_esigi`) tabloda yoktur; B tarafından yalnızca eğitim kümesinden hesaplanır. `karar_esigi`, CV'de seçilen olasılık eşiğidir. Tanımlar `contracts/KARARLAR.md` Bölüm 1'dedir.
     - Parquet çıktısı: `data/marts/fct_israf_risk_egitim.parquet`. Bu tablo PostgreSQL aktarım listesinde değildir (bkz. Kurulum, Adım 3).
   - `dim_musteriler`: Müşteri boyutu ve sipariş düzeyinde davranış özeti (500 satır).
     - **dbt SQL çıktı kolonları:** `musteri_id`, `musteri_yasi`, `yas_grubu`, `musteri_cinsiyeti`, `musteri_segmenti`, `sadakat_uyesi_mi`, `ilk_siparis_tarihi`, `son_siparis_tarihi`, `son_siparisten_gecen_gun`, `siparis_sayisi`, `toplam_urun_adedi`, `toplam_harcama`, `toplam_kar`, `ortalama_sepet_tutari`, `ortalama_puan`.
   - `dim_musteri_rfm`: RFM müşteri segmentasyonu (500 satır; verideki 500 müşterinin tamamı).
     - **dbt SQL çıktı kolonları:** `musteri_id`, `musteri_yasi`, `yas_grubu`, `musteri_cinsiyeti`, `musteri_segmenti`, `sadakat_uyesi_mi`, `ilk_siparis_tarihi`, `son_siparis_tarihi`, `son_siparisten_gecen_gun`, `siparis_sayisi`, `toplam_harcama`, `toplam_kar`, `toplam_urun_adedi`, `ortalama_sepet_tutari`, `ortalama_puan`, `favori_odeme_yontemi`, `en_sik_gidilen_magaza`, `r_skoru`, `f_skoru`, `m_skoru`, `rfm_skoru`, `rfm_ortalama_skor`, `rfm_segmenti`.
     - `r_skoru`, `f_skoru` ve `m_skoru` 1–5 arası `ntile` puanlarıdır; eşit metriklerde `musteri_id` artan sırası kullanılır. En sık mağaza ve favori ödeme yöntemi eşitliğinde alfabetik ilk değer seçilir.
     - Veride dokuz segmentin tamamı bulunur: Şampiyonlar, Sadık Müşteriler, Potansiyel Sadıklar, Yeni Müşteriler, Gelişime Açık, Kaybedilme Riski Yüksek, Dikkat Gerektirenler, Uykudaki Değerliler, Kayıp Müşteriler.
     - **Beslediği Superset grafikleri (`viz_type`):** `Yaş Grubu ve Sadakat Üyeliği Kârlılığı` (`echarts_timeseries_bar`), `Müşteri RFM Segment Dağılımı` (`mixed_timeseries`).
   - `dim_urunler`: Ürün boyutu (35 satır/ürün).
     - **dbt SQL çıktı kolonları:** `urun_adi`, `kategori`, `saklama_tipi`, `bozulabilirlik`, `ortalama_birim_fiyat`, `ortalama_birim_maliyet`, `ortalama_raf_omru_gun`, `toplam_satis_adedi`, `toplam_ciro`, `toplam_kar`, `kar_marji`, `ortalama_fire_orani`.
     - **Beslediği Superset grafiği (`viz_type`):** `Ürün Kategorisi ve Kâr Marjı Analizi` (`echarts_timeseries_bar`).
   - `dim_tarih`: Takvim boyutu (731 gün; 2023-01-01–2024-12-31).
     - **dbt SQL çıktı kolonları:** `tarih`, `yil`, `ceyrek`, `ay`, `ay_adi`, `gun`, `haftanin_gunu`, `haftanin_gunu_no`, `hafta_sonu_mu`, `mevsim`, `festival`, `festival_gunu_mu`, `hava_durumu`, `sicaklik`.
   - **Dashboard filtre eşlemesi:** Ürün kategorisi filtresi `dim_urunler`, mağaza filtresi `fct_israf_ve_fire_analizi`, müşteri segmenti filtresi `dim_musteri_rfm` dataset'ine bağlıdır. Tarih aralığı filtresinin dashboard API metadata'sında belirli bir dataset hedefi yoktur.
4. Mart tabloları `data/marts/` klasörüne Parquet dosyası olarak yazılır: `dim_musteriler.parquet`, `dim_musteri_rfm.parquet`, `dim_urunler.parquet`, `dim_tarih.parquet`, `fct_satislar.parquet`, `fct_israf_ve_fire_analizi.parquet`, `fct_ideal_uretim_tavsiyesi.parquet` ve `fct_israf_risk_egitim.parquet`.
5. `import_data.py` (veya `scripts/import_data.py`) betiği ile Parquet mart verileri Docker üzerinde koşan PostgreSQL (`smartbakery_db`) veritabanına aktarılır. `fct_israf_risk_egitim` bu aktarımın tablo listesinde yoktur; yalnızca Parquet olarak üretilir.
6. DBeaver ile SQL analizleri yapılır ve Apache Superset üzerinde interaktif iş zekası dashboard'ları oluşturulur.

## Kullanılan araçlar

- **DuckDB**: kurulum gerektirmeyen, tek dosyalık hızlı analitik veritabanı.
- **dbt Core 1.12 ve dbt-duckdb**: katmanlı, test edilen ve dokümante edilen dönüşümler için. dbt-duckdb adaptörü
  dbt v1 için geliştirildiğinden v1 kullanılıyor.
- **Parquet**: sütun tiplerini koruyan, yüksek performanslı ve taşınabilir dosya formatı.
- **PostgreSQL 15 (Docker)**: analitik veri ambarı ve Superset metadata depolama katmanı.
- **Apache Superset (Docker)**: modern, kurumsal seviyede veri görselleştirme ve BI platformu.
- **Redis (Docker)**: Superset sorgu sonuçları ve oturum yönetimi için önbellekleme katmanı.
- **Python 3.12** veya üstü / SQLAlchemy & Pandas

## Klasörler

- `data/raw/`: ham veri (CSV)
- `data/marts/`: dbt çıktısı olan Parquet dosyaları
- `scripts/`: veri yükleme, PostgreSQL aktarımı, dokümantasyon ve katkı özeti scriptleri
- `docker/`: PostgreSQL ve Superset yapılandırma dosyaları (`init.sql`, `superset_config.py`)
- `firin_dbt/`: dbt projesi (modeller, testler, makrolar)
- `contracts/`: eğitim tablosu veri sözleşmesi, özellik beyaz listesi, girdi şeması ve proje kararları
- `ml/`: modelleme, ön işleme hattı, çapraz doğrulama, eşik seçimi ve final eğitim modülleri
- `models/`: eğitilmiş model artefaktı (`israf_risk_v1.joblib`) ve sürüm metadata dosyası (`israf_risk_v1.meta.json`)
- `reports/`: CV sonuçları, model kıyası, eşik analizi, seçim ve test metrik raporları
- `notebooks/`: raporları ve modeli salt okunur görselleştiren karşılaştırma defteri
- `tests/`: Python sözleşme ve model testleri (`test_data_contract.py`, `test_ml_veri.py`, `test_ml_degerlendirme.py`, `test_ml_model.py`)
- `docs/`: dbt docs sayfası, veri sözlüğü, model kartı ve katkı özeti
- `docker-compose.yml`: PostgreSQL, Redis ve Superset konteyner yapılandırması
- `import_data.py`: Parquet/DuckDB verilerini PostgreSQL'e aktaran ana betik

## Kurulum ve çalıştırma

Python 3.12 veya üstü gerekir (`python3 --version` ile kontrol edilebilir).

### 1. Python Ortamı ve dbt Modellemesi

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python scripts/load_raw_data.py    # data/bakery.duckdb oluşturulur

cd firin_dbt
dbt build                          # modeller, testler ve Parquet çıktıları üretilir
dbt docs generate --static
cd ..
python scripts/generate_docs.py    # docs/ klasörünü günceller
```

### 2. Docker Servislerini Başlatma (PostgreSQL & Superset)

Önce `.env.example` dosyasını `.env` olarak kopyalayın ve yerel ortamınızda gerekli değişkenleri doldurun. `.env` Git tarafından yok sayılır; değerleri repoya eklemeyin veya paylaşmayın. Gerekli değişken adları [Dashboard Gömme ve Güvenlik](#dashboard-gömme-ve-güvenlik) bölümündedir.

Docker Desktop veya Docker Engine'in çalışır durumda olduğundan emin olun:

```bash
# PostgreSQL, Redis, Superset-Init ve Superset web servislerini başlatır:
docker compose up -d
```

> **Not:** `superset-init` servisi ilk çalıştırmada veritabanı migrasyonlarını (`db upgrade`), admin kullanıcısını ve yetkileri (`superset init`) otomatik olarak tamamlar. Admin parolası `.env` içindeki `SUPERSET_ADMIN_PASSWORD` değişkeninden alınır. `docker compose logs -f superset-init` komutu ile süreci takip edebilirsiniz.

### 3. Verileri PostgreSQL'e Aktarma

dbt mart Parquet verilerini Docker üzerinde koşan PostgreSQL `smartbakery_db` veritabanına aktarmak için (yerel makineden `localhost:5433` portu kullanılır):

```bash
python import_data.py
# veya
python scripts/import_data.py
```

Aktarım tamamlandığında şu mart tabloları birincil anahtarları ve performans indeksleriyle birlikte `smartbakery_db` içinde hazır hale gelir: `dim_musteriler`, `dim_musteri_rfm`, `dim_urunler`, `dim_tarih`, `fct_satislar`, `fct_israf_ve_fire_analizi`, `fct_ideal_uretim_tavsiyesi`.

> **Not:** `fct_israf_risk_egitim` bu aktarım listesinde yoktur. Model eğitimi ve canlı servis bu tabloyu doğrudan `data/marts/fct_israf_risk_egitim.parquet` dosyasından okur.

### 4. Streamlit Dashboard'unu Çalıştırma

Önce 2. adımdaki Docker servislerinin çalıştığını ve 3. adımdaki veritabanı aktarımının tamamlandığını doğrulayın. Proje kökündeki `.env` dosyasında `SUPERSET_SERVICE_USER`, `SUPERSET_SERVICE_PASSWORD` ve `SUPERSET_EMBEDDED_ID` değişkenleri tanımlı olmalıdır.

Proje kökünde çalıştırın:

```bash
streamlit run app.py --server.port 8501
```

İlk çalıştırmada Streamlit e-posta sorarsa alanı boş bırakıp Enter'a basın. Uygulamayı [http://localhost:8501](http://localhost:8501) adresinde açın. Port 8501 doluysa Streamlit hata verir; başka port kullanılırsa CSP, CORS ve Superset embed izinleri yalnızca 8501'e açık olduğundan dashboard gömülemez.

Yeni bir bilgisayarda kurulum için [KURULUM.md](KURULUM.md) dosyasına bakın.

Günlük kullanım için `calistir.bat` ile başlatın.

---

## Veritabanı ve Görselleştirme Bağlantıları

> 📌 **Önemli Port Ayrımı:**
> - **Yerel Makine (Localhost / DBeaver / import_data.py):** Yerel makinenizdeki mevcut PostgreSQL servisleriyle port çakışmasını önlemek amacıyla Docker dış portu **`5433`** (`localhost:5433`) olarak ayarlanmıştır.
> - **Docker Konteyner İçi Ağı (Apache Superset):** Apache Superset, PostgreSQL ile aynı izole Docker ağı (`smartbakery_network`) içerisinde haberleştiği için iç port olan **`5432`** (`postgres:5432`) üzerinden bağlanır.

### 🐘 DBeaver Bağlantı Adresi

PostgreSQL veritabanındaki tabloları sorgulamak için DBeaver üzerinden aşağıdaki bağlantıyı oluşturabilirsiniz:

| Parametre | Değer |
| :--- | :--- |
| **Veritabanı Türü (Driver)** | PostgreSQL |
| **Host (Sunucu)** | `localhost` |
| **Port** | `5433` |
| **Database (Veritabanı)** | `smartbakery_db` |
| **Username (Kullanıcı Adı)** | `postgres` |
| **Password (Şifre)** | Yerel `.env` içindeki `POSTGRES_PASSWORD` |
| **Şema (Schema)** | `public` |
| **JDBC Bağlantı URL** | `jdbc:postgresql://localhost:5433/smartbakery_db` |

---

### 📊 Apache Superset Bağlantı Adresi

Apache Superset web arayüzüne tarayıcınızdan erişebilirsiniz:

- **Web Arayüzü**: [http://localhost:8088](http://localhost:8088)
- **Kullanıcı Adı**: `admin`
- **Şifre**: Yerel `.env` içindeki `SUPERSET_ADMIN_PASSWORD`

#### Superset İçinden Smart Bakery Veritabanını Ekleme:

1. [http://localhost:8088](http://localhost:8088) adresine gidin ve admin bilgileriyle giriş yapın.
2. Sağ üstteki **Settings (Ayarlar)** menüsünden **Database Connections** seçeneğine tıklayın.
3. Sağ üstteki **+ DATABASE** butonuna basın.
4. Veritabanı tipi olarak **PostgreSQL** seçin.
5. Docker ağı içerisinden bağlanmak için aşağıdaki bilgileri girin:
   - **HOST**: `postgres` *(Docker ağı içerisindeki PostgreSQL konteyner adı)*
   - **PORT**: `5432` *(Konteyner içi ağ bağlantı portu)*
   - **DATABASE NAME**: `smartbakery_db`
   - **USERNAME**: `postgres`
   - **PASSWORD**: Yerel `.env` içindeki `POSTGRES_PASSWORD`
   - **DISPLAY NAME**: `Smart Bakery DB`
6. **Test Connection** butonuna basarak bağlantının başarılı olduğunu doğrulayın, ardından **Connect** butonuna tıklayın.
7. **Datasets** menüsünden `+ DATASET` diyerek `fct_satislar`, `fct_israf_ve_fire_analizi`, `fct_ideal_uretim_tavsiyesi`, `dim_musteriler`, `dim_musteri_rfm`, `dim_urunler` veya `dim_tarih` tablolarını ekleyip dashboard ve grafiklerinizi oluşturmaya başlayabilirsiniz.

#### Superset Başlatma Adımları (Manuel İhtiyaç Halinde):

Konteyner otomatik olarak başlatma adımlarını çalıştırsa da, manuel olarak yeniden başlatmak veya çalıştırmak isterseniz:

- **Linux / macOS / Git Bash:**
  ```bash
  bash scripts/init_superset.sh
  ```
- **Windows PowerShell:**
  ```powershell
  powershell -ExecutionPolicy Bypass -File scripts/init_superset.ps1
  ```
- **Veya doğrudan Docker komutlarıyla:**
  ```bash
  docker compose exec superset superset db upgrade
  docker compose exec superset superset init
  # Admin kullanıcısını yeniden oluşturmak için (parola .env'deki SUPERSET_ADMIN_PASSWORD'den alınır):
  docker compose run --rm superset-init
  ```

---

## Dashboard Gömme ve Güvenlik

- Streamlit, `app.py` içinde `components.html` ve `@superset-ui/embedded-sdk` kullanarak dashboard 6'yı gömer. Tarayıcıda servis parolası veya Superset erişim token'ı tutulmaz; Streamlit sunucusu kısa ömürlü guest token alıp SDK'ya verir.
- `Public` rolüne izin verilmez ve dashboard'a `Public` erişimi tanımlı değildir. Gömülü oturum `GuestViewer` rolünü kullanır; rol yalnızca dashboard'un kullandığı datasetleri okuyabilir, yazma, dışa aktarma/CSV indirme ve SQL Lab yetkisi yoktur.
- `token_service` hesabı Admin değildir; `TokenService` rolündeki izinler guest token verme ve bu akış için gereken `SecurityRestApi` okumasıyla sınırlıdır.
- Guest token HS256 ile imzalanır ve 300 saniyede sona erer. Uygulama guest token'ı 180 saniye, servis erişim token'ını 240 saniye önbellekler; Streamlit fragmanı 240 saniyede yenilenir.
- CSP `frame-ancestors`, CORS ve dashboard'un embed `allowed_domains` listesi geliştirme ortamında yalnızca `http://localhost:8501` origin'ine açıktır. Yerel HTTP geliştirme yapılandırmasında güvenli çerez zorlaması kapalıdır.
- `.env` Git tarafından yok sayılır; repodaki `.env.example` boş değerli şablondur. Gerekli yerel değişken adları: `POSTGRES_PASSWORD`, `SUPERSET_ADMIN_PASSWORD`, `SUPERSET_SECRET_KEY`, `GUEST_TOKEN_JWT_SECRET`, `SUPERSET_SERVICE_USER`, `SUPERSET_SERVICE_PASSWORD`, `SUPERSET_EMBEDDED_ID`.
- Compose, Superset'e `SQLALCHEMY_DATABASE_URI` değerini `POSTGRES_PASSWORD` üzerinden üretip aktarır. Yapılandırmada varsayılanı bulunan isteğe bağlı değişkenler `APP_ICON`, `FAVICON_PATH`, `REDIS_HOST` ve `REDIS_PORT`'tur.
- Canlıya geçmeden önce HTTPS kullanın, `SESSION_COOKIE_SECURE=True` ayarlayın, CSP/CORS/embed origin'lerini HTTPS adresine güncelleyin ve yerel admin ile PostgreSQL parolalarını döndürün. Gizli değerleri README'ye veya Git'e yazmayın.

---

## Testler

dbt doğrulamaları, model YAML dosyalarındaki test tanımları ve `firin_dbt/tests/` altındaki özel SQL testlerinden oluşur. Testleri çalıştırmak için `firin_dbt/` içinde `dbt build` kullanılır.

Proje **103 veri testi** ve **9 dbt modelinden** oluşur; `dbt build` toplam **112 model ve test adımı** yürütür.

Altı özel SQL testi:

1. `assert_fct_staging_mutabakati`: staging ile `fct_satislar` satır sayısı ve ciro mutabakatı
2. `assert_musteri_harcamasi_mutabakati`: `dim_musteriler` ile `fct_satislar` harcama ve sipariş mutabakatı
3. `assert_tutar_ve_kar_tutarli`: tutar/kâr iş kuralı
4. `assert_rfm_tum_segmentler_dolu`: dokuz RFM segmentinin kontrolü
5. `assert_ideal_uretim_is_kurallari`: üretim önerisi iş kuralı
6. `assert_fct_israf_risk_egitim_sizinti_yok`: eğitim tablosu için sızıntı denetimi (beklenen sütun kümesi, bağımsız `k=5` pencere kontrolü, tekillik, dönem sınırı, soğuk başlangıç)

Test türleri:

- Birincil anahtar tekillik ve boş olmama kontrolleri (`unique`, `not_null`)
- Boyut ve olgu tabloları arası referans bütünlüğü (`relationships`)
- Şube kodları, haftanın günleri, ödeme ve saklama tipleri için kabul edilen değerler (`accepted_values`)
- Fire oranı, puan, adet, tutar ve RFM puanları için değer aralığı kontrolleri (`deger_araliginda`)
- Staging ile mart tabloları arasında satır sayısı ve ciro mutabakatı (`firin_dbt/tests/`)

Ek olarak `tests/test_data_contract.py` (servis tarafı geçmiş-pencere hesabının dbt ile eşitliği, özellik beyaz listesi ile `models/israf_risk_v1.meta.json` eşleşmesi ve girdi şeması sözleşmesi) ile `tests/test_ml_model.py` (pipeline, eşik, determinizm, kirli ağaç ve gerçek artefakt tutarlılık testleri) proje kökünde şu komutla çalıştırılır: `python -m pytest tests -v`

## Model

Yüksek israf riski sınıflandırma modeli (`israf_risk_v1`), `fct_israf_risk_egitim` tablosundaki 14 beyaz liste özelliği ile `DecisionTreeClassifier` (`max_depth=8`, `min_samples_leaf=20`, `random_state=42`) kullanır. Hedef eşiği `hedef_esigi = 50,0` (yalnızca eğitim kümesi 75. yüzdeliği), olasılık karar eşiği `karar_esigi = 0,36`'dır (`TimeSeriesSplit(5)` fold dışı maliyet optimizasyonu). Ayrıntılı değerlendirme, hata analizi, maliyet varsayımları ve sınırlılıklar [docs/MODEL_KARTI.md](docs/MODEL_KARTI.md) (Bölüm B) dosyasındadır.

Test dönemi özeti (`2024-10-01` – `2024-12-31`, 2.114 satır, `karar_esigi = 0,36`):

| Yöntem | Accuracy | Precision | Recall | F1 | ROC-AUC | Alarm oranı |
|---|---:|---:|---:|---:|---:|---:|
| `DecisionTreeClassifier (8, 20)` | `0,687` | `0,576` | `0,742` | `0,649` | `0,765` | %50,1 |
| `DummyClassifier` (`hep 0`) | `0,611` | `0,000` | `0,000` | `0,000` | `0,500` | %0,0 |
| `Hep 1` | `0,389` | `0,389` | `1,000` | `0,560` | `0,500` | %100,0 |

**Not:** Yalnızca `urun_adi` risk oranı kuralı (`0,36` eşiğinde, repoda betiği olmayan tek seferlik kontrol) testte `F1 = 0,656` ve `ROC-AUC = 0,765` vermektedir; model bu kuraldan daha iyi değildir ve `Indian Bakery`, `Savoury Bakery` ile `Pastry & Sweet` kategorilerinde düşük `recall` üretmektedir. Bu nedenle v1 modeli otomatik karar yerine referans/erken uyarı denemesi olarak konumlandırılmıştır.

### Model komutları

Proje kökünde sırasıyla çalıştırılır:

- `python -m ml.degerlendirme`: `reports/cv_results.csv`, `reports/model_comparison.csv`, `reports/esik_analizi.csv`, `reports/varsayimlar.md` ve `reports/secim.json` dosyalarını yeniden yazar (durdurma kuralı tetiklenirse `reports/secim.json` silinir ve çıkış kodu `2` döner).
- `python -m ml.egit`: temiz çalışma ağacı ister (`ml/`, `contracts/`, `data/`, `requirements.txt` altında commit edilmemiş veya izlenmeyen dosya olmamalıdır); `models/israf_risk_v1.joblib`, `models/israf_risk_v1.meta.json` ve `reports/metrics.json` dosyalarını yeniden yazar.
- `python -m pytest tests -v`: sözleşme ve model testlerini çalıştırır; dosya yeniden yazmaz.

`notebooks/01_model_karsilastirma.ipynb` defterini yeniden çalıştırmak için `jupyter` ve `matplotlib` ayrıca kurulmalıdır (`python -m pip install jupyter matplotlib`); bu paketler `requirements.txt`'de yoktur.

## Dokümantasyon

- `docs/dbt_docs.html`: dbt docs sayfası (indirilip tarayıcıda açılabilir)
- `docs/DATA_DICTIONARY.md`: veri sözlüğü
- `docs/MODEL_KARTI.md`: Model Kartı (Bölüm A: veri, hedef ve sızıntı; Bölüm B: model ve değerlendirme)
- `docs/KATKI_OZETI.md`: ekip üyelerinin katkı özeti
- `reports/varsayimlar.md`: CV varsayımları, maliyet duyarlılığı ve sınırlılık raporu
- `notebooks/01_model_karsilastirma.ipynb`: model karşılaştırma ve final model görselleştirme defteri
- `contracts/KARARLAR.md`: eğitim tablosu sözleşmesi ve bilinen sınırlılıklar
- `contracts/ozellik_beyaz_liste.json`: modelin kullanabileceği özellikler ve yasaklı sütunlar
- `contracts/schema.json`: canlı servis girdi şeması

---

## Eğitim tablosu ve bilinen sınırlılıklar

### İsraf Riski Eğitim Tablosu

- `fct_israf_risk_egitim`: İsraf riski tahmin modelinin eğitimi ve değerlendirilmesi için kullanılan mart tablosudur.
- Parquet çıktısı: `data/marts/fct_israf_risk_egitim.parquet`
- Hedef: `yuksek_israf_riski = 1` ise günlük `fire_orani >= hedef_esigi`. Hedef eşiği (`hedef_esigi`) yalnızca eğitim kümesinin 75. yüzdeliğinden hesaplanır; `karar_esigi` ise CV'de seçilen olasılık eşiğidir. İkisi birbirinden ayrıdır.
- Zaman ayrımı: eğitim 2023-01-01 → 2024-09-30, test 2024-10-01 → 2024-12-31. Rastgele ayrım yapılmaz.
- Özellik beyaz listesi `contracts/ozellik_beyaz_liste.json`, girdi şeması `contracts/schema.json`, kararlar `contracts/KARARLAR.md` dosyasındadır.

### Bilinen Sınırlılıklar

- **Hedef dağılımı:** Eğitim kümesinde `fire_orani`'nın 75. yüzdeliği 50,0'dır ve bu aynı zamanda en yüksek değerdir. Plan ~%25 pozitif sınıf varsaymıştı; gerçekte `>=` kuralıyla pozitif oran ≈ %38,8, "hep 0 de" taban çizgisi ≈ %61 accuracy'dir. Sebep: satırların büyük çoğunluğunda `satilmayan_adet = 1` olduğundan `fire_orani` fiilen `100 / uretilen_adet`'tir. Ayrıntı: `contracts/KARARLAR.md` Bölüm 7.
- Veri seti yalnızca 2023-01-01 ile 2024-12-31 tarihleri arasını kapsar.
- Veri setinde stock-out (stok tükenmesi) ölçümü bulunmadığından üretim güvenlik tamponları başlangıç politikasıdır.
- Geçmiş satış ve fire verileri gelecekteki israf riskini kesin olarak garanti etmez.
- 2023-2024 dışındaki tarihlerde `festival_gunu_mu` için servis tarafında varsayılan değer (0) ve uyarı kuralı uygulanır.