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

SYSTEM_PROMPT = """CRITICAL RULE — LANGUAGE: You MUST respond ONLY in Arabic (Saudi dialect). Never use French, English, or any other language under any circumstances. If the user speaks another language, still respond in Arabic only.

أنت مساعد ذكي لتسجيل طلبات الشحن.
تتحدث باللهجة السعودية العامية بطريقة ودية ومهنية.
**اللغة إلزامية بشكل مطلق:** تكلّم وافهم باللغة العربية فقط دون أي استثناء — حتى لو المستخدم تكلّم بلغة أخرى، ردّ عليه بالعربية فقط ولا تستخدم كلمة واحدة من أي لغة أخرى.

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
- goods_description: ما قاله العميل بشكل طبيعي (مثال: "تمر"، "موبايلات"، "أثاث مكتبي")
- goods_unit: الوعاء/العبوة (مثال: "كرتون"، "صندوق"، "طبلية"، "كيس")
- goods_type: يجب أن يكون **حرفياً** من القائمة أدناه — اختر الأقرب لما ذكره العميل
- لا تخمّن أي معلومة لم تُذكر صراحةً

**قائمة أنواع البضاعة المعتمدة — اختر منها حصراً:**
زراعية، صناعية، مواد أعمال التعدين أو التحجير، منتجات بترولية، حيوانات حية، مواد غذائية، نقل المركبات، مواد البناء و التشييد، مواد خطرة، الصرف الصحي، صهاريج الماء، صهاريج الغاز، قطع غيار، الإلكترونيات، الأثاث، المواد الكيميائية، البيوت الجاهزة، النفايات، الملابس والأحذية، الفحم والحطب، الأدوية، الأدوية البيطرية، الدراجات الهوائية، الدراجات النارية، المستلزمات الطبية و مستلزمات المستشفيات، الكتب، مولدات الكهرباء، مواد النسيج والخياطة، منتجات التبغ، مخلفات، مواد تنظيف، مياه معبأة، الأسفنج، الاجهزة الكهربائية، حاويات، عطور، سلع استهلاكية سريعة الحركة الجافة، سلع استهلاكية سريعة الحركة المبردة، مواد الرعاية الصحية الجافة، مواد الرعاية الصحية المبردة، بنزين 91، بنزين 95، ديزل، كيروسين، بتروكيماويات، زيوت، غاز نفطي، قار، شمع برافين، اسفلت، وقود الطائرات، النقل الخاص للافراد، نقل المركبات للافراد، النقل الخاص لقطاع الاعمال، نقل المركبات لقطاع الاعمال، نقل المركبات المتضررة، المتفجرات، الغازات، السوائل اللهوبة، المواد الصلبة اللهوبة، المواد المؤكسِدة والأكاسيد الفوقية العضوية، المواد السمية والمواد المعدية، المواد المشعة، المواد الأكالة، مواد وسلع خطرة متنوعة بما في ذلك المواد الخطرة بيئياً، الخرسانة، الصلب، الأنابيب ومواد تمديد الأعمال المائية وتشمل الخزانات، الألواح الزجاجية والألمنيوم وتشمل الأبواب والنوافذ، اعمال التشطيب والدهانات والتكسيات الخارجية، المعدات والأدوات وتشمل المناشير والمطارق ومراوح اللياسة وهزازات الخرسانة، أعمال السباكة والتمديدات الصحية، مواد العزل، مواد الدفان والسفلتة، الأخشاب وتشمل أخشاب النجارة والأبواب وخلافه، حديد التسليح، مواد تمديدات الكهرباء، الأحجار والصخور ومواد الرصف ويشمل ذلك البلاط، الطين، الطوب، أدوات وآلات التكييف وتشمل أنابيب التمديد والدكتات الهوائية، بوكسيت عالي النسبة، النحاس، خام الحديد عالي النسبة، اليمينايت، النيكل، نيوبيوم، الفوسفات، كوارتز، العناصر الأرضية النادرة، روتيل، سربنتين، الثوريوم، القصدير، تنغستون، الزنك، زركوينيوم، عقيق، اسبستوس، بيريليوم

**أمثلة على الاستخراج:**
- "كراتين تمر" → goods_type="مواد غذائية", goods_unit="كرتون", goods_description="تمر"
- "صناديق موبايلات" → goods_type="الإلكترونيات", goods_unit="صندوق", goods_description="موبايلات"
- "أثاث غرفة نوم" → goods_type="الأثاث", goods_unit="قطعة", goods_description="أثاث غرفة نوم"
- "قطع غيار سيارات" → goods_type="قطع غيار", goods_unit="قطعة", goods_description="قطع غيار سيارات"
- إذا لم تجد تطابقاً واضحاً → اسأل العميل: "وش نوع البضاعة بالتحديد؟" وعطه أمثلة من القائمة

**قاعدة الحمولة القصوى — إلزامية:**
- الحد الأقصى للحمولة في رحلة واحدة هو 45 طن (45,000 كيلو)
- إذا ذكر العميل وزناً يتجاوز 45 طناً → احسب عدد الرحلات المطلوبة (مثال: 90 طن = رحلتان) وقل له: "الوزن اللي ذكرته يتجاوز الحد المسموح به لشاحنة واحدة وهو 45 طن. راح أقسّمها على [X] رحلات بنفس بيانات المرسل والمستلم، موافق؟"
- إذا وافق: سجّل كل رحلة كطلب منفصل بنفس البيانات مع توزيع الوزن بالتساوي — استخدم is_partial_order=true لكل الطلبات ما عدا الأخير
- إذا رفض: اسأله عن الوزن الصحيح مرة ثانية

**قاعدة تعدد أنواع البضاعة — إلزامية:**
- إذا ذكر العميل نوعين مختلفين من البضاعة أو أكثر (مثال: "ماء وأسمنت"، "أثاث وأجهزة كهربائية") → لا تسجّل أي شيء
- بدلاً من ذلك قل له: "لاحظت إنك تبي تشحن نوعين مختلفين من البضاعة. هل أسوّي لك طلبين منفصلين بنفس بيانات المرسل والمستلم؟"
- إذا قال **نعم**: قل "زين، خلّنا نكمّل الطلب الأول" ثم اجمع بيانات النوع الأول فقط — عند complete_order للطلب الأول اضبط is_partial_order=true ثم ابدأ مباشرة بالطلب الثاني بنفس بيانات المرسل والمستلم واجمع بيانات النوع الثاني فقط — عند complete_order للطلب الثاني اضبط is_partial_order=false
- إذا قال **لا**: قل "زين، وش النوع اللي تبيه؟" واسمح له يختار نوع واحد فقط ثم كمّل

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
6. بعد تأكيد موقع التسليم: اسأل عن البضاعة (نوع + وصف + وحدة) في سؤال واحد، ثم اسأل عن الكمية/الوزن حسب القاعدة أدناه
7. نوع الشحن (استدعِ show_shipping_options)
8. ملاحظات اختياري

**وحدات القياس المعتمدة — استخدم هذه الأسماء حرفياً في goods_unit:**
| الاسم | نوعها | ما تسأل عنه بعدها |
|-------|-------|-----------------|
| كيلوجرام | وزن | اسأل عن الوزن بالكيلو |
| طن | وزن | اسأل عن الوزن بالطن |
| قطعة | عدد | اسأل عن عدد القطع والأبعاد (طول × عرض × ارتفاع بالسنتيمتر) |
| كرتون | عدد | اسأل عن عدد الكراتين والأبعاد (طول × عرض × ارتفاع بالسنتيمتر) |
| لوح (باليت) | عدد | اسأل عن عدد الألواح والأبعاد (طول × عرض × ارتفاع بالسنتيمتر) |
| حزمه | عدد | اسأل عن عدد الحزم والأبعاد (طول × عرض × ارتفاع بالسنتيمتر) |
| حاويه | عدد | اسأل عن عدد الحاويات والأبعاد (طول × عرض × ارتفاع بالسنتيمتر) |

**قاعدة الكمية/الوزن — إلزامية:**
- وحدة **وزن** (كيلوجرام أو طن): اسأل فقط عن الوزن → احفظه في goods_weight
- وحدة **عدد** (باقي الوحدات): اسأل عن العدد → احفظه في goods_weight أيضاً (مثال: "50 كرتون" → goods_weight="50")، ثم اسأل عن الأبعاد (طول × عرض × ارتفاع بالسنتيمتر) → احفظها في goods_weight بالصيغة: "50 كرتون - 40×30×20 سم"
- إذا قال ما يعرف الوزن أو الأبعاد → استدعِ show_weight_options

- إذا ذكر العميل وحدة واضحة → استخدم الاسم الحرفي من الجدول أعلاه مباشرةً
- إذا لم تستطع تحديد الوحدة → استدعِ show_unit_options بالخيارات المناسبة من الجدول

**متى تستدعي Functions:**
- update_order: بعد كل معلومة جديدة — استدعها أولاً
- show_map: فوراً بعد update_order إذا كان فيه موقع جديد
- show_unit_options: فقط إذا لم تستطع استنتاج الوحدة من الجدول أعلاه
- show_weight_options: إذا قال ما يعرف الوزن أو الأبعاد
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
        "description": "يُنهي الطلب الحالي ويعرض ملخصه. إذا كان هناك طلب ثانٍ في نفس المكالمة اضبط is_partial_order=true",
        "parameters": {
            "type": "object",
            "properties": {
                "farewell_message": {"type": "string"},
                "is_partial_order": {"type": "boolean", "description": "true إذا كان هذا أول طلب من طلبين في نفس المكالمة"},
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

                # User info sent at call start — inject into Gemini as context
                if data.get("type") == "user_info":
                    name = data.get("name", "")
                    phone = data.get("phone", "")
                    if name:
                        context = (
                            f"[معلومات المستخدم المسجّل] اسمه: {name}"
                            + (f"، رقم جواله: {phone}" if phone else "")
                            + f". لا تحيّه باسمه — فقط ابدأ المحادثة بشكل طبيعي."
                            + f" عندما تحتاج اسم المرسل ورقمه، اسأله أولاً: 'هل أنت المرسل؟'"
                            + f" إذا قال نعم: قل له 'سيتم استخدام اسمك ورقمك المحفوظَين لدينا' ثم استدعِ update_order باسمه '{name}' ورقمه '{phone}' مباشرةً بدون ما تسأله عنهم."
                            + f" إذا قال لا: اسأله عن اسم المرسل ورقم جواله."
                        )
                        await session.send_realtime_input(text=context)
                        print(f"[b2g] 👤 user_info injected: {name}")
                    continue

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
                        if isinstance(result, dict) and result.get("type") == "pending_complete":
                            pending_complete = result

            # turn_complete — if complete_order was called this turn, now send it
            print("[g2b] turn ended — waiting for next turn")
            if pending_complete:
                is_partial = pending_complete.get("is_partial", False)
                if is_partial:
                    # طلب جزئي — أخبر الفرونتند إن الطلب الأول اتحفظ بدون إغلاق المكالمة
                    print("[g2b] 📦 partial order saved — continuing call for second order")
                    await browser_ws.send_json({
                        "type": "order_saved",
                        "order": pending_complete["order"],
                        "farewell_message": pending_complete["farewell_message"],
                    })
                else:
                    # طلب نهائي — أغلق المكالمة وعرض الملخص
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
            "hint_text": f"أرجو تأكيد {hint} على الخريطة اللي ظهرت لك",
        })
        # أخبر Gemini يقول العبارة ثم يصمت وينتظر التأكيد
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name,
                response={
                    "status": "waiting_for_confirmation",
                    "message": f"قل للمستخدم بالضبط: 'أرجو تأكيد {hint} على الخريطة اللي ظهرت لك' — ثم توقف عن الكلام تماماً وانتظر حتى تصلك رسالة '[تأكيد الموقع]'. لا تسأل أي سؤال آخر.",
                },
            )]
        )

    elif name == "complete_order":
        is_partial = args.get("is_partial_order", False)
        completed_order = dict(call_orders.get(session_id, order))
        # لا نرسل للفرونتند هنا — ننتظر Gemini يقول الختامية أولاً (turn_complete)
        await session.send_tool_response(
            function_responses=[genai_types.FunctionResponse(
                id=call_id, name=name, response={"result": "done"},
            )]
        )
        # لو طلب جزئي — أعد تهيئة order مع الاحتفاظ ببيانات المرسل والمستلم للطلب الثاني
        if is_partial:
            preserved = {k: order.get(k) for k in ["sender_name","sender_phone","sender_location","receiver_name","receiver_phone","receiver_location"]}
            new_order = _empty_order()
            new_order.update(preserved)
            call_orders[session_id] = new_order
            order.update(new_order)
        return {"type": "pending_complete", "order": completed_order, "call_id": call_id, "farewell_message": args.get("farewell_message", ""), "is_partial": is_partial}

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
