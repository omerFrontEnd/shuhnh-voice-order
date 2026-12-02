# Voice-to-Order — شحنة

## نظرة عامة
نظام صوتي لإنشاء طلبات الشحن على منصة شحنة (shuhnh.sa). بدل نموذج 13 حقلاً على 4 خطوات، العميل يتكلم بشكل طبيعي والنظام يستخرج البيانات ويسأل فقط عن الناقص.

## الـ Stack
| الطبقة | التقنية |
|--------|---------|
| Frontend | JavaScript + MediaRecorder API |
| Backend | Python + FastAPI |
| STT + AI | Google Gemini API (صوت مباشر بدون Whisper) |
| Maps | Google Places API |
| Session State | Backend in-memory (Redis لاحقاً) |

## هيكل المشروع
```
Voice-to-Order/
├── CLAUDE.md
├── backend/
│   ├── main.py
│   ├── requirements.txt
│   ├── .env
│   ├── routers/
│   │   └── order.py           # كل الـ endpoints
│   ├── services/
│   │   ├── gemini.py          # STT + Extraction (Gemini فقط)
│   │   └── places.py          # Google Places wrapper
│   └── models/
│       └── order.py           # Pydantic models + منطق الحقول
└── frontend/
    ├── index.html
    ├── app.js
    └── style.css
```

## الحقول (12 إلزامي + 1 اختياري)
```json
{
  "sender_name": null,
  "sender_phone": null,
  "sender_location": null,
  "receiver_name": null,
  "receiver_phone": null,
  "receiver_location": null,
  "goods_type": null,
  "goods_description": null,
  "goods_unit": null,
  "goods_weight": null,
  "goods_value": null,
  "shipping_type": null,
  "notes": null
}
```
`notes` اختياري — لا يدخل في منطق `is_complete()`. يُسأل عنه مرة واحدة بعد اكتمال الحقول الإلزامية قبل شاشة المراجعة.

## مجموعات الأسئلة (عند وجود nulls)
1. **المرسل:** sender_name + sender_phone + sender_location
2. **المستلم:** receiver_name + receiver_phone + receiver_location
3. **البضاعة:** goods_type + goods_description + goods_unit + goods_weight + goods_value
4. **الشحن:** shipping_type — يُسأل عنه دائماً في النهاية
5. **الملاحظات (اختياري):** notes — شاشة منفصلة بعد اكتمال الإلزامية، مع زر "تخطي"

## قواعد الاستخراج
- Gemini يستخرج فقط ما ذُكر صراحةً — لا تخمين أبداً
- الصوت يُرسل مباشرة لـ Gemini (transcription + extraction في خطوتين داخل نفس الـ service)
- goods_unit: إذا null وعندنا goods_type، Gemini يقترح وحدات كـ options للاختيار
- shipping_type: يُسأل عنه آخراً حتى لو ذُكر مبكراً

## مسار Google Places
1. العنوان موجود → Places API → نتيجة موجودة → تأكيد على خريطة
2. العنوان موجود → Places API → لا نتيجة → سؤال "إلى أين؟"
3. العميل يجيب بمدينة عامة → سؤال "أين في [المدينة]؟" + خريطة للتحديد

## الـ Endpoints
### POST /api/extract-text
- Input: `text_only` (form field)
- يرسل النص مباشرة لـ Gemini → JSON
- Output: `{ session_id, order, missing_groups, next_question, complete }`

### POST /api/transcribe-and-extract
- Input: audio file (multipart)
- يرسل الصوت لـ Gemini → نص + JSON في خطوة واحدة
- Output: `{ session_id, order, missing_groups, next_question, transcribed_text, complete }`

### POST /api/answer
- Input: `{ session_id, answer_text?, audio?, selected_unit?, confirmed_location?, location_field? }`
- لو صوت: Gemini يحوله ويستخرج الحقول مباشرة
- يحدّث JSON ويفحص الناقص
- Output: `{ order, missing_groups, next_question, transcribed_text?, complete }`

## معالجة فشل الصوت
- رسالة واضحة للعميل: "تعذّر معالجة الصوت. حاول مرة أخرى أو اكتب طلبك."
- خيار إعادة التسجيل أو الكتابة يدوياً

## متغيرات البيئة (.env)
```
GEMINI_API_KEY=AI...
GOOGLE_PLACES_API_KEY=AI...
```

## تشغيل الخادم
```powershell
cd backend
.\venv\Scripts\activate
uvicorn main:app --reload
```
الـ venv يستخدم Python 3.12 (مثبّت عبر uv لأن Python 3.14 لا يدعم pydantic-core بعد)

## حالة التنفيذ
- [x] تصميم المشروع والـ stack
- [x] كتابة Gemini prompt (نص + صوت)
- [x] إعداد FastAPI والمكتبات (Python 3.12 venv)
- [x] endpoint الأول (extract-text + transcribe-and-extract)
- [x] منطق الحقول الناقصة والأسئلة المجمعة
- [x] endpoint الثاني (answer + update)
- [x] Google Places + التدريج
- [x] Frontend (ميكروفون + أسئلة + خريطة + مراجعة)
- [x] إضافة goods_weight (إلزامي) و notes (اختياري) — Backend + Frontend
- [ ] إضافة GEMINI_API_KEY و GOOGLE_PLACES_API_KEY في .env
- [ ] تجربة فعلية واختبار
