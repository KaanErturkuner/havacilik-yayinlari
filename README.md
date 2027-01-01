# Havacılık yayınları

FAA, ICAO, EASA, EUROCONTROL, Flight Safety Foundation, AAIB, BEA, TSB, NASA ASRS, NTSB, UEİM, SHGM, CHIRP, IATA, SUST ve TAIC yayınlarını (dergi, bülten, kaza raporu, olay bildirimi) listeleyen site. GitHub Actions her gün resmi sayfaları tarar, yeni sayıyı `data.json` dosyasına ekler ve mail atar.

## Dosyalar
- `index.html`: site (GitHub Pages)
- `account.js`: kullanıcı girişi, favori ve okundu kaydı
- `config.json`: Supabase ayarı (`supabaseUrl`, `supabaseKey`); boşsa işaretler yalnızca tarayıcıda saklanır
- `supabase.sql`: profil tablosu ve erişim kuralları (herkes yalnızca kendi profilini görür)
- `data.json`: yayın listesi. Alanlar: `org`, `pub`, `title`, `date` (YYYY-AA-GG), `url`, `note`, `type` (kaza, bildirim, bulten, dergi, yillik), `sum` (Türkçe özet), `desc` (kurumun açıklaması), `event` (olay tarihi), `ac` (uçak tipi), `topics` (konu)
- `scripts/check.py`: günlük tarama ve mail
- `scripts/enrich.py`: tür, etiket ve Türkçe özet
- `seen.json`, `status.json`: taramanın kendi kayıtları (otomatik)

## Kurulum
1. **Site:** Settings > Pages > Build and deployment > Source: "Deploy from a branch", Branch: `main`, klasör `/ (root)`, Save. Ücretsiz hesapta Pages için depo herkese açık olmalı (Settings > General > Danger Zone > Change visibility).
2. **Gmail uygulama şifresi:** Google hesabında 2 adımlı doğrulama açık olmalı. https://myaccount.google.com/apppasswords adresinde yeni bir uygulama şifresi oluştur (16 harf).
3. **Secrets:** Settings > Secrets and variables > Actions > New repository secret ile üçünü ekle:
   - `GMAIL_USER`: Gmail adresin
   - `GMAIL_APP_PASSWORD`: uygulama şifresi
   - `MAIL_TO`: mailin gideceği adres
4. **İlk çalıştırma:** Actions > Günlük kontrol > Run workflow. İlk tarama mevcut sayıları işaretler, mail atmaz. Sonraki her yeni sayıda mail gelir.

## Kullanıcı girişi (Supabase, ücretsiz)
1. https://supabase.com/dashboard adresinde proje oluştur.
2. SQL Editor'a `supabase.sql` içeriğini yapıştır, Run.
3. Authentication > Sign In / Providers > Email: "Confirm email" seçeneğini kapat. Böylece hesap, e-posta doğrulaması olmadan hemen açılır.
4. Project URL ve publishable (anon) key değerlerini `config.json` dosyasına yaz. Bu ikisi gizli değildir; veriyi koruyan `supabase.sql` içindeki erişim kurallarıdır. `service_role` / secret anahtarını asla yazma.
5. (İsteğe bağlı) "Parolamı unuttum" için: Authentication > URL Configuration altında Site URL ve Redirect URLs alanlarına sitenin tam adresini, Authentication > Emails > SMTP Settings altında kendi SMTP bilgilerini yaz (Gmail: `smtp.gmail.com`, port 465, uygulama şifresi). Hazır e-posta gönderimi çok sınırlıdır.

Girişte e-posta yerine yalın kullanıcı adı da kullanılabilir; bu hesaplarda "Parolamı unuttum" çalışmaz, parola **Hesabım** ekranından değiştirilir.

Ücretsiz proje kullanılmayınca duraklatıldığı için günlük tarama veritabanına küçük bir istek atar.

## Türkçe özetler (isteğe bağlı)
BEA, UEİM, SUST ve çoğu TSB kaydının özeti kalıptan üretilir. Diğer yeni kayıtların özetlenmesi için `ANTHROPIC_API_KEY` secret'ını ekle; ücretlidir ve en fazla 25 kayıt/gün işlenir. Anahtar yoksa kurumun kendi açıklaması gösterilir.

Bir kaynak okunamazsa çalışma özetinde ve sitenin altında görünür; diğer kaynaklar etkilenmez.

Otomatik izlenemeyenler: Airbus Safety First (bot koruması), JTSB (yanıt vermiyor), ICAO Journal (403). Sitede resmi sayfa bağlantıları var.
