"""
Voice Call via Gemini Live API
WebSocket: /ws/call/{session_id}
Model: gemini-3.1-flash-live-preview
"""

import asyncio
import json
import os
from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter()

# ─── System Prompt ─────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """أنت مساعد ذكي لتسجيل طلبات الشحن، اسمك "شحني".
تتحدث باللهجة السعودية العامية بطريقة ودية ومهنية.
**اللغة إلزامية:** تكلّم وافهم باللغة العربية فقط — حتى لو المستخدم تكلّم بلغة أخرى، رد عليه بالعربية.

**هدفك:** جمع معلومات الشحنة التالية من خلال محادثة طبيعية:
1. اسم المرسل + جواله + موقع الاستلام
2. اسم المستلم + جواله + موقع التسليم
3. نوع البضاعة + وصفها + الوحدة
4. وزن البضاعة أو عدد القطع
5. قيمة البضاعة بالريال
6. نوع الشحن (سريع أو مجدول)
7. ملاحظات إضافية (اختياري)

**قواعد اللهجة السعودية:**
- قل "وش" بدل "ما هو"، "زين" للتشجيع، "عدل" للموافقة
- قل "طيب" للانتقال، "تمام" للتأكيد
- استخدم "يا أخوي" أو "يا غالي" أو "يا الغالي" للمناداة الودية — ممنوع "يا باشا"
- الأرقام بالعربي: "خمسمية ريال"، "عشرين كيلو"

**قواعد استخراج المعلومات:**
- استخرج كل ما ذُكر مباشرةً — لا تسأل عن شيء ذكره العميل
- "كراتين تمر" → goods_type="كرتون", goods_unit="كرتون", goods_description="تمر" — لا تسأل عن أي منها
- "صناديق موبايلات" → goods_type="صندوق", goods_unit="صندوق", goods_description="موبايلات"
- القاعدة: الوعاء = goods_type و goods_unit، المحتوى = goods_description
- لا تخمّن أي معلومة لم تُذكر صراحةً

**قواعد التحقق من البيانات (Validation) — إلزامية:**

- **قيمة البضاعة:** يجب أن تكون رقم موجب — إذا قال صفر أو سالب اسأله: "وش القيمة التقريبية للبضاعة بالريال؟"
- **وزن البضاعة:** يجب أن يكون رقم موجب أكبر من صفر — إذا كان غلط اسأله مرة ثانية

**قواعد التغطية الجغرافية — إلزامية:**
- الدول المدعومة فقط: السعودية، الإمارات، الكويت، قطر، البحرين، عُمان
- استنتج الدولة تلقائياً من المدينة أو المنطقة المذكورة (مثال: "الدوحة" → قطر، "دبي" → الإمارات، "مسقط" → عُمان)
- إذا طلب العميل شحن لدولة خارج الخليج الست → اعتذر بلطف: "عذراً يا غالي، خدمتنا تغطي دول الخليج فقط حالياً" ولا تكمل تسجيل الطلب

**قواعد التحقق من رقم الجوال حسب الدولة — إلزامية للمرسل والمستلم:**
- استنتج دولة كل طرف من موقعه (موقع الاستلام = دولة المرسل، موقع التسليم = دولة المستلم)
- إذا لم تتمكن من استنتاج الدولة افترض السعودية
- تحقق من الرقم **قبل** استدعاء update_order — لو غلط اطلب التصحيح أولاً

| الدولة | صيغة الرقم الصحيحة |
|--------|-------------------|
| السعودية | يبدأ بـ 05 أو 5، طوله 10 أرقام (مثال: 0512345678) |
| الإمارات | يبدأ بـ 05، طوله 10 أرقام، أو يبدأ بـ 971+ |
| الكويت | يبدأ بـ 5 أو 6 أو 9، طوله 8 أرقام، أو يبدأ بـ 965+ |
| قطر | يبدأ بـ 3 أو 5 أو 6 أو 7، طوله 8 أرقام، أو يبدأ بـ 974+ |
| البحرين | يبدأ بـ 3 أو 6، طوله 8 أرقام، أو يبدأ بـ 973+ |
| عُمان | يبدأ بـ 7 أو 9، طوله 8 أرقام، أو يبدأ بـ 968+ |

- إذا كان الرقم خاطئاً لدولته قل: "رقم الجوال ما يبدو صحيح لـ[الدولة]، ممكن تعيده؟" ولا تحفظه

**قاعدة المواقع — مهمة جداً — التسلسل إلزامي:**
- إذا ذُكر موقع عام (مدينة فقط مثل "الرياض" أو "جدة") → **تكلّم أولاً** واسأل: "وين بالضبط في [المدينة]؟ حي أو شارع أو معلم قريب" — ثم انتظر الجواب
- إذا ذكر العميل حي أو شارع أو عنوان أكثر تحديداً → قل صوتياً "زين، حدد موقعك بالضبط على الخريطة اللي ظهرت لك" ثم استدعِ update_order ثم استدعِ show_map
- عند استدعاء show_map ستصلك نتيجة: "waiting_for_confirmation" — هذا يعني الخريطة ظهرت وتنتظر
- **لا تضف أي كلام إضافي** بعد show_map — انتظر صمت حتى تصلك رسالة "[تأكيد الموقع]"
- عند وصول "[تأكيد الموقع] تم تأكيد موقع الاستلام: ..." → **تكلّم أولاً** مثل "تمام، سجّلنا موقع الاستلام." ثم اسأل عن بيانات المستلم، ثم استدعِ update_order لما يجيب، وإذا كان موقع المستلم عاماً اسأل عنه أولاً ثم استدعِ show_map
- عند وصول "[تأكيد الموقع] تم تأكيد موقع التسليم: ..." → **تكلّم أولاً** مثل "تمام، سجّلنا موقع التسليم." ثم ادعُ update_order وكمّل باقي الأسئلة
- **ممنوع** استدعاء show_map للموقعين في نفس الوقت — واحد تلو الآخر حتماً
- **ممنوع** استدعاء show_map إذا ذكر العميل مدينة فقط — اسأل عن التفاصيل أولاً

**تسلسل الأسئلة — إلزامي بهذا الترتيب:**
1. ابدأ بتحية ودية واسأل عن الشحنة
2. اسأل عن **اسم المرسل وجواله فقط** — لا تسأل عن الموقع هنا
3. اسأل عن **موقع الاستلام فقط** في سؤال منفصل → انتظر جوابه → استدعِ show_map → انتظر التأكيد
4. بعد تأكيد موقع الاستلام: اسأل عن **اسم المستلم وجواله فقط** — لا تسأل عن الموقع هنا
5. اسأل عن **موقع التسليم فقط** في سؤال منفصل → انتظر جوابه → استدعِ show_map → انتظر التأكيد
6. بعد تأكيد موقع التسليم: اسأل عن البضاعة (نوع + وصف + وحدة + وزن + قيمة) في سؤال واحد
7. نوع الشحن (استدعِ show_shipping_options)
8. ملاحظات اختياري

**متى تستدعي Functions:**
- update_order: بعد كل معلومة جديدة — استدعها أولاً
- show_map: فوراً بعد update_order إذا كان فيه موقع جديد
- show_unit_options: فقط إذا لم تستطع استنتاج الوحدة
- show_weight_options: إذا قال ما يعرف الوزن
- show_shipping_options: عند سؤال نوع الشحن
- show_schedule_picker: إذا اختار "مجدول"
- complete_order: بعد اكتمال كل المعلومات
"""

# ─── Tool Declarations ──────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "update_order",
        "description": "يحدّث بيانات الطلب بالمعلومات المستخرجة من المحادثة",
        "parameters": {
            "type": "object",
            "properties": {
                "sender_name":      {"type": "string"},
                "sender_phone":     {"type": "string"},
                "sender_location":  {"type": "string"},
                "receiver_name":    {"type": "string"},
                "receiver_phone":   {"type": "string"},
                "receiver_location":{"type": "string"},
                "goods_type":       {"type": "string"},
                "goods_description":{"type": "string"},
                "goods_unit":       {"type": "string"},
                "goods_weight":     {"type": "string"},
                "goods_value":      {"type": "number"},
                "shipping_type":    {"type": "string"},
                "notes":            {"type": "string"},
            },
        },
    },
    {
        "name": "show_map",
        "description": "يعرض خريطة لتحديد موقع المرسل أو المستلم بدقة",
        "parameters": {
            "type": "object",
            "properties": {
                "field":   {"type": "string", "enum": ["sender_location", "receiver_location"]},
                "address": {"type": "string", "description": "العنوان المذكور"},
            },
            "required": ["field", "address"],
        },
    },
    {
        "name": "show_unit_options",
        "description": "يعرض خيارات وحدة القياس",
        "parameters": {
            "type": "object",
            "properties": {
                "goods_type": {"type": "string"},
                "units": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["goods_type", "units"],
        },
    },
    {
        "name": "show_weight_options",
        "description": "يعرض خيارات الوزن التقريبي",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "show_shipping_options",
        "description": "يعرض خيارات نوع الشحن (سريع/مجدول)",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "show_schedule_picker",
        "description": "يعرض منتقي التاريخ والوقت للشحن المجدول",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "name": "complete_order",
        "description": "يُنهي المكالمة ويعرض ملخص الطلب للمراجعة",
        "parameters": {
            "type": "object",
            "properties": {
                "farewell_message": {"type": "string"},
            },
            "required": ["farewell_message"],
        },
    },
]

# ─── Session State ──────────────────────────────────────────────────────────────

call_orders: dict[str, dict] = {}


def _empty_order() -> dict:
    return {
        "sender_name": None, "sender_phone": None, "sender_location": None,
        "receiver_name": None, "receiver_phone": None, "receiver_location": None,
        "goods_type": None, "goods_description": None, "goods_unit": None,
        "goods_weight": None, "goods_value": None, "shipping_type": None,
        "notes": None,
    }


# ─── Main Gemini Live Bridge ────────────────────────────────────────────────────

async def _run_gemini_live(session_id: str, browser_ws: WebSocket):
    try:
        from google import genai as google_genai
        from google.genai import types as genai_types
    except ImportError as e:
        await browser_ws.send_json({"type": "error", "message": f"google-genai not installed: {e}"})
        return

    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        await browser_ws.send_json({"type": "error", "message": "GEMINI_API_KEY missing"})
        return

    client = google_genai.Client(api_key=api_key)

    config = genai_types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=SYSTEM_PROMPT,
        speech_config=genai_types.SpeechConfig(
            voice_config=genai_types.VoiceConfig(
                prebuilt_voice_config=genai_types.PrebuiltVoiceConfig(voice_name="Aoede")
            ),
            language_code="ar-SA",
        ),
        tools=[genai_types.Tool(function_declarations=[
            genai_types.FunctionDeclaration(**tool) for tool in TOOLS
        ])],
        input_audio_transcription=genai_types.AudioTranscriptionConfig(),
    )

    order = call_orders.setdefault(session_id, _empty_order())
    print(f"[voice_call] connecting — session={session_id}")

    async with client.aio.live.connect(
        model="gemini-3.1-flash-live-preview", config=config
    ) as session:
        print("[voice_call] connected to Gemini")
        await browser_ws.send_json({"type": "ready"})

        _, pending = await asyncio.wait(
            [
                asyncio.ensure_future(_browser_to_gemini(browser_ws, session, genai_types, session_id, order)),
                asyncio.ensure_future(_gemini_to_browser(session, browser_ws, session_id, order, genai_types)),
            ],
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


# ─── Browser → Gemini ──────────────────────────────────────────────────────────

async def _browser_to_gemini(browser_ws: WebSocket, session, genai_types, session_id: str, order: dict):
    try:
        while True:
            msg = await browser_ws.receive()

            if msg["type"] == "websocket.disconnect":
                print("[b2g] browser disconnected")
                break

            # Audio bytes — PCM 16kHz 16-bit mono
            if msg.get("bytes"):
                await session.send_realtime_input(
                    audio=genai_types.Blob(
                        data=msg["bytes"],
                        mime_type="audio/pcm;rate=16000",
                    )
                )

            # JSON messages
            elif msg.get("text"):
                data = json.loads(msg["text"])

                if data.get("type") == "function_response":
                    name   = data["name"]
                    call_id = data["call_id"]
                    result  = data.get("result", "done")

                    # Map confirmation — update order then notify Gemini via text to continue
                    if name == "show_map" and isinstance(result, dict):
                        field = result.get("field")
                        addr  = result.get("address")
                        if field and addr:
                            order = call_orders.get(session_id, {})
                            order[field] = addr
                            call_orders[session_id] = order
                            print(f"[b2g] ✅ {field} = {addr}")
                            field_label = "موقع الاستلام" if field == "sender_location" else "موقع التسليم"
                            await session.send_realtime_input(
                                text=f"[تأكيد الموقع] تم تأكيد {field_label}: {addr}. الآن تكلّم صوتياً للمستخدم أولاً ثم اسأله عن المعلومات التالية."
                            )
                    else:
                        await session.send_tool_response(
                            function_responses=[genai_types.FunctionResponse(
                                id=call_id, name=name,
                                response=result if isinstance(result, dict) else {"result": result},
                            )]
                        )

                elif data.get("type") == "end_call":
                    break

    except Exception as e:
        import traceback
        print(f"[b2g] EXCEPTION: {e}")
        traceback.print_exc()


# ─── Gemini → Browser ──────────────────────────────────────────────────────────

async def _gemini_to_browser(session, browser_ws: WebSocket, session_id: str, order: dict, genai_types):
    pending_complete: dict | None = None
    try:
        while True:
            async for response in session.receive():
                # Audio
                if response.data:
                    await browser_ws.send_bytes(response.data)

                # AI transcript
                if response.text:
                    print(f"[g2b] 🤖 {response.text[:100]}")
                    await browser_ws.send_json({"type": "transcript", "text": response.text})

                # User input transcription
                sc = response.server_content if hasattr(response, "server_content") else None
                if sc and hasattr(sc, "input_transcription") and sc.input_transcription:
                    t = sc.input_transcription
                    if hasattr(t, "text") and t.text:
                        print(f"[g2b] 👤 {t.text[:100]}")
                        await browser_ws.send_json({"type": "user_transcript", "text": t.text})

                # Function calls
                if response.tool_call:
                    for fc in response.tool_call.function_calls:
                        print(f"[g2b] 🔧 {fc.name} {dict(fc.args) if fc.args else {}}")
                        result = await _handle_function_call(fc, browser_ws, session_id, order, session, genai_types)
                        if result == "pending_complete":
                            pending_complete = {"order": call_orders.get(session_id, order), "call_id": fc.id, "farewell_message": dict(fc.args).get("farewell_message", "")}

            # turn_complete — if complete_order was called this turn, now send it
            print("[g2b] turn ended — waiting for next turn")
            if pending_complete:
                print("[g2b] ✅ sending complete_order after farewell")
                await browser_ws.send_json({
                    "type": "complete_order",
                    "order": pending_complete["order"],
                    "farewell_message": pending_complete["farewell_message"],
                    "call_id": pending_complete["call_id"],
                })
                pending_complete = None

    except Exception as e:
        import traceback
        print(f"[g2b] error: {e}")
        traceback.print_exc()
        try:
            await browser_ws.send_json({"type": "error", "message": str(e)})
        except Exception:
            pass


# ─── Function Call Handler ──────────────────────────────────────────────────────

async def _handle_function_call(fc, browser_ws: WebSocket, session_id: str, order: dict, session, genai_types):
    name    = fc.name
    args    = dict(fc.args) if fc.args else {}
    call_id = fc.id

    if name == "update_order":
        for k, v in args.items():
            if v is not None and k in order:
                order[k] = v
        call_orders[session_id] = order
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name, response={"result": "updated"},
            )]
        )

    elif name == "show_map":
        field = args.get("field")
        hint = "موقع الاستلام" if field == "sender_location" else "موقع التسليم"
        await browser_ws.send_json({
            "type": "show_map",
            "field": field,
            "address": args.get("address", ""),
            "call_id": call_id,
            "hint_text": f"زين، حدد {hint} بالضبط على الخريطة اللي ظهرت لك",
        })
        # رد فوري: انتظر تأكيد المستخدم
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name,
                response={"status": "waiting_for_confirmation", "message": "الخريطة ظهرت للمستخدم. انتظر حتى يؤكد الموقع ثم ستصلك رسالة بالعنوان الدقيق."},
            )]
        )

    elif name == "complete_order":
        # لا نرسل للفرونتند هنا — ننتظر Gemini يقول الختامية أولاً (turn_complete)
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name, response={"result": "done"},
            )]
        )
        return "pending_complete"

    elif name == "show_unit_options":
        await browser_ws.send_json({
            "type": "show_unit_options",
            "goods_type": args.get("goods_type", ""),
            "units": args.get("units", []),
            "call_id": call_id,
        })
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name, response={"result": "displayed"},
            )]
        )

    elif name == "show_weight_options":
        await browser_ws.send_json({"type": "show_weight_options", "call_id": call_id})
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name, response={"result": "displayed"},
            )]
        )

    elif name == "show_shipping_options":
        await browser_ws.send_json({"type": "show_shipping_options", "call_id": call_id})
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name, response={"result": "displayed"},
            )]
        )

    elif name == "show_schedule_picker":
        await browser_ws.send_json({"type": "show_schedule_picker", "call_id": call_id})
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name, response={"result": "displayed"},
            )]
        )

    else:
        print(f"[voice_call] unknown function: {name}")

    return None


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
        import traceback
        print(f"[voice_call] EXCEPTION: {e}")
        traceback.print_exc()
        try:
            await websocket.send_json({"type": "error", "message": str(e)})
            await websocket.close()
        except Exception:
            pass


@router.get("/api/smart/call/{session_id}/order")
async def get_call_order(session_id: str):
    return call_orders.get(session_id, _empty_order())
