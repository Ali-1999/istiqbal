# Istiqbal: salon aur clinic ke liye WhatsApp agent

## 1. Demo chalana
Python 3.11+ install karein. Windows par `run.bat`, Mac/Linux par `./run.sh`. Phir http://127.0.0.1:8000 kholein.
Demo mein login nahi hota, data farzi hai aur koi asli message nahi jata.

## 2. Asli client ke liye server par lagana
Har client ka apna alag install hota hai. Chahiye: Docker wala Linux server (VPS), aur ek subdomain jis ka DNS A record server par ho.

```
cp .env.example .env      # DOMAIN, PUBLIC_URL aur SETUP_CODE bharein
docker compose up -d --build
```

`https://<domain>/login` kholein, setup code se owner account banayein. Settings mein services, prices aur timings daalein, phir "Assistant answers new messages" on karein.
`.env` badalne ke baad `docker compose up -d` dobara chalayein.

## 3. WhatsApp
1. developers.facebook.com par app banayein, WhatsApp product add karein, business number add karein.
2. Permanent system user token banayein. Token, Phone number ID, number aur App secret `.env` mein daalein. `WHATSAPP_VERIFY_TOKEN` mein apna koi lafz rakhein.
3. Webhook: address `https://<domain>/webhook/whatsapp`, verify token wahi lafz, field `messages` subscribe karein. App ko Live mode mein karein.
4. Settings > Connections > WhatsApp > Test.

**Reminder template:** WhatsApp Manager mein naam `appointment_reminder`, category Utility, languages English (`en`) aur Arabic (`ar`):

> Hello {{1}}, this is a reminder of your {{2}} appointment at {{3}} on {{4}} at {{5}}. Reply here if you need to change it.

> مرحباً {{1}}، نذكرك بموعد {{2}} في {{3}} يوم {{4}} الساعة {{5}}. راسلنا هنا إذا احتجت أي تغيير.

Approve hone ke baad Settings mein "Send WhatsApp reminders" on karein.

**Review template** (`visit_review`, `en` aur `ar`). Meta isay Marketing category mein bhi daal sakta hai:

> Hello {{1}}, thank you for visiting {{2}}. We'd be glad to read your honest review: {{3}} Thank you!

> مرحباً {{1}}، شكراً لزيارتك {{2}}. يسعدنا نقرأ رأيك الصريح: {{3}} شكراً لك!

**Wapas bulane wala template** (`come_back`, category Marketing, `en` aur `ar`):

> Hello {{1}}, it's been a while since your last visit to {{2}}. Reply here if you'd like a new appointment, or STOP to end these messages.

> مرحباً {{1}}، مر وقت على آخر زيارة لك في {{2}}. راسلنا هنا إذا حابب تحجز موعد جديد، أو اكتب توقف لإيقاف هذه الرسائل.

Yeh sirf unhein jata hai jinhon ne offers ki ijazat di ho, roz zyada se zyada 20. Review har aane wale customer se maanga jata hai, sirf khush customers se maangna Google ke rules ke khilaf hai.

## Staff aur chutti
Settings > "Who does the work" mein har shakhs, us ki services aur hours daalein. Assistant sirf wohi waqt deta hai jab us service ka koi banda free ho. Koi staff na likhein to "Appointments at the same time" wala number chalta hai.
Chutti aur Eid jaise closed days Settings > "Days off and closed days" mein.

## Purane install ko update karna
`git pull && docker compose up -d --build`. Database khud update ho jata hai, data rehta hai.

## 4. Phone alerts
Telegram mein @BotFather se bot banayein, token `.env` mein daalein. Bot ko ek message bhejein, phir `https://api.telegram.org/bot<TOKEN>/getUpdates` par `chat.id` dekh kar `TELEGRAM_CHAT_ID` mein daalein.
Alert mein sirf customer ka naam jata hai, message nahi.

## 5. Google Ads
Ads page wali line client ki landing page par lagayein. Us page ke `wa.me` aur `api.whatsapp.com` buttons khud track ho jayenge. Ad ka link landing page hi rahe, seedha `/go` nahi.
Google Ads mein auto-tagging on rakhein aur campaign ke Final URL suffix mein `utm_campaign=<naam>` daalein.
Bookings wali file Goals > Conversions > Uploads se chadhti hai; conversion action ka naam Settings wale naam jaisa ho.
Script visitor ke browser mein click id 90 din rakhti hai, is liye UK/EU sites par cookie consent ke baad load karein.

## 6. Backup
Roz `data/backups` mein copy banti hai, 14 din tak. Yeh usi server par hoti hai, is liye hafte mein ek dafa bahar bhi utarein:
`docker compose cp app:/srv/data/backups ./backups`

## 7. AI model
`ANTHROPIC_API_KEY` daalne par customers ke message samajhne ke liye Anthropic ko jate hain. Client ki privacy policy mein likhein. Model price, slot ya jawab nahi likhta; woh hamesha Settings aur database se aate hain.

## Developers
`pip install -r requirements-dev.txt`, `python -m pytest`, `python preview/build.py`, `python preview/parity.py` (Node chahiye).
`tests/test_screens.py` asli browser mein chalta hai; Playwright aur Chromium na hon to khud skip ho jata hai.
