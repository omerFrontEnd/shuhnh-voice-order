import google.generativeai as genai
import json
import os


def _get_model():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY غير موجود في ملف .env")
    genai.configure(api_key=api_key)
    return genai.GenerativeModel("gemini-2.5-flash")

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


TRANSCRIBE_PROMPT = "انسخ هذا الصوت العربي نصاً حرفياً. الأرقام اكتبها بالأرقام وليس بالحروف (مثال: 0501234567 وليس صفر خمسة...):"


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
