# Havacılık yayınları

FAA, ICAO, EASA, EUROCONTROL, Flight Safety Foundation, AAIB, BEA, TSB, NASA ASRS ve NTSB yayınlarını (dergi sayıları ve kaza/olay raporları) listeleyen site. GitHub Actions her gün resmi sayfaları tarar, yeni sayıyı `data.json` dosyasına ekler ve mail atar.

## Dosyalar
- `index.html`: site (GitHub Pages)
- `data.json`: yayın listesi. Alanlar: `org` (FAA, ICAO, EASA, EUROCONTROL, FSF, AAIB, BEA, TSB, NASA, NTSB), `pub`, `title`, `date` (YYYY-AA-GG), `url`, `note`
- `scripts/check.py`: günlük tarama ve mail
- `seen.json`, `status.json`: taramanın kendi kayıtları (otomatik)

## Kurulum
1. **Site:** Settings > Pages > Build and deployment > Source: "Deploy from a branch", Branch: `main`, klasör `/ (root)`, Save. Ücretsiz hesapta Pages için depo herkese açık olmalı (Settings > General > Danger Zone > Change visibility).
2. **Gmail uygulama şifresi:** Google hesabında 2 adımlı doğrulama açık olmalı. https://myaccount.google.com/apppasswords adresinde yeni bir uygulama şifresi oluştur (16 harf).
3. **Secrets:** Settings > Secrets and variables > Actions > New repository secret ile üçünü ekle:
   - `GMAIL_USER`: Gmail adresin
   - `GMAIL_APP_PASSWORD`: uygulama şifresi
   - `MAIL_TO`: mailin gideceği adres
4. **İlk çalıştırma:** Actions > Günlük kontrol > Run workflow. İlk tarama mevcut sayıları işaretler, mail atmaz. Sonraki her yeni sayıda mail gelir.

Bir kaynak okunamazsa çalışma özetinde ve sitenin altında görünür; diğer kaynaklar etkilenmez.
