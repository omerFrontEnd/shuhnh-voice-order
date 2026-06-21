import uuid
import json
import os
import google.generativeai as genai
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
from services.gemini import suggest_units, extract_order_from_audio, extract_answer_from_audio, TRANSCRIBE_PROMPT
from services.places import search_place, build_location_question

router = APIRouter(prefix="/api/smart", tags=["smart-order"])

sessions: dict[str, dict] = {}
confirmed_locations: dict[str, set] = {}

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
    "goods_type", "goods_description", "goods_unit", "goods_weight", "goods_value",
    "shipping_type",
]

WEIGHT_UNITS = {"كيلو", "كيلوغرام", "كيلوجرام", "طن"}
VOLUME_UNITS = {"متر مكعب"}
COUNT_UNITS = {"قطعة", "حبة", "طقم", "صندوق", "كرتون", "طرد", "درزن"}


def get_weight_mode(unit: str | None) -> str:
    if not unit:
        return "exact"
    if unit in WEIGHT_UNITS:
        return "exact"
    if unit in VOLUME_UNITS:
        return "dimensions"
    return "estimate"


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
- goods_type يُسأل عنه أولاً من بين حقول البضاعة — قد يكشف الوحدة تلقائياً
- إذا ذكر العميل الوحدة صراحةً ضمن نوع البضاعة أو وصفها (مثال: "كراتين تمر" → كرتون، "تمر بالكيلو" → كيلو، "50 قطعة موبايل" → قطعة) → استنبطها وضعها في goods_unit مباشرة بدون سؤال
- إذا لم تكن الوحدة واضحة من الكلام → اسألها في سؤال منفصل
- notes لا تسأل عنه إلا في نهاية الطلب بعد اكتمال كل الحقول الإلزامية
- الحقول الإلزامية هي: sender_name, sender_phone, sender_location, receiver_name, receiver_phone, receiver_location, goods_type, goods_description, goods_unit, goods_weight, goods_value, shipping_type
- notes فقط اختياري — لا تحسبه في اكتمال الطلب
- goods_description إلزامي — اسأل عنه ضمن مجموعة البضاعة مع goods_type إذا لم يُذكر
- الأسماء يجب أن تكون أسماء حقيقية — إذا ذكر صفة قرابة فقط (أمي، أبي، أخي، أختي، خالي، عمي، جدي، زوجتي، صديقي) دون اسم حقيقي فأرجع null لحقل الاسم وهذا يعني أن الاسم لا يزال مطلوباً

تسلسل الأسئلة الإلزامي — اتبعه بهذا الترتيب الدقيق:
1. اسأل عن sender_name وsender_phone في سؤال واحد (ممكن تجمعهما)
2. اسأل عن sender_location وحده في سؤال منفصل (لا تجمعه مع أي شيء آخر)
3. اسأل عن receiver_name وreceiver_phone في سؤال واحد (ممكن تجمعهما)
4. اسأل عن receiver_location وحده في سؤال منفصل (لا تجمعه مع أي شيء آخر)
5. اسأل عن البضاعة: goods_type وgoods_description في سؤال واحد
6. اسأل عن goods_unit وحدها إذا لم تُستنبط
7. اسأل عن goods_weight (أو العدد والأبعاد حسب الوحدة)
8. اسأل عن goods_value
9. اسأل عن shipping_type (آخر سؤال دائماً)
المواقع (sender_location وreceiver_location) لا تُجمع أبداً مع اسم أو رقم جوال في نفس السؤال.

قواعد goods_unit و goods_weight (مهمة جداً):
- goods_unit يُسأل عنه دائماً في سؤال منفصل وحده — لا تجمعه مع الوزن أو القيمة أبداً
- بعد معرفة goods_unit حدد سؤال الوزن بناءً على الوحدة:
  * إذا كانت الوحدة وزنية (كيلو، كيلوغرام، طن) → اسأل: "كم [وحدة] من البضاعة وما قيمتها؟"
  * إذا كانت الوحدة عددية (قطعة، كرتون، طقم، صندوق، حبة، طرد):
    - goods_weight يُسأل عنه دائماً في سؤال منفصل وحده: "ما الوزن الإجمالي بالكيلو؟"
    - العدد (goods_weight) والقيمة (goods_value) ممكن يجتمعان في سؤال واحد إذا كلاهما null: "كم عدد [الوحدة] وما قيمتها؟"
    - لكن لو goods_weight لا يزال null بعد معرفة العدد → اسأل عنه وحده: "ما الوزن الإجمالي بالكيلو؟"
  * إذا كانت الوحدة حجمية (متر مكعب) → اسأل: "ما أبعاد البضاعة (طول × عرض × ارتفاع بالمتر) وما قيمتها؟"
