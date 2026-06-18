import uuid
import json
import os
import google.generativeai as genai
from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
from services.gemini import suggest_units

router = APIRouter(prefix="/api/smart", tags=["smart-order"])

sessions: dict[str, dict] = {}

EMPTY_ORDER = {
    "sender_name": None,
    "sender_phone": None,
    "sender_location": None,
    "receiver_name": None,
    "receiver_phone": None,
    "receiver_location": None,
    "goods_type": None,
    "goods_description": None,
    "goods_unit": None,
    "goods_weight": None,
    "goods_value": None,
    "shipping_type": None,
    "notes": None,
}

FIELD_LABELS = {
    "sender_name": "اسم المرسل",
    "sender_phone": "جوال المرسل",
    "sender_location": "موقع الاستلام",
    "receiver_name": "اسم المستلم",
    "receiver_phone": "جوال المستلم",
    "receiver_location": "موقع التسليم",
    "goods_type": "نوع البضاعة",
    "goods_description": "وصف البضاعة",
    "goods_unit": "وحدة البضاعة",
    "goods_weight": "وزن البضاعة",
    "goods_value": "قيمة البضاعة",
    "shipping_type": "نوع الشحن",
    "notes": "ملاحظات",
}

MANDATORY_FIELDS = [
    "sender_name", "sender_phone", "sender_location",
    "receiver_name", "receiver_phone", "receiver_location",
    "goods_type", "goods_unit", "goods_weight", "goods_value",
    "shipping_type",
]

SMART_PROMPT_TEMPLATE = """أنت نظام استخراج بيانات ذكي لطلبات الشحن.

لديك الحقول التالية (null = غير معروف):
{current_order}

رسالة العميل الجديدة: "{message}"

مهمتك:
1. استخرج أي معلومات جديدة من رسالة العميل — استخرج فقط ما ذُكر صراحةً، لا تخمين أبداً
2. حدّث الحقول المناسبة
3. فكّر: أي سؤال واحد لو أجاب عليه العميل سيكشف أكبر عدد من الحقول الأخرى؟
4. اسأل ذلك السؤال فقط (جملة واحدة مختصرة بالعربي)

قواعد مهمة:
- لا تسأل عن حقل عرفته بالفعل (قيمته ليست null)
- shipping_type يُسأل عنه دائماً آخر سؤال قبل الاكتمال (بعد اكتمال كل الحقول الأخرى الإلزامية)
- goods_description و notes لا تسأل عنهما إلا إذا بقيا الوحيدين المتبقيين
- الحقول الإلزامية هي: sender_name, sender_phone, sender_location, receiver_name, receiver_phone, receiver_location, goods_type, goods_unit, goods_weight, goods_value, shipping_type
- goods_description و notes اختيارية — لا تحسبهما في اكتمال الطلب

قواعد goods_unit و goods_weight (مهمة جداً):
- goods_unit يُسأل عنه دائماً في سؤال منفصل وحده — لا تجمعه مع الوزن أو القيمة أبداً
- بعد معرفة goods_unit حدد سؤال الوزن بناءً على الوحدة:
  * إذا كانت الوحدة وزنية (كيلو، كيلوغرام، طن) → اسأل: "كم [وحدة] من البضاعة وما قيمتها؟"
  * إذا كانت الوحدة عددية (قطعة، كرتون، طقم، صندوق، حبة، طرد) → اسأل: "كم عدد [الوحدة] وما وزنها الإجمالي وقيمتها؟" — الوزن الإجمالي مطلوب لتحديد السيارة
  * إذا كانت الوحدة حجمية (متر مكعب) → اسأل: "ما أبعاد البضاعة (طول × عرض × ارتفاع بالمتر) وما قيمتها؟"
- إذا قال العميل "لا أعرف الوزن" → لا تعد السؤال، بدلاً من ذلك قل: "لتحديد السيارة المناسبة، هل الشحنة: صغيرة (أقل من 10 كجم — دباب)، متوسطة (10-100 كجم — نص طن)، أم كبيرة (أكثر من 100 كجم — شاحنة)؟"
- إذا اختار العميل تقديراً: صغير="أقل من 10 كجم"، متوسط="10 إلى 100 كجم"، كبير="أكثر من 100 كجم"
- إذا اكتملت كل الحقول الإلزامية أرجع complete: true مع next_question: null

تعليمات JSON:
- updated_fields: الحقول التي تغيّرت فعلياً فقط (ليس كل الحقول)
- next_question: السؤال التالي بالعربي أو null إذا اكتمل الطلب
- reasoning: سبب اختيار هذا السؤال تحديداً (بالعربي، جملة واحدة)
- complete: true أو false

أرجع JSON فقط بدون أي نص إضافي:
{{
  "updated_fields": {{ ... }},
  "next_question": "...",
  "reasoning": "...",
  "complete": false
}}"""


def _get_model():
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY غير موجود في ملف .env")
    genai.configure(api_key=api_key)
    return genai.GenerativeModel("gemini-2.5-flash")


def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        raw = parts[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def _is_complete(order: dict) -> bool:
    return all(order.get(f) is not None for f in MANDATORY_FIELDS)


def _call_gemini_smart(order: dict, message: str) -> dict:
    model = _get_model()
    order_json = json.dumps(order, ensure_ascii=False, indent=2)
    prompt = SMART_PROMPT_TEMPLATE.format(
        current_order=order_json,
        message=message,
    )
    response = model.generate_content(prompt)
    return _parse_json(response.text)


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str


@router.post("/chat")
async def smart_chat(req: ChatRequest):
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=400, detail="الرسالة فارغة")

    # استرجاع أو إنشاء جلسة
    if req.session_id and req.session_id in sessions:
        session_id = req.session_id
        order = dict(sessions[session_id])
    else:
        session_id = str(uuid.uuid4())
        order = dict(EMPTY_ORDER)

    try:
        result = _call_gemini_smart(order, req.message.strip())
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"تعذّر معالجة الطلب: {str(e)}"
        ) from e

    # تطبيق الحقول المحدّثة
    updated_fields = result.get("updated_fields", {})
    for field, value in updated_fields.items():
        if field in order and value is not None:
            order[field] = value

    # التحقق من الاكتمال
    complete = _is_complete(order)

    sessions[session_id] = order

    # اقتراحات الوحدة — لو السؤال التالي عن الوحدة وعندنا goods_type
    unit_suggestions = []
    next_q = result.get("next_question") if not complete else None
    if not complete and order.get("goods_type") and order.get("goods_unit") is None:
        if next_q and ("وحدة" in next_q or "قياس" in next_q or "unit" in next_q.lower()):
            try:
                unit_suggestions = suggest_units(order["goods_type"])
            except Exception:
                unit_suggestions = []

    return JSONResponse(content={
        "session_id": session_id,
        "order": order,
        "next_question": next_q,
        "reasoning": result.get("reasoning", ""),
        "complete": complete,
        "unit_suggestions": unit_suggestions,
    })
