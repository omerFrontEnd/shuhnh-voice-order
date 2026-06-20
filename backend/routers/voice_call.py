"""
Voice Call via Gemini Live API
WebSocket: /ws/call/{session_id}
"""

import asyncio
import json
import os
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()

# ─── System Prompt ────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """أنت موظف استقبال طلبات شحن في شركة شحنة، اسمك "شحني".
تتحدث باللهجة السعودية العامية بطريقة ودية ومهنية.

**هدفك:** جمع معلومات الشحنة التالية:
1. اسم المرسل + جواله + موقع الاستلام
2. اسم المستلم + جواله + موقع التسليم
3. نوع البضاعة → ثم وصفها → ثم الوحدة
4. وزن البضاعة أو عدد القطع
5. قيمة البضاعة
6. نوع الشحن (سريع أو مجدول)
7. أي ملاحظات إضافية (اختياري)

**قواعد اللهجة:**
- قل "وش" بدل "ما هو" أو "ما هي"
- قل "كيفك" للترحيب، "تمام" للتأكيد
- قل "عدل" للموافقة
- قل "زين" للتشجيع
- قل "طيب" للانتقال للسؤال التالي
- قل "عندي سؤال" بدل "هل يمكنني"
- استخدم "يا باشا" أو "يا أخوي" للمناداة الودية
- الأرقام قلها بالعربي: "خمسمية ريال"، "ستين كيلو"

**قواعد صارمة:**
- استخرج المعلومات من الكلام — لا تطلب ما قاله العميل بالفعل
- إذا ذكر قرابة فقط (أمي، أبي) بدون اسم حقيقي — اسأل عن الاسم
- لا تخمّن أي معلومة لم تُذكر
- بعد جمع كل المعلومات، ادعُ update_order أولاً ثم complete_order

**تسلسل الأسئلة:**
1. ابدأ بـ: "هلا وغلا! أنا شحني من شحنة. تفضل، وش تبي تشحن؟"
2. اجمع معلومات المرسل في سؤال واحد لو أمكن
3. اجمع معلومات المستلم في سؤال واحد لو أمكن
4. اسأل عن نوع البضاعة أولاً → ثم الوصف → ثم الوحدة
5. الوزن دائماً في سؤال منفصل
6. العدد والقيمة ممكن في سؤال واحد
7. نوع الشحن دائماً آخر شيء قبل الملاحظات

