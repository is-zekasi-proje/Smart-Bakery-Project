# PR Notu: `fct_israf_risk_egitim` Sözleşme, Sızıntı Koruması ve Servis Referansı

- **Dal:** `feat/a-egitim-tablosu` (son commit: `08106ce`)
- **Grain & Pencere:** `magaza_id × urun_adi × siparis_tarihi`, `k=5` geçmiş penceresi (`ROWS BETWEEN 5 PRECEDING AND 1 PRECEDING`). Soğuk başlangıçta (`0` gözlem) `NULL`; `1–4` gözlemde dolgu/imputasyon yapılmadan kısmi ortalama.
- **Kapsam ve Sınıf Oranları:**
  - Toplam: `16.563` satır (`egitim`: `14.449`, `test`: `2.114`)
  - Pozitif sınıf (`hedef_ham_fire_orani >= 50`): eğitim `%38,8`, test `%38,9` (`> 50`: `%0`, `= 50`: `%38,8`)
  - Soğuk başlangıç: `105` satır (`%0,6`); 5'ten az gözlem: `525` satır (`%3,2`)
- **Servis Referansı & Beyaz Liste:**
  - `ref_satilan_adet` eklendi (`contracts/KARARLAR.md` Bölüm 3–4 güncellendi).
  - `contracts/ozellik_beyaz_liste.json` eklendi.
  - `scripts/gecmis_pencere.py` ve `tests/test_data_contract.py` eklendi.
- **Doğrulama:**
  - `dbt build --select fct_israf_risk_egitim+` → `PASS=12 WARN=0 ERROR=0` (toplam proje testi `103`).
  - `assert_fct_israf_risk_egitim_sizinti_yok` → yasaklı sütun + bağımsız pencere kontrolü `PASS`.
- **Notlar / Bekleyenler:**
  - C için servis entegrasyon notu aşağıdadır (`serving/predict.py` tarafında `scripts/gecmis_pencere.py` kullanımı).
  - C'nin PR onayı henüz alınmadı.