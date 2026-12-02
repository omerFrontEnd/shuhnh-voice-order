import google.generativeai as genai
import json
import os


def _get_model():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY غير موجود في ملف .env")
    genai.configure(api_key=api_key)
    return genai.GenerativeModel(os.getenv("TEXT_MODEL", "gemini-3.8-flash"))

EXTRACTION_PROMPT = """
أنت نظام استخراج بيانات لطلبات الشحن. مهمتك استخراج المعلومات وإرجاعها كـ JSON صارم.

القواعد الصارمة:
1. استخرج فقط ما ذُكر صراحةً — لا تخمين أبداً
2. أي معلومة غير مذكورة = null
3. لا تستنتج من السياق (مثال: لو قال "أبي أرسل من الرياض" لا تفترض أنه يسكن الرياض)
4. أرجع JSON فقط بدون أي نص إضافي
5. الأسماء يجب أن تكون أسماء حقيقية — إذا ذكر صفة قرابة فقط (مثل: أمي، أبي، أخي، أختي، خالي، عمي، جدي، زوجتي، صديقي) دون اسم حقيقي فأرجع null لحقل الاسم

الحقول المطلوبة:
- sender_name: اسم المرسل (نص أو null)
- sender_phone: جوال المرسل بالأرقام فقط (نص أو null)
- sender_location: موقع الاستلام (نص أو null)
- receiver_name: اسم المستلم (نص أو null)
- receiver_phone: جوال المستلم بالأرقام فقط (نص أو null)
- receiver_location: موقع التسليم (نص أو null)
- goods_type: نوع البضاعة (نص أو null)
- goods_description: وصف البضاعة (نص أو null)
- goods_unit: وحدة البضاعة مثل كيلو/صندوق/طرد/قطعة (نص أو null)
- goods_weight: وزن البضاعة — رقم بالكيلوغرام أو وصف تقريبي مثل "أقل من 10 كجم" (نص أو null)
- goods_value: قيمة البضاعة بالأرقام فقط (رقم أو null)
- notes: أي ملاحظات إضافية ذكرها العميل مثل هشاشة أو تعليمات خاصة (نص أو null)
- shipping_type: نوع الشحن — "سريع" أو "مجدول" فقط (نص أو null)

أمثلة:
---
المدخل: "أبي أرسل تمر من الرياض للدمام، المستلم اسمه أحمد جواله 0501234567"
{
  "sender_name": null,
  "sender_phone": null,
  "sender_location": "الرياض",
  "receiver_name": "أحمد",
  "receiver_phone": "0501234567",
  "receiver_location": "الدمام",
  "goods_type": "تمر",
  "goods_description": null,
  "goods_unit": null,
  "goods_weight": null,
  "goods_value": null,
  "notes": null,
  "shipping_type": null
}
---
المدخل: "عندي شحنة ملابس 50 كيلو قيمتها 2000 ريال أبي أوصلها بشكل عاجل، البضاعة هشة"
{
  "sender_name": null,
  "sender_phone": null,
  "sender_location": null,
  "receiver_name": null,
  "receiver_phone": null,
  "receiver_location": null,
  "goods_type": "ملابس",
  "goods_description": null,
  "goods_unit": "كيلو",
  "goods_weight": 50,
  "goods_value": 2000,
  "notes": "البضاعة هشة",
  "shipping_type": "سريع"
}
---
أرجع JSON فقط:
"""

UNIT_SUGGESTION_PROMPT = """
بناءً على نوع البضاعة "{goods_type}"، اقترح قائمة من 3 إلى 5 وحدات قياس مناسبة لشركات الشحن.
الوحدات المقبولة فقط: وحدات الوزن (كيلو، طن، كيلوغرام) أو وحدات العدد (قطعة، حبة، طقم، صندوق، كرتون، طرد، درزن) أو متر مكعب للبضائع الضخمة.
لا تقترح أبداً: متر طولي، سنتيمتر، مليمتر، لتر، أو أي وحدة قياس طول أو حجم سائل.
أرجع JSON فقط بهذا الشكل:
{{"units": ["وحدة1", "وحدة2", "وحدة3"]}}
"""