- إذا ذكر العميل وزناً بوحدة غير صحيحة للوزن (مثل: لتر، سم، متر، طول) → لا تحفظه في goods_weight، وأخبره: "ذكرت '[الوحدة التي ذكرها]' وهي ليست وحدة وزن — نحتاج الوزن بالكيلوغرام. كم يزن إجمالاً بالكيلو؟"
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


async def _enrich_locations(session_id: str, order: dict) -> dict:
    """يفحص العناوين ويرجع location_check لأول عنوان يحتاج تأكيد فقط."""
    already_confirmed = confirmed_locations.get(session_id, set())
    for field in ("sender_location", "receiver_location"):
        if field in already_confirmed:
            continue
        address = order.get(field)
        if not address:
            continue

        location_q = await build_location_question(address)

        if location_q.get("type") == "refine_location":
            return {field: {"status": "refine_location", **location_q}}
        else:
            place = await search_place(address)
            if place:
                return {field: {"status": "found", "place": place}}
            else:
                return {field: {"status": "not_found", **location_q}}

    return {}


def _build_response(session_id: str, order: dict, next_question: str | None,
                    reasoning: str, complete: bool, unit_suggestions: list,
                    weight_mode: str, location_checks: dict) -> dict:
    return {
        "session_id": session_id,
        "order": order,
        "next_question": next_question,
        "reasoning": reasoning,
        "complete": complete,
        "unit_suggestions": unit_suggestions,
        "weight_mode": weight_mode,
        "location_checks": location_checks,
    }


class ChatRequest(BaseModel):
    session_id: Optional[str] = None
    message: str


@router.post("/chat")
async def smart_chat(req: ChatRequest):
    if not req.message or not req.message.strip():
        raise HTTPException(status_code=400, detail="الرسالة فارغة")

    if req.session_id and req.session_id in sessions:
        session_id = req.session_id
        order = dict(sessions[session_id])
    else:
        session_id = str(uuid.uuid4())
        order = dict(EMPTY_ORDER)
        confirmed_locations[session_id] = set()

    try:
        result = _call_gemini_smart(order, req.message.strip())
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"تعذّر معالجة الطلب: {str(e)}") from e

    updated_fields = result.get("updated_fields", {})
    for field, value in updated_fields.items():
        if field in order and value is not None:
            order[field] = value

    complete = _is_complete(order)
    sessions[session_id] = order

    next_q = result.get("next_question") if not complete else None
    reasoning = result.get("reasoning", "")

    unit_suggestions = []
    weight_mode = get_weight_mode(order.get("goods_unit"))

    if not complete and order.get("goods_type") and order.get("goods_unit") is None:
        if next_q and ("وحدة" in next_q or "قياس" in next_q or "unit" in next_q.lower()):
            try:
                unit_suggestions = suggest_units(order["goods_type"])
            except Exception:
                unit_suggestions = []

    location_checks = await _enrich_locations(session_id, order)

    return JSONResponse(content=_build_response(
        session_id, order, next_q, reasoning, complete,
        unit_suggestions, weight_mode, location_checks
    ))