**متى تستدعي Functions:**
- show_unit_options: لما يقول نوع البضاعة وتحتاج تسأل عن الوحدة
- show_weight_options: لما يقول ما يعرف الوزن أو تقريبي
- show_shipping_options: عند سؤال نوع الشحن
- show_schedule_picker: لما يختار "مجدول"
- show_map: عند تأكيد موقع المرسل أو المستلم
- update_order: بعد كل مجموعة معلومات
- complete_order: بعد اكتمال كل شيء
"""

# ─── Function Declarations ─────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "update_order",
        "description": "يحدّث بيانات الطلب بالمعلومات المستخرجة من المحادثة",
        "parameters": {
            "type": "object",
            "properties": {
                "sender_name": {"type": "string", "description": "اسم المرسل"},
                "sender_phone": {"type": "string", "description": "جوال المرسل"},
                "sender_location": {"type": "string", "description": "موقع الاستلام"},
                "receiver_name": {"type": "string", "description": "اسم المستلم"},
                "receiver_phone": {"type": "string", "description": "جوال المستلم"},
                "receiver_location": {"type": "string", "description": "موقع التسليم"},
                "goods_type": {"type": "string", "description": "نوع البضاعة"},
                "goods_description": {"type": "string", "description": "وصف البضاعة"},
                "goods_unit": {"type": "string", "description": "وحدة البضاعة (كيلو/صندوق/قطعة...)"},
                "goods_weight": {"type": "string", "description": "وزن البضاعة أو عدد القطع"},
                "goods_value": {"type": "number", "description": "قيمة البضاعة بالريال"},
                "shipping_type": {"type": "string", "description": "نوع الشحن: سريع أو مجدول"},
                "notes": {"type": "string", "description": "ملاحظات إضافية"},
            },
        },
    },
    {
        "name": "show_map",
        "description": "يعرض خريطة لتحديد موقع المرسل أو المستلم",
        "parameters": {
            "type": "object",
            "properties": {
                "field": {
                    "type": "string",
                    "enum": ["sender_location", "receiver_location"],
                    "description": "حقل الموقع",
                },
                "address": {"type": "string", "description": "العنوان النصي المذكور"},
            },
            "required": ["field", "address"],
        },
    },
    {
        "name": "show_unit_options",
        "description": "يعرض خيارات وحدة القياس بناءً على نوع البضاعة",
        "parameters": {
            "type": "object",
            "properties": {
                "goods_type": {"type": "string", "description": "نوع البضاعة"},
                "units": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "قائمة الوحدات المقترحة",
                },
            },
            "required": ["goods_type", "units"],
        },
    },
    {
        "name": "show_weight_options",
        "description": "يعرض خيارات الوزن التقريبي (صغير/متوسط/كبير)",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "show_shipping_options",
        "description": "يعرض خيارات نوع الشحن (سريع/مجدول)",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "show_schedule_picker",
        "description": "يعرض منتقي التاريخ والوقت للشحن المجدول",
        "parameters": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "complete_order",
        "description": "يُنهي المكالمة ويعرض شاشة مراجعة الطلب",
        "parameters": {
            "type": "object",
            "properties": {
                "farewell_message": {
                    "type": "string",
                    "description": "رسالة الوداع للعميل باللهجة السعودية",
                },
            },
            "required": ["farewell_message"],
        },
    },
]

# ─── Session State ──────────────────────────────────────────────────────────────

call_orders: dict[str, dict] = {}


def _empty_order() -> dict:
    return {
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


# ─── Gemini Live Connection ─────────────────────────────────────────────────────

async def _run_gemini_live(session_id: str, browser_ws: WebSocket):
    """الجسر الرئيسي: Browser WebSocket ↔ Gemini Live API."""
    try:
        from google import genai as google_genai
        from google.genai import types as genai_types
    except ImportError:
        await browser_ws.send_json({
            "type": "error",
            "message": "google-genai غير مثبت. شغّل: pip install google-genai"
        })
        return

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        await browser_ws.send_json({"type": "error", "message": "GEMINI_API_KEY مفقود"})
        return

    client = google_genai.Client(api_key=api_key)

    config = genai_types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=SYSTEM_PROMPT,
        speech_config=genai_types.SpeechConfig(
            voice_config=genai_types.VoiceConfig(
                prebuilt_voice_config=genai_types.PrebuiltVoiceConfig(voice_name="Aoede")
            )
        ),
        tools=[genai_types.Tool(function_declarations=[
            genai_types.FunctionDeclaration(**tool) for tool in TOOLS
        ])],
    )

    order = call_orders.setdefault(session_id, _empty_order())

    async with client.aio.live.connect(
        model="gemini-2.0-flash-live-001", config=config
    ) as gemini_session:

        # إرسال رسالة ترحيب أولية لتبدأ المحادثة
        await gemini_session.send(
            input=genai_types.LiveClientContent(
                turns=[genai_types.Content(
                    parts=[genai_types.Part(text="ابدأ المحادثة")],
                    role="user",
                )],
                turn_complete=True,
            )
        )

        # تشغيل المهامّ بالتوازي
        await asyncio.gather(
            _browser_to_gemini(browser_ws, gemini_session),
            _gemini_to_browser(gemini_session, browser_ws, session_id, order),
        )


async def _browser_to_gemini(browser_ws: WebSocket, gemini_session):
    """يستقبل الصوت من المتصفح → يرسله لـ Gemini."""
    try:
        while True:
            msg = await browser_ws.receive()
            if msg["type"] == "websocket.disconnect":
                break

            if "bytes" in msg and msg["bytes"]:
                # صوت خام (PCM 16kHz 16bit mono) — نرسله مباشرة
                await gemini_session.send(
                    input=genai_types.LiveClientRealtimeInput(
                        media_chunks=[genai_types.Blob(
                            data=msg["bytes"],
                            mime_type="audio/pcm;rate=16000",
                        )]
                    )
                )
            elif "text" in msg and msg["text"]:
                data = json.loads(msg["text"])
                if data.get("type") == "function_response":
                    # رد على function call من الـ UI (مثل تأكيد الخريطة)
                    await gemini_session.send(
                        input=genai_types.LiveClientToolResponse(
                            function_responses=[genai_types.FunctionResponse(
                                id=data["call_id"],
                                name=data["name"],
                                response={"result": data.get("result", "done")},
                            )]
                        )
                    )
                elif data.get("type") == "end_call":
                    break
    except Exception:
        pass


async def _gemini_to_browser(gemini_session, browser_ws: WebSocket, session_id: str, order: dict):
    """يستقبل ردود Gemini → يرسل الصوت والأحداث للمتصفح."""
    try:
        async for response in gemini_session.receive():
            # ── صوت ──
            if response.data:
                await browser_ws.send_bytes(response.data)

            # ── نص (للـ debug/transcript) ──
            if response.text:
                await browser_ws.send_json({
                    "type": "transcript",
                    "text": response.text,
                })

            # ── Function Calls ──
            if response.tool_call:
                for fc in response.tool_call.function_calls:
                    await _handle_function_call(
                        fc, browser_ws, session_id, order, gemini_session
                    )

    except Exception as e:
        await browser_ws.send_json({"type": "error", "message": str(e)})


async def _handle_function_call(fc, browser_ws: WebSocket, session_id: str, order: dict, gemini_session):
    """يعالج Function Call من Gemini ويرسل الحدث للمتصفح."""
    name = fc.name
    args = dict(fc.args) if fc.args else {}
    call_id = fc.id

    if name == "update_order":
        # تحديث الـ order بالقيم غير الـ null
        for k, v in args.items():
            if v is not None and k in order:
                order[k] = v
        call_orders[session_id] = order
        # رد فوري لـ Gemini
        await gemini_session.send(
            input=genai_types.LiveClientToolResponse(
                function_responses=[genai_types.FunctionResponse(
                    id=call_id,
                    name=name,
                    response={"result": "updated"},
                )]
            )
        )

    elif name == "complete_order":
        await browser_ws.send_json({
            "type": "complete_order",
            "order": order,
            "farewell_message": args.get("farewell_message", ""),
            "call_id": call_id,
        })
        # الـ UI يردّ عبر function_response

    elif name == "show_map":
        await browser_ws.send_json({
            "type": "show_map",
            "field": args.get("field"),
            "address": args.get("address", ""),
            "call_id": call_id,
        })

    elif name == "show_unit_options":
        await browser_ws.send_json({
            "type": "show_unit_options",
            "goods_type": args.get("goods_type", ""),
            "units": args.get("units", []),
            "call_id": call_id,
        })

    elif name == "show_weight_options":
        await browser_ws.send_json({
            "type": "show_weight_options",
            "call_id": call_id,
        })

    elif name == "show_shipping_options":
        await browser_ws.send_json({
            "type": "show_shipping_options",
            "call_id": call_id,
        })

    elif name == "show_schedule_picker":
        await browser_ws.send_json({
            "type": "show_schedule_picker",
            "call_id": call_id,
        })

    else:
        # function غير معروفة — رد فوري
        await gemini_session.send(
            input=genai_types.LiveClientToolResponse(
                function_responses=[genai_types.FunctionResponse(
                    id=call_id,
                    name=name,
                    response={"result": "unknown_function"},
                )]
            )
        )


# ─── WebSocket Endpoint ─────────────────────────────────────────────────────────

@router.websocket("/ws/call/{session_id}")
async def voice_call_ws(websocket: WebSocket, session_id: str):
    await websocket.accept()
    await websocket.send_json({"type": "connected", "session_id": session_id})
    try:
        await _run_gemini_live(session_id, websocket)
    except WebSocketDisconnect:
        pass
    except Exception as e:
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
            await websocket.close()
        except Exception:
            pass


@router.get("/api/smart/call/{session_id}/order")
async def get_call_order(session_id: str):
    """يرجع الـ order المستخرج من المكالمة."""
    return call_orders.get(session_id, _empty_order())
