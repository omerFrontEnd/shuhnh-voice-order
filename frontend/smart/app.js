"use strict";

const API_BASE = "http://192.168.68.51:8000/api/smart";

const chatArea = document.getElementById("chat-area");
const msgInput = document.getElementById("msg-input");
const sendBtn = document.getElementById("send-btn");
const summaryCard = document.getElementById("summary-card");
const summaryBody = document.getElementById("summary-body");
const newSessionBtn = document.getElementById("new-session-btn");

let sessionId = null;
let isComplete = false;

const FIELD_LABELS = {
  sender_name: "اسم المرسل",
  sender_phone: "جوال المرسل",
  sender_location: "موقع الاستلام",
  receiver_name: "اسم المستلم",
  receiver_phone: "جوال المستلم",
  receiver_location: "موقع التسليم",
  goods_type: "نوع البضاعة",
  goods_description: "وصف البضاعة",
  goods_unit: "وحدة البضاعة",
  goods_weight: "وزن البضاعة",
  goods_value: "قيمة البضاعة (ريال)",
  shipping_type: "نوع الشحن",
  notes: "ملاحظات",
};

/* ─── Time helper ─── */
function nowTime() {
  return new Date().toLocaleTimeString("ar-SA", { hour: "2-digit", minute: "2-digit" });
}

/* ─── Append a bubble ─── */
function appendBubble(text, role, reasoning = null) {
  const row = document.createElement("div");
  row.className = `bubble-row ${role}`;

  const bubble = document.createElement("div");
  bubble.className = "bubble";
  bubble.textContent = text;
  row.appendChild(bubble);

  if (reasoning && role === "bot") {
    const r = document.createElement("div");
    r.className = "reasoning";
    r.textContent = reasoning;
    row.appendChild(r);
  }

  const ts = document.createElement("div");
  ts.className = "ts";
  ts.textContent = nowTime();
  row.appendChild(ts);

  chatArea.appendChild(row);
  scrollBottom();
  return row;
}

/* ─── Typing indicator ─── */
function showTyping() {
  const el = document.createElement("div");
  el.className = "typing-indicator";
  el.id = "typing";
  el.innerHTML = "<span></span><span></span><span></span>";
  chatArea.appendChild(el);
  scrollBottom();
}

function hideTyping() {
  const el = document.getElementById("typing");
  if (el) el.remove();
}

/* ─── Scroll to bottom ─── */
function scrollBottom() {
  chatArea.scrollTop = chatArea.scrollHeight;
}

/* ─── Build summary table ─── */
function showSummary(order) {
  summaryBody.innerHTML = "";
  for (const [key, label] of Object.entries(FIELD_LABELS)) {
    const val = order[key];
    const row = document.createElement("div");
    row.className = "summary-row";

    const labelEl = document.createElement("div");
    labelEl.className = "summary-label";
    labelEl.textContent = label;

    const valEl = document.createElement("div");
    valEl.className = val ? "summary-value" : "summary-value empty";
    valEl.textContent = val ?? "—";

    row.appendChild(labelEl);
    row.appendChild(valEl);
    summaryBody.appendChild(row);
  }

  summaryCard.classList.add("visible");
  newSessionBtn.classList.add("visible");
  summaryCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ─── Unit suggestion buttons ─── */
function appendUnitButtons(units) {
  const row = document.createElement("div");
  row.className = "weight-buttons-row";

  units.forEach(unit => {
    const btn = document.createElement("button");
    btn.className = "weight-choice-btn";
    btn.innerHTML = `<strong>${unit}</strong>`;
    btn.addEventListener("click", () => {
      row.remove();
      sendChoiceMessage(unit);
    });
    row.appendChild(btn);
  });

  chatArea.appendChild(row);
  scrollBottom();
}

/* ─── Generic choice sender (unit / weight) ─── */
async function sendChoiceMessage(value) {
  if (isComplete) return;
  appendBubble(value, "user");
  showTyping();
  sendBtn.disabled = true;

  try {
    const res = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ message: value, session_id: sessionId }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    sessionId = data.session_id;
    hideTyping();

    if (data.complete) {
      isComplete = true;
      appendBubble("تم! الطلب اكتمل. إليك ملخص المعلومات:", "bot", data.reasoning || null);
      showSummary(data.order);
      disableInput();
    } else {
      const question = data.next_question || "هل لديك أي معلومات إضافية؟";
      appendBubble(question, "bot", data.reasoning || null);
      if (data.unit_suggestions?.length) {
        appendUnitButtons(data.unit_suggestions);
      } else if (isWeightEstimateQuestion(question)) {
        appendWeightButtons();
      }
    }
  } catch (err) {
    hideTyping();
    appendBubble(`⚠️ حدث خطأ: ${err.message}`, "bot");
  } finally {
    sendBtn.disabled = false;
  }
}

/* ─── Weight estimate detection ─── */
function isWeightEstimateQuestion(text) {
  return text.includes("دباب") || (text.includes("صغير") && text.includes("كبير"));
}

function appendWeightButtons() {
  const weights = [
    { label: "صغير", sub: "أقل من 10 كجم — دباب", value: "أقل من 10 كجم" },
    { label: "متوسط", sub: "10 إلى 100 كجم — نص طن", value: "10 إلى 100 كجم" },
    { label: "كبير", sub: "أكثر من 100 كجم — شاحنة", value: "أكثر من 100 كجم" },
  ];

  const row = document.createElement("div");
  row.className = "weight-buttons-row";

  weights.forEach(w => {
    const btn = document.createElement("button");
    btn.className = "weight-choice-btn";
    btn.innerHTML = `<strong>${w.label}</strong><span>${w.sub}</span>`;
    btn.addEventListener("click", () => {
      row.remove();
      sendChoiceMessage(w.value);
    });
    row.appendChild(btn);
  });

  chatArea.appendChild(row);
  scrollBottom();
}

/* ─── Send message ─── */
async function sendMessage() {
  if (isComplete) return;

  const text = msgInput.value.trim();
  if (!text) return;

  msgInput.value = "";
  msgInput.style.height = "auto";
  sendBtn.disabled = true;

  appendBubble(text, "user");
  showTyping();

  try {
    const body = { message: text };
    if (sessionId) body.session_id = sessionId;

    const res = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    const data = await res.json();
    sessionId = data.session_id;

    hideTyping();

    if (data.complete) {
      isComplete = true;
      appendBubble("تم! الطلب اكتمل. إليك ملخص المعلومات:", "bot", data.reasoning || null);
      showSummary(data.order);
      disableInput();
    } else {
      const question = data.next_question || "هل لديك أي معلومات إضافية؟";
      appendBubble(question, "bot", data.reasoning || null);
      if (data.unit_suggestions?.length) {
        appendUnitButtons(data.unit_suggestions);
      } else if (isWeightEstimateQuestion(question)) {
        appendWeightButtons();
      }
    }
  } catch (err) {
    hideTyping();
    appendBubble(`⚠️ حدث خطأ: ${err.message}`, "bot");
  } finally {
    sendBtn.disabled = false;
    msgInput.focus();
  }
}

/* ─── Disable input after completion ─── */
function disableInput() {
  msgInput.disabled = true;
  sendBtn.disabled = true;
  msgInput.placeholder = "اكتمل الطلب";
}

/* ─── New session ─── */
function resetSession() {
  sessionId = null;
  isComplete = false;
  chatArea.innerHTML = "";
  summaryCard.classList.remove("visible");
  newSessionBtn.classList.remove("visible");
  msgInput.disabled = false;
  sendBtn.disabled = false;
  msgInput.placeholder = "اكتب طلبك هنا...";
  msgInput.focus();
  appendWelcome();
}

function appendWelcome() {
  const welcome = document.createElement("div");
  welcome.className = "welcome-msg";
  welcome.innerHTML = `
    <strong>مرحباً بك في شحنة الذكية</strong>
    أخبرني بطلبك بكلامك الطبيعي وسأسألك فقط عما أحتاجه.
    <br><br>مثال: <em>"عندي مواد بناء من الرياض للدمام"</em>
  `;
  chatArea.appendChild(welcome);
}

/* ─── Event listeners ─── */
sendBtn.addEventListener("click", sendMessage);

msgInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

// Auto-resize textarea
msgInput.addEventListener("input", () => {
  msgInput.style.height = "auto";
  msgInput.style.height = Math.min(msgInput.scrollHeight, 120) + "px";
});

newSessionBtn.addEventListener("click", resetSession);

/* ─── Init ─── */
appendWelcome();
msgInput.focus();