@router.post("/chat/audio")
async def smart_chat_audio(
    audio: UploadFile = File(...),
    session_id: Optional[str] = Form(None),
):
    """تحويل صوت ثم معالجته كرسالة نصية."""
    audio_bytes = await audio.read()
    mime_type = audio.content_type or "audio/webm"

    try:
        model = _get_model()
        audio_part = {"mime_type": mime_type, "data": audio_bytes}
        response = model.generate_content([TRANSCRIBE_PROMPT, audio_part])
        transcribed_text = response.text.strip()
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail="تعذّر معالجة الصوت. حاول مرة أخرى أو اكتب طلبك."
        ) from e

    if session_id and session_id in sessions:
        order = dict(sessions[session_id])
        sid = session_id
    else:
        sid = str(uuid.uuid4())
        order = dict(EMPTY_ORDER)
        confirmed_locations[sid] = set()

    try:
        result = _call_gemini_smart(order, transcribed_text)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"تعذّر معالجة الطلب: {str(e)}") from e

    updated_fields = result.get("updated_fields", {})
    for field, value in updated_fields.items():
        if field in order and value is not None:
            order[field] = value

    complete = _is_complete(order)
    sessions[sid] = order

    next_q = result.get("next_question") if not complete else None
    reasoning = result.get("reasoning", "")

    unit_suggestions = []
    weight_mode = get_weight_mode(order.get("goods_unit"))

    if not complete and order.get("goods_type") and order.get("goods_unit") is None:
        if next_q and ("وحدة" in next_q or "قياس" in next_q or "unit" in next_q.lower()):
            try:
                unit_suggestions = suggest_units(order["goods_type"])
            except Exception:
                unit_suggestions = []

    location_checks = await _enrich_locations(sid, order)

    resp = _build_response(sid, order, next_q, reasoning, complete,
                           unit_suggestions, weight_mode, location_checks)
    resp["transcribed_text"] = transcribed_text
    return JSONResponse(content=resp)


@router.post("/chat/action")
async def smart_chat_action(
    session_id: str = Form(...),
    selected_unit: Optional[str] = Form(None),
    selected_weight: Optional[str] = Form(None),
    selected_shipping: Optional[str] = Form(None),
    reset_unit: Optional[str] = Form(None),
    confirmed_location: Optional[str] = Form(None),
    location_field: Optional[str] = Form(None),
    notes_text: Optional[str] = Form(None),
    skip_notes: Optional[str] = Form(None),
):
    """معالجة الإجراءات المباشرة: اختيار وحدة، وزن، تأكيد موقع، ملاحظات."""
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="الجلسة غير موجودة أو انتهت")

    order = dict(sessions[session_id])

    if reset_unit:
        order["goods_unit"] = None
        order["goods_weight"] = None

    if selected_unit:
        order["goods_unit"] = selected_unit

    if selected_weight:
        order["goods_weight"] = selected_weight

    if selected_shipping:
        order["shipping_type"] = selected_shipping

    if confirmed_location and location_field in ("sender_location", "receiver_location"):
        order[location_field] = confirmed_location
        confirmed_locations.setdefault(session_id, set()).add(location_field)

    if skip_notes:
        order["notes"] = ""

    if notes_text is not None and notes_text.strip():
        order["notes"] = notes_text.strip()

    sessions[session_id] = order
    complete = _is_complete(order)

    # نسأل Gemini عن السؤال التالي فقط لو ما في action مباشر يكمل الطلب
    next_q = None
    reasoning = ""
    if not complete:
        try:
            result = _call_gemini_smart(order, "استمر")
            next_q = result.get("next_question")
            reasoning = result.get("reasoning", "")
            # تطبيق أي حقول أضافها Gemini
            for field, value in result.get("updated_fields", {}).items():
                if field in order and value is not None and order[field] is None:
                    order[field] = value
            sessions[session_id] = order
            complete = _is_complete(order)
            if complete:
                next_q = None
        except Exception:
            pass

    unit_suggestions = []
    weight_mode = get_weight_mode(order.get("goods_unit"))

    if not complete and order.get("goods_type") and order.get("goods_unit") is None:
        if next_q and ("وحدة" in next_q or "قياس" in next_q):
            try:
                unit_suggestions = suggest_units(order["goods_type"])
            except Exception:
                unit_suggestions = []

    location_checks = await _enrich_locations(session_id, order)

    return JSONResponse(content=_build_response(
        session_id, order, next_q, reasoning, complete,
        unit_suggestions, weight_mode, location_checks
    ))
