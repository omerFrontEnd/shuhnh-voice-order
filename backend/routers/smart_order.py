import uuid
import json
import os
import google.generativeai as genai
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from typing import Optional
from services.gemini import suggest_units, extract_order_from_audio, extract_answer_from_audio, TRANSCRIBE_PROMPT, normalize_phone, phone_status


def _apply_updates(order: dict, updated_fields: dict) -> None:
    """يطبّق الحقول المحدَّثة على الطلب، مع تطبيع أرقام الجوال (دارجة/مختلطة → أرقام)."""
    for field, value in updated_fields.items():
        if field not in order or value is None:
            continue
        if field in ("sender_phone", "receiver_phone"):
            value = normalize_phone(value)
        order[field] = value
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
    "invoice_name_type": None,   # اسم الفاتورة: "شخصي" أو "شركة"
    "goods_type": None,
    "goods_description": None,
    "goods_unit": None,
    "goods_weight": None,
    "goods_value": None,
    "vehicle_type": None,        # نوع المركبة المناسبة
    "vehicle_count": None,       # عدد المركبات المطلوبة
    "round_trip": None,          # "ذهاب فقط" أو "ذهاب وعودة"
    "recurring": None,           # "لمرة واحدة" أو "يومية/متكررة"
    "port_permit": None,         # عند الموانئ: من يتحمّل الترخيص/الفسح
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
    "invoice_name_type": "اسم الفاتورة (شخصي/شركة)",
    "goods_type": "نوع البضاعة",
    "goods_description": "وصف البضاعة",
    "goods_unit": "وحدة البضاعة",
    "goods_weight": "وزن البضاعة",
    "goods_value": "قيمة البضاعة",
    "vehicle_type": "نوع المركبة",
    "vehicle_count": "عدد المركبات",
    "round_trip": "ذهاب/عودة",
    "recurring": "التكرار",
    "port_permit": "الترخيص (ميناء)",
    "shipping_type": "نوع الشحن",
    "notes": "ملاحظات",
}

MANDATORY_FIELDS = [
    "sender_name", "sender_phone", "sender_location",
    "receiver_name", "receiver_phone", "receiver_location",
    "goods_type", "goods_description", "goods_unit", "goods_weight", "goods_value",
    "vehicle_type", "vehicle_count", "round_trip",
    "shipping_type",
]

# سعات المركبات التقريبية (طن) — لكشف تجاوز الحمولة واقتراح التقسيم/المركبة المناسبة
VEHICLE_CAPACITY = {
    "دباب": 0.5, "دينا": 3.5, "نص نقل": 5, "لوري": 8,
    "شاحنة": 25, "تريلا": 25, "قلاب": 25, "سطحة": 10,
    "ثلاجة": 20, "براد": 20, "صهريج": 30, "جوانب": 25,
}
MAX_TRUCK_TON = 45  # الحد الأقصى لحمولة رحلة واحدة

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


