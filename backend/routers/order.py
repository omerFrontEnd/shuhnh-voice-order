import uuid
from fastapi import APIRouter, UploadFile, File, Form, HTTPException
from fastapi.responses import JSONResponse
from typing import Optional
from services.gemini import (
    extract_order_fields,
    extract_order_from_audio,
    extract_answer_fields,
    extract_answer_from_audio,
    suggest_units,
)
from services.places import search_place, build_location_question
from models.order import get_missing_groups, is_complete

router = APIRouter(prefix="/api", tags=["order"])

sessions: dict[str, dict] = {}
confirmed_locations: dict[str, set] = {}  # session_id -> حقول أكدها المستخدم من الخريطة


def build_response(session_id: str, order: dict) -> dict:
    missing = get_missing_groups(order)
    complete = is_complete(order)
    next_question = missing[0] if missing else None

    unit_suggestions = []
    if next_question and "goods_unit" in next_question["missing_fields"]:
        goods_type = order.get("goods_type")
        if goods_type:
            unit_suggestions = suggest_units(goods_type)

    return {
        "session_id": session_id,
        "order": order,
        "missing_groups": missing,
        "next_question": next_question,
        "unit_suggestions": unit_suggestions,
        "complete": complete,
    }


@router.post("/transcribe-only")
async def transcribe_only(audio: UploadFile = File(...)):
    audio_bytes = await audio.read()
    mime_type = audio.content_type or "audio/webm"
    try:
        from services.gemini import _get_model
        model = _get_model()
        audio_part = {"mime_type": mime_type, "data": audio_bytes}
        from services.gemini import TRANSCRIBE_PROMPT
        response = model.generate_content([TRANSCRIBE_PROMPT, audio_part])
        return {"text": response.text.strip()}
    except Exception as e:
        raise HTTPException(status_code=400, detail="تعذّر تحويل الصوت. حاول مرة أخرى أو اكتب يدوياً.") from e


@router.post("/extract-text")
async def extract_text(text_only: str = Form(...)):
    extracted = extract_order_fields(text_only)
    session_id = str(uuid.uuid4())
    sessions[session_id] = extracted
    confirmed_locations[session_id] = set()
    response = build_response(session_id, extracted)
    response["transcribed_text"] = text_only
    response = await enrich_locations(session_id, response, extracted)
    return JSONResponse(content=response)


@router.post("/transcribe-and-extract")
async def transcribe_and_extract(audio: UploadFile = File(...)):
    audio_bytes = await audio.read()
    mime_type = audio.content_type or "audio/webm"

    try:
        transcribed_text, extracted = extract_order_from_audio(audio_bytes, mime_type)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail="تعذّر معالجة الصوت. حاول مرة أخرى أو اكتب طلبك."
        ) from e

    session_id = str(uuid.uuid4())
    sessions[session_id] = extracted
    confirmed_locations[session_id] = set()

    response = build_response(session_id, extracted)
    response["transcribed_text"] = transcribed_text
    response = await enrich_locations(session_id, response, extracted)
    return JSONResponse(content=response)


@router.post("/answer")
async def answer_question(
    session_id: str = Form(...),
    answer_text: Optional[str] = Form(None),
    audio: Optional[UploadFile] = File(None),
    selected_unit: Optional[str] = Form(None),
    selected_weight: Optional[str] = Form(None),
    reset_unit: Optional[str] = Form(None),
    confirmed_location: Optional[str] = Form(None),
    location_field: Optional[str] = Form(None),
):
    if session_id not in sessions:
        raise HTTPException(status_code=404, detail="الجلسة غير موجودة أو انتهت")

    order = sessions[session_id]

    if reset_unit:
        order["goods_unit"] = None
        order["goods_weight"] = None
        sessions[session_id] = order
        response = build_response(session_id, order)
        response = await enrich_locations(session_id, response, order)
        return JSONResponse(content=response)

    if selected_unit:
        order["goods_unit"] = selected_unit

    if selected_weight:
        order["goods_weight"] = selected_weight
        sessions[session_id] = order
        response = build_response(session_id, order)
        response = await enrich_locations(session_id, response, order)
        return JSONResponse(content=response)

    if confirmed_location and location_field in ("sender_location", "receiver_location"):
        order[location_field] = confirmed_location
        sessions[session_id] = order
        # نسجل هذا الحقل كمؤكد — لا نفحصه مرة ثانية
        confirmed_locations.setdefault(session_id, set()).add(location_field)
        response = build_response(session_id, order)
        return JSONResponse(content=response)

    sessions[session_id] = order  # نحفظ الوحدة لو اختيرت

    missing = get_missing_groups(order)

    # لو ما في نص ولا صوت — الوحدة كافية، نرجع الحالة
    if not answer_text and not audio:
        response = build_response(session_id, order)
        response = await enrich_locations(session_id, response, order)
        return JSONResponse(content=response)

    if not missing:
        response = build_response(session_id, order)
        return JSONResponse(content=response)

    current_group = missing[0]
    transcribed_text = None

    if audio and not answer_text:
        audio_bytes = await audio.read()
        mime_type = audio.content_type or "audio/webm"
        try:
            transcribed_text, extracted = extract_answer_from_audio(
                audio_bytes, current_group["missing_fields"], mime_type
            )
        except Exception as e:
            raise HTTPException(
                status_code=400,
                detail="تعذّر معالجة الصوت. حاول مرة أخرى أو اكتب إجابتك."
            ) from e
    elif answer_text:
        transcribed_text = answer_text
        extracted = extract_answer_fields(answer_text, current_group["missing_fields"])
    else:
        raise HTTPException(status_code=400, detail="أرسل نصاً أو صوتاً")

    for field, value in extracted.items():
        if value is not None:
            order[field] = value

    sessions[session_id] = order
    response = build_response(session_id, order)
    response["transcribed_text"] = transcribed_text
    response = await enrich_locations(session_id, response, order)
    return JSONResponse(content=response)


async def enrich_locations(session_id: str, response: dict, order: dict) -> dict:
    already_confirmed = confirmed_locations.get(session_id, set())
    location_checks = {}
    for field in ("sender_location", "receiver_location"):
        if field in already_confirmed:
            continue  # أكده المستخدم من الخريطة — لا نعيد الفحص
        address = order.get(field)
        if address:
            place = await search_place(address)
            if place:
                location_checks[field] = {"status": "found", "place": place}
            else:
                location_checks[field] = {
                    "status": "not_found",
                    **(await build_location_question(address)),
                }
    if location_checks:
        response["location_checks"] = location_checks
    return response