ANSWER_EXTRACTION_PROMPT = """
أنت نظام استخراج بيانات. استخرج من المدخل المعلومات المطلوبة فقط.

الحقول المطلوبة: {fields}

القواعد:
1. استخرج فقط ما ذُكر صراحةً
2. أرجع JSON فقط بالحقول المطلوبة
3. أي حقل غير مذكور = null
4. الأسماء يجب أن تكون أسماء حقيقية — صفات القرابة (أمي، أبي، أخي، خالي، عمي...) = null

أرجع JSON فقط:
"""


def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        raw = parts[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def extract_order_fields(text: str) -> dict:
    model = _get_model()
    response = model.generate_content([EXTRACTION_PROMPT, text])
    return _parse_json(response.text)


TRANSCRIBE_PROMPT = """انسخ هذا الصوت العربي نصاً حرفياً، مع تطبيق قواعد الأرقام التالية بدقة:

1. حوّل كل رقم منطوق إلى أرقام إنجليزية (0-9)، سواء نُطق بالفصحى أو باللهجة الدارجة أو مختلطاً مع أرقام.
2. اللهجة الخليجية/الدارجة للأرقام — عامِلها كلها كأرقام:
   صفر/زيرو=0 · واحد/وحده=1 · اثنين/ثنين/اثنينِ=2 · ثلاثة/ثلاث/تلاتة=3 · أربعة/اربع/اربعه=4 ·
   خمسة/خمس/خمسه=5 · ستة/ست/سته=6 · سبعة/سبع/سبعه=7 · ثمانية/ثمان/ثمنية/ثمنيه=8 · تسعة/تسع/تسعه=9 · عشرة=10
3. أرقام الجوال: اجمع الأرقام المتتابعة في سلسلة واحدة متصلة بدون فراغات ولا فواصل (مثال: قال «صفر تسعة خمسة واحد اثنين ثلاثة أربعة خمسة ستة سبعة» → اكتب 0951234567).
   وإن نطق بعضها أرقاماً وبعضها كلمات («0 تسع 5») فحوّل الكل ودمجها: 095.
4. الأعداد المركّبة للقيم والأوزان حوّلها أيضاً: «خمسة وعشرين»=25 · «مية»/«مئة»=100 · «ألفين»=2000 · «ألف وخمسمية»=1500.
5. لا تكتب أي رقم بالحروف إطلاقاً. باقي الكلام انسخه كما هو حرفياً.

النص:"""


# ── تطبيع الأرقام (شبكة أمان حتمية بعد النسخ الصوتي) ──────────────────────────
_AR_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")

# كلمة رقمية مفردة → خانة واحدة (يشمل الفصحى وتنويعات اللهجة)
_DIGIT_WORDS = {
    "صفر": "0", "زيرو": "0",
    "واحد": "1", "وحده": "1", "واحده": "1", "وحدة": "1",
    "اثنين": "2", "إثنين": "2", "ثنين": "2", "اثنان": "2",
    "ثلاثة": "3", "ثلاث": "3", "تلاتة": "3", "ثلاثه": "3", "تلاته": "3",
    "أربعة": "4", "اربعة": "4", "اربع": "4", "أربع": "4", "اربعه": "4", "أربعه": "4",
    "خمسة": "5", "خمس": "5", "خمسه": "5",
    "ستة": "6", "ست": "6", "سته": "6",
    "سبعة": "7", "سبع": "7", "سبعه": "7",
    "ثمانية": "8", "ثمان": "8", "ثمنية": "8", "ثمنيه": "8", "ثمانيه": "8",
    "تسعة": "9", "تسع": "9", "تسعه": "9",
}


def normalize_digits(text: str | None) -> str | None:
    """يحوّل الأرقام الهندية-العربية (٠-٩) إلى إنجليزية (0-9)."""
    if not text:
        return text
    return text.translate(_AR_INDIC)


GCC_CC = ("966", "971", "965", "974", "973", "968")

def phone_status(value: str | None) -> str:
    """يفحص رقم الجوال بعد التطبيع. يُعيد: ok | missing | incomplete | fake.
    السعودية: 10 خانات تبدأ بـ 05. الخليج: 8 خانات محلية أو برمز الدولة."""
    d = normalize_phone(value) or ""
    if not d:
        return "missing"
    if d.startswith("00"):
        d = d[2:]
    for cc in GCC_CC:
        if d.startswith(cc):
            d = d[len(cc):]
            break
    if d.startswith("5") and len(d) == 9:      # 5XXXXXXXX → 05XXXXXXXX
        d = "0" + d
    core = d[2:] if d.startswith("05") else d
    # رقم وهمي: كل الخانات متطابقة أو شبه أصفار (مثل 0500000000)
    if core and (len(set(core)) <= 1 or core.count("0") >= len(core) - 1):
        return "fake"
    if len(d) == 10 and d.startswith("05"):
        return "ok"
    if len(d) == 8 and not d.startswith("0"):  # محلي خليجي
        return "ok"
    return "incomplete"


def normalize_phone(value: str | None) -> str | None:
    """يعيد بناء رقم الجوال من نص قد يخلط أرقاماً وكلمات دارجة → سلسلة أرقام متصلة.
    مثال: "0 تسع 5" → "095" ، "٠٥٠١٢٣٤٥٦٧" → "0501234567"."""
    if not value:
        return value
    txt = normalize_digits(str(value))
    out: list[str] = []
    # نمرّ على كل رمز: الأرقام تُبقى، والكلمات الرقمية تُحوَّل، وغيرها يُتجاهل
    token = ""
    for ch in txt + " ":
        if ch.isdigit():
            out.append(ch)
            token = ""
        elif ch.isalpha() or ch in "ًٌٍَُِّْ":
            token += ch
        else:
            if token in _DIGIT_WORDS:
                out.append(_DIGIT_WORDS[token])
            token = ""
    digits = "".join(out)
    return digits or None


def extract_order_from_audio(audio_bytes: bytes, mime_type: str = "audio/webm") -> tuple[str, dict]:
    model = _get_model()
    audio_part = {"mime_type": mime_type, "data": audio_bytes}
    transcribe_prompt = TRANSCRIBE_PROMPT
    transcription_response = model.generate_content([transcribe_prompt, audio_part])
    transcribed_text = transcription_response.text.strip()

    extraction_response = model.generate_content([EXTRACTION_PROMPT, transcribed_text])
    extracted = _parse_json(extraction_response.text)
    return transcribed_text, extracted


def extract_answer_from_audio(audio_bytes: bytes, fields: list, mime_type: str = "audio/webm") -> tuple[str, dict]:
    model = _get_model()
    audio_part = {"mime_type": mime_type, "data": audio_bytes}
    transcribe_prompt = TRANSCRIBE_PROMPT
    transcription_response = model.generate_content([transcribe_prompt, audio_part])
    transcribed_text = transcription_response.text.strip()

    extracted = extract_answer_fields(transcribed_text, fields)
    return transcribed_text, extracted


def suggest_units(goods_type: str) -> list:
    model = _get_model()
    prompt = UNIT_SUGGESTION_PROMPT.format(goods_type=goods_type)
    response = model.generate_content(prompt)
    result = _parse_json(response.text)
    return result.get("units", [])


def extract_answer_fields(text: str, fields: list) -> dict:
    model = _get_model()
    prompt = ANSWER_EXTRACTION_PROMPT.format(fields=", ".join(fields))
    response = model.generate_content([prompt, text])
    return _parse_json(response.text)


def enhance_address(address: str) -> str:
    """يُحسّن العنوان ليكون أدق لـ Geocoding API."""
    model = _get_model()
    prompt = f"""أنت نظام تحسين عناوين للمملكة العربية السعودية.
حوّل العنوان التالي إلى صيغة رسمية كاملة تناسب Google Geocoding API.
أضف: الحي إن عُرف، المدينة، المنطقة الإدارية، المملكة العربية السعودية.
أرجع العنوان المحسّن فقط بدون أي شرح أو نص إضافي.

العنوان: {address}"""
    try:
        response = model.generate_content(prompt)
        enhanced = response.text.strip()
        if not enhanced or len(enhanced) > 300:
            return address
        return enhanced
    except Exception:
        return address