SMART_PROMPT_TEMPLATE = """أنت مساعد ذكي لتسجيل طلبات الشحن. تتحدث **بالعربية الفصحى** بأسلوب مهذّب وواضح ومختصر.

لديك الحقول التالية (null = غير معروف):
{current_order}

رسالة العميل الجديدة: "{message}"

مهمتك:
1. استخرج فقط ما ذُكر صراحةً — لا تخمين أبداً — وحدّث الحقول المناسبة.
2. اطرح **سؤالاً واحداً فقط** في كل مرة (جملة واحدة مختصرة بالفصحى) عن أهم حقل ناقص، ولا تجمع عدة أسئلة معاً حتى يركّز العميل ولا تفوت التفاصيل.
3. **لا تكرّر** سؤالاً عن حقل قيمته ليست null.

الحقول الإلزامية (يجب أن تكتمل جميعها قبل الإنهاء):
sender_name, sender_phone, sender_location, receiver_name, receiver_phone, receiver_location,
goods_type, goods_description, goods_unit, goods_weight, goods_value,
vehicle_type, vehicle_count, round_trip, shipping_type
(notes و invoice_name_type و recurring و port_permit اختيارية لا تمنع الإكمال.)

■ قواعد التحقق من رقم الجوال (إلزامية جداً):
- الأرقام قد تُنطق بالدارجة أو مختلطة (مثل «صفر تسعة خمسة») — حوّلها لخانات أرقام متصلة.
- الرقم السعودي **يجب أن يكون 10 خانات ويبدأ بـ 05 بالضبط** (الخليجي 8 خانات محلية).
- إذا كان الرقم أقل أو أكثر من الطول المطلوب → اعتبره **ناقصاً** واطلب إعادته كاملاً بلُطف: «يبدو أن الرقم غير مكتمل، فضلاً زوّدني برقم الجوال كاملاً (10 أرقام)».
- إذا كان **وهمياً** (مثل 0500000000 أو أرقام متكررة) → لا تقبله واطلب رقماً صحيحاً.
- **لا تعتبر الرقم مكتملاً** إلا إذا استوفى الطول والصيغة.

■ الأسماء:
- يجب أن تكون أسماء حقيقية — صفة القرابة وحدها (أبي، أمي، أخي…) = null.
- عند أخذ اسم المرسل اسأل أيضاً: **هل الاسم للفاتورة شخصي أم باسم شركة؟** واحفظه في invoice_name_type (تُبنى عليه الفاتورة الضريبية).
- إذا كان المرسل هو المستلم نفسه (قال «أنا المستلم» أو أعطى نفس الاسم/الرقم) → استخدم البيانات نفسها للطرفين ولا تكرّر السؤال.

■ تفاصيل البضاعة (لا تكتفِ بإعادة الوصف):
- اسأل عن تفاصيل تناسب نوع البضاعة: الوزن الفعلي، وهل هي **مكيسة/معبأة/سائبة**، وأي خصوصية (تبريد، هشاشة، خطرة) — بما يضمن عدم إغفال تفصيل مهم.

■ المركبة والوزن (مهم):
- vehicle_type: **اقترح المركبة المناسبة** لنوع البضاعة ووزنها ثم أكّدها مع العميل.
- توافق المركبة مع البضاعة: إذا كانت المركبة لا تناسب نوع البضاعة (مثل علف حيوانات في مركبة ثلاجة/براد) → **نبّه العميل** واقترح المناسب.
- إذا تجاوز الوزن حمولة المركبة (أو تجاوز 45 طن للرحلة الواحدة) → نبّه العميل واقترح **توزيعها على أكثر من مركبة**، واسأل موافقته، واضبط vehicle_count تبعاً لذلك.
- vehicle_count: اسأل صراحةً **كم عدد المركبات المطلوبة؟**
- round_trip: اسأل **هل الشحنة ذهاب فقط أم ذهاب وعودة؟**
- recurring: اسأل **هل هي حمولة لمرة واحدة أم يومية/متكررة؟**

■ المواقع والموانئ والتصاريح:
- إذا كان موقع الاستلام أو التسليم **داخل ميناء** → اسأل فوراً: **من يتحمّل الترخيص/الفسح — العميل أم طالب الخدمة؟** ونبّه إلى احتمال **رسوم تأخير** داخل الميناء، واحفظ الإجابة في port_permit.
- إذا كان الشحن **دولياً (بين دولتين)** → نبّه إلى متطلبات التصاريح والتخليص الجمركي.
- إذا ذُكر موقع عام (مدينة فقط) اطلب تحديداً أدق (حي/شارع/معلم).

■ وحدة ووزن البضاعة:
- استنبط goods_unit من الكلام إن أمكن (كراتين تمر → كرتون)، وإلا اسأل عنها وحدها.
- إذا كانت الوحدة وزنية اسأل الوزن، وإذا عددية اسأل العدد ثم الوزن الإجمالي بالكيلو.
- إذا ذكر وحدة غير صالحة للوزن (لتر/متر/سم) صحّح واطلب الوزن بالكيلو.

■ نوع الشحن (shipping_type): يُسأل **آخر الأسئلة**. وضّح الخيارين بجلاء:
«**سريع** (في أقرب وقت)» أو «**مجدول** (بموعد محدد تختاره)».

■ الإكمال:
- **لا تُرجع complete=true إطلاقاً ما لم تكتمل كل الحقول الإلزامية بقيم صحيحة** (بما فيها صحة أرقام الجوال، ونوع/عدد المركبات، وذهاب/عودة). إن نقص أي شيء اطلبه أولاً.
- عند اكتمال كل شيء أرجع complete=true و next_question=null.

تعليمات JSON:
- updated_fields: الحقول التي تغيّرت فعلياً فقط.
- next_question: السؤال التالي بالفصحى أو null عند الاكتمال.
- reasoning: سبب اختيار هذا السؤال (جملة واحدة).
- complete: true أو false.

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
    return genai.GenerativeModel(os.getenv("TEXT_MODEL", "gemini-3.8-flash"))


def _parse_json(raw: str) -> dict:
    raw = raw.strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        raw = parts[1]
        if raw.startswith("json"):
            raw = raw[4:]
    return json.loads(raw.strip())


def _is_complete(order: dict) -> bool:
    if not all(order.get(f) is not None for f in MANDATORY_FIELDS):
        return False
    # لا يكتمل الطلب إلا بأرقام جوال صحيحة (10 خانات سعودي / غير وهمية)
    if phone_status(order.get("sender_phone")) != "ok":
        return False
    if phone_status(order.get("receiver_phone")) != "ok":
        return False
    return True


def _phone_fix_question(order: dict) -> str | None:
    """يعيد سؤال تصحيح إذا كان رقم جوال موجوداً لكنه غير صحيح (ناقص/وهمي)."""
    for field, who in (("sender_phone", "المرسِل"), ("receiver_phone", "المستلِم")):
        val = order.get(field)
        if not val:
            continue
        st = phone_status(val)
        if st == "fake":
            return f"يبدو أن رقم جوال {who} غير صحيح، فضلاً زوّدني برقم صحيح مكوّن من 10 أرقام يبدأ بـ 05."
        if st != "ok":
            return f"يبدو أن رقم جوال {who} غير مكتمل، فضلاً زوّدني برقم الجوال كاملاً (10 أرقام يبدأ بـ 05)."
    return None


# إعداد أسرع وأثبت: مخرجات JSON مباشرة + حرارة منخفضة (يقلّل الجولات ويسرّع التحليل)
SMART_GEN_CONFIG = {"response_mime_type": "application/json", "temperature": 0.3, "max_output_tokens": 4096}


def _call_gemini_smart(order: dict, message: str) -> dict:
    model = _get_model()
    order_json = json.dumps(order, ensure_ascii=False, indent=2)
    prompt = SMART_PROMPT_TEMPLATE.format(
        current_order=order_json,
        message=message,
    )
    response = model.generate_content(prompt, generation_config=SMART_GEN_CONFIG)
    return _parse_json(response.text)


def _call_gemini_smart_audio(order: dict, audio_bytes: bytes, mime_type: str) -> tuple[str, dict]:
    """مكالمة واحدة للصوت: تفريغ + استخراج ذكي معاً (بدل مكالمتين) — أسرع للمستخدم.
    يعيد (transcribed_text, result)."""
    model = _get_model()
    order_json = json.dumps(order, ensure_ascii=False, indent=2)
    prompt = SMART_PROMPT_TEMPLATE.format(
        current_order=order_json,
        message="(المُدخل مقطع صوتي مرفق — فرّغه نصاً حرفياً واعتبره رسالة العميل)",
    ) + '\n\nأضف أيضاً المفتاح "transcribed_text" في الـ JSON يحوي التفريغ الحرفي للصوت.'
    audio_part = {"mime_type": mime_type, "data": audio_bytes}
    response = model.generate_content([prompt, audio_part], generation_config=SMART_GEN_CONFIG)
    result = _parse_json(response.text)
    return (result.get("transcribed_text") or "").strip(), result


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
    _apply_updates(order, updated_fields)

    complete = _is_complete(order)
    sessions[session_id] = order

    next_q = result.get("next_question") if not complete else None
    _fixq = _phone_fix_question(order)
    if _fixq:
        next_q, complete = _fixq, False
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

    if session_id and session_id in sessions:
        order = dict(sessions[session_id])
        sid = session_id
    else:
        sid = str(uuid.uuid4())
        order = dict(EMPTY_ORDER)
        confirmed_locations[sid] = set()

    # مكالمة واحدة: تفريغ + استخراج معاً (أسرع). عند الفشل نرجع للمسار المزدوج.
    try:
        transcribed_text, result = _call_gemini_smart_audio(order, audio_bytes, mime_type)
    except Exception:
        try:
            model = _get_model()
            audio_part = {"mime_type": mime_type, "data": audio_bytes}
            transcribed_text = model.generate_content([TRANSCRIBE_PROMPT, audio_part]).text.strip()
            result = _call_gemini_smart(order, transcribed_text)
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail="تعذّر معالجة الصوت. حاول مرة أخرى أو اكتب طلبك."
            ) from e

    updated_fields = result.get("updated_fields", {})
    _apply_updates(order, updated_fields)

    complete = _is_complete(order)
    sessions[sid] = order

    next_q = result.get("next_question") if not complete else None
    _fixq = _phone_fix_question(order)
    if _fixq:
        next_q, complete = _fixq, False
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
                    if field in ("sender_phone", "receiver_phone"):
                        value = normalize_phone(value)
                    order[field] = value
            sessions[session_id] = order
            complete = _is_complete(order)
            if complete:
                next_q = None
        except Exception:
            pass

    _fixq = _phone_fix_question(order)
    if _fixq:
        next_q, complete = _fixq, False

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
