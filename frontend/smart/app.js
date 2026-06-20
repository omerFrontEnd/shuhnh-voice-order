"use strict";

const API_BASE = "http://192.168.68.51:8000/api/smart";

const chatArea    = document.getElementById("chat-area");
const msgInput    = document.getElementById("msg-input");
const sendBtn     = document.getElementById("send-btn");
const micBtn      = document.getElementById("mic-btn");
const summaryCard = document.getElementById("summary-card");
const summaryBody = document.getElementById("summary-body");
const newSessionBtn       = document.getElementById("new-session-btn");
const recordingStatus     = document.getElementById("recording-status");
const confirmOrderBtn     = document.getElementById("confirm-order-btn");

let sessionId  = null;
let isComplete = false;
let mediaRecorder = null;
let audioChunks   = [];
let isRecording   = false;
let mapsLoaded    = false;
let pendingMapInits = [];

const FIELD_LABELS = {
  sender_name:      "اسم المرسل",
  sender_phone:     "جوال المرسل",
  sender_location:  "موقع الاستلام",
  receiver_name:    "اسم المستلم",
  receiver_phone:   "جوال المستلم",
  receiver_location:"موقع التسليم",
  goods_type:       "نوع البضاعة",
  goods_description:"وصف البضاعة",
  goods_unit:       "وحدة البضاعة",
  goods_weight:     "وزن البضاعة",
  goods_value:      "قيمة البضاعة (ريال)",
  shipping_type:    "نوع الشحن",
  notes:            "ملاحظات",
};

/* ══════════════════════════════════════════
   GOOGLE MAPS LOADER
══════════════════════════════════════════ */
function loadGoogleMaps(apiKey) {
  if (mapsLoaded || document.querySelector('script[data-gm]')) return;
  const script = document.createElement("script");
  script.setAttribute("data-gm", "1");
  script.src = `https://maps.googleapis.com/maps/api/js?key=${apiKey}&callback=onGoogleMapsReady&language=ar`;
  script.async = true;
  script.defer = true;
  document.head.appendChild(script);
}

window.onGoogleMapsReady = function () {
  mapsLoaded = true;
  pendingMapInits.forEach(fn => fn());
  pendingMapInits = [];
};

/* ══════════════════════════════════════════
   HAVERSINE DISTANCE
══════════════════════════════════════════ */
function distanceKm(lat1, lng1, lat2, lng2) {
  const R = 6371;
  const dLat = (lat2 - lat1) * Math.PI / 180;
  const dLng = (lng2 - lng1) * Math.PI / 180;
  const a = Math.sin(dLat/2)**2 +
    Math.cos(lat1 * Math.PI/180) * Math.cos(lat2 * Math.PI/180) * Math.sin(dLng/2)**2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a));
}

/* ══════════════════════════════════════════
   TIME HELPER
══════════════════════════════════════════ */
function nowTime() {
  return new Date().toLocaleTimeString("ar-SA", { hour: "2-digit", minute: "2-digit" });
}

/* ══════════════════════════════════════════
   BUBBLE
══════════════════════════════════════════ */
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

/* ══════════════════════════════════════════
   TYPING INDICATOR
══════════════════════════════════════════ */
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

function scrollBottom() {
  chatArea.scrollTop = chatArea.scrollHeight;
}

/* ══════════════════════════════════════════
   SUMMARY
══════════════════════════════════════════ */
function _renderOrderSections(order, container, orderLabel) {
  const sections = [
    { title: "المرسل", fields: ["sender_name","sender_phone","sender_location"] },
    { title: "المستلم", fields: ["receiver_name","receiver_phone","receiver_location"] },
    { title: "البضاعة", fields: ["goods_type","goods_description","goods_unit","goods_weight","goods_value"] },
    { title: "الشحن", fields: ["shipping_type"] },
    { title: "ملاحظات", fields: ["notes"] },
  ];

  if (orderLabel) {
    const label = document.createElement("div");
    label.className = "summary-order-label";
    label.textContent = orderLabel;
    container.appendChild(label);
  }

  sections.forEach(section => {
    const secEl = document.createElement("div");
    secEl.className = "summary-section";
    secEl.innerHTML = `<div class="summary-section-title">${section.title}</div>`;
    let addedRows = 0;

    section.fields.forEach(field => {
      const val = order[field];
      if (field === "notes" && !val) return;
      const row = document.createElement("div");
      row.className = "summary-row";
      row.innerHTML = `
        <span class="summary-label">${FIELD_LABELS[field]}</span>
        <span class="summary-value ${val ? '' : 'empty'}">${val ?? '—'}</span>
      `;
      secEl.appendChild(row);
      addedRows++;
    });

    if (addedRows > 0) container.appendChild(secEl);
  });
}

function showSummary(orders) {
  summaryBody.innerHTML = "";
  const list = Array.isArray(orders) ? orders : [orders];

  list.forEach((order, i) => {
    const label = list.length > 1 ? `الطلب ${i + 1}` : null;
    _renderOrderSections(order, summaryBody, label);
    if (i < list.length - 1) {
      const divider = document.createElement("div");
      divider.className = "summary-order-divider";
      summaryBody.appendChild(divider);
    }
  });

  summaryCard.classList.add("visible");
  newSessionBtn.classList.add("visible");
  summaryCard.scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ══════════════════════════════════════════
   UNIT BUTTONS
══════════════════════════════════════════ */
function appendUnitButtons(units) {
  const row = document.createElement("div");
  row.className = "choice-buttons-row";
  units.forEach(unit => {
    const btn = document.createElement("button");
    btn.className = "choice-btn";
    btn.innerHTML = `<strong>${unit}</strong>`;
    btn.addEventListener("click", () => {
      row.remove();
      sendAction({ selected_unit: unit }, unit);
    });
    row.appendChild(btn);
  });
  chatArea.appendChild(row);
  scrollBottom();
}

/* ══════════════════════════════════════════
   WEIGHT ESTIMATE BUTTONS
══════════════════════════════════════════ */
function isWeightEstimateQuestion(text) {
  return text && (text.includes("دباب") || (text.includes("صغير") && text.includes("كبير")));
}

function appendWeightButtons() {
  const weights = [
    { label: "صغير",  sub: "أقل من 10 كجم — دباب",         value: "أقل من 10 كجم" },
    { label: "متوسط", sub: "10 إلى 100 كجم — نص طن",       value: "10 إلى 100 كجم" },
    { label: "كبير",  sub: "أكثر من 100 كجم — شاحنة",      value: "أكثر من 100 كجم" },
  ];

  const row = document.createElement("div");
  row.className = "choice-buttons-row";
  weights.forEach(w => {
    const btn = document.createElement("button");
    btn.className = "choice-btn weight-btn";
    btn.innerHTML = `<strong>${w.label}</strong><span>${w.sub}</span>`;
    btn.addEventListener("click", () => {
      row.remove();
      sendAction({ selected_weight: w.value }, w.label);
    });
    row.appendChild(btn);
  });
  chatArea.appendChild(row);
  scrollBottom();
}

/* ══════════════════════════════════════════
   SHIPPING TYPE BUTTONS
══════════════════════════════════════════ */
function isShippingTypeQuestion(text) {
  return text && (text.includes("نوع الشحن") || text.includes("سريع") || text.includes("مجدول"));
}

function appendShippingButtons() {
  const types = [
    { label: "سريع",   sub: "توصيل عاجل",    value: "سريع" },
    { label: "مجدول",  sub: "توصيل في موعد", value: "مجدول" },
  ];

  const row = document.createElement("div");
  row.className = "choice-buttons-row";
  types.forEach(t => {
    const btn = document.createElement("button");
    btn.className = "choice-btn";
    btn.innerHTML = `<strong>${t.label}</strong><span>${t.sub}</span>`;
    btn.addEventListener("click", () => {
      row.remove();
      if (t.value === "مجدول") {
        appendBubble("مجدول", "user");
        appendScheduleCard();
      } else {
        sendMessage(t.value);
      }
    });
    row.appendChild(btn);
  });
  chatArea.appendChild(row);
  scrollBottom();
}

/* ══════════════════════════════════════════
   SCHEDULE CARD
══════════════════════════════════════════ */
function appendScheduleCard() {
  const tpl  = document.getElementById("tpl-schedule-card");
  const card = tpl.content.cloneNode(true).querySelector(".schedule-card");

  const dateInput = card.querySelector(".schedule-date");
  const timeInput = card.querySelector(".schedule-time");
  const confirmBtn = card.querySelector(".btn-confirm-schedule");

  // تعيين الحد الأدنى للتاريخ (اليوم)
  const today = new Date();
  const todayStr = today.toISOString().split("T")[0];
  dateInput.min = todayStr;
  dateInput.value = todayStr;

  // تعيين وقت افتراضي (الساعة القادمة)
  const nextHour = new Date(today.getTime() + 60 * 60 * 1000);
  const hh = String(nextHour.getHours()).padStart(2, "0");
  const mm = "00";
  timeInput.value = `${hh}:${mm}`;

  confirmBtn.disabled = false;

  function validate() {
    confirmBtn.disabled = !dateInput.value || !timeInput.value;
  }

  dateInput.addEventListener("change", validate);
  timeInput.addEventListener("change", validate);

  confirmBtn.addEventListener("click", () => {
    const dateVal = dateInput.value;
    const timeVal = timeInput.value;
    if (!dateVal || !timeVal) return;

    // تنسيق التاريخ بالعربي
    const dateObj = new Date(`${dateVal}T${timeVal}`);
    const formatted = dateObj.toLocaleString("ar-SA", {
      weekday: "long",
      year: "numeric",
      month: "long",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });

    card.remove();
    const scheduleText = `مجدول — ${formatted}`;
    appendBubble(scheduleText, "user");
    // نحفظ مباشرة بدون Gemini — shipping_type واضح
    sendAction({ selected_shipping: `مجدول — ${formatted}` }, null);
  });

  chatArea.appendChild(card);
  scrollBottom();
}

/* ══════════════════════════════════════════
   DIMENSIONS CARD
══════════════════════════════════════════ */
function appendDimensionsCard() {
  const tpl = document.getElementById("tpl-dimensions-card");
  const card = tpl.content.cloneNode(true).querySelector(".dimensions-card");

  const lenInput  = card.querySelector(".dim-length");
  const widInput  = card.querySelector(".dim-width");
  const hgtInput  = card.querySelector(".dim-height");
  const preview   = card.querySelector(".dim-preview");
  const sendBtn   = card.querySelector(".btn-send-dims");
  const changeBtn = card.querySelector(".btn-change-unit");

  function updatePreview() {
    const l = parseFloat(lenInput.value) || 0;
    const w = parseFloat(widInput.value) || 0;
    const h = parseFloat(hgtInput.value) || 0;
    if (l && w && h) {
      const vol = (l * w * h).toFixed(2);
      preview.textContent = `الحجم: ${l}م × ${w}م × ${h}م = ${vol} م³`;
      sendBtn.disabled = false;
    } else {
      preview.textContent = "";
      sendBtn.disabled = true;
    }
  }

  [lenInput, widInput, hgtInput].forEach(inp => inp.addEventListener("input", updatePreview));

  sendBtn.addEventListener("click", () => {
    const l = parseFloat(lenInput.value);
    const w = parseFloat(widInput.value);
    const h = parseFloat(hgtInput.value);
    const dimText = `${l}م × ${w}م × ${h}م`;
    card.remove();
    sendAction({ selected_weight: dimText }, dimText);
  });

  changeBtn.addEventListener("click", () => {
    card.remove();
    sendAction({ reset_unit: "1" }, "تغيير الوحدة");
  });

  chatArea.appendChild(card);
  scrollBottom();
}

/* ══════════════════════════════════════════
   MAP CARD
══════════════════════════════════════════ */
function appendMapCard(locationField, locationCheck) {
  const tpl = document.getElementById("tpl-map-card");
  const card = tpl.content.cloneNode(true).querySelector(".map-card");

  const fieldLabel     = locationField === "sender_location" ? "موقع الاستلام" : "موقع التسليم";
  const cardLabel      = card.querySelector(".card-label");
  const mapNotice      = card.querySelector(".map-notice");
  const mapContainer   = card.querySelector(".map-container");
  const chosenAddr     = card.querySelector(".map-chosen-address");
  const addrInput      = card.querySelector(".map-address-input");
  const btnConfirmAddr = card.querySelector(".btn-confirm-address");
  const btnSubmit      = card.querySelector(".btn-submit-address");

  cardLabel.textContent = fieldLabel;

  // إحداثيات البداية
  const placeLat = locationCheck?.place?.lat;
  const placeLng = locationCheck?.place?.lng;
  let _cityLat = placeLat || 24.7;
  let _cityLng = placeLng || 46.7;
  let mapInstance    = null;
  let markerInstance = null;

  // refine_location = مدينة عامة → نسأل أين بالضبط (حتى لو عندنا إحداثيات للمدينة)
  // not_found       = ما عندنا إحداثيات أصلاً
  const needsRefinement = locationCheck?.type === "refine_location" || !placeLat;
  const exactMatch      = !needsRefinement && !!placeLat;

  if (needsRefinement) {
    const msg = locationCheck?.message || "حدد الموقع على الخريطة أو اكتبه يدوياً أدناه";
    mapNotice.textContent = msg;
    mapNotice.classList.remove("hidden");
    addrInput.classList.remove("hidden");
    btnConfirmAddr.classList.remove("hidden");
  }

  function initMap(lat, lng) {
    mapInstance = new google.maps.Map(mapContainer, {
      center: { lat, lng },
      zoom: exactMatch ? 15 : 12,
      mapTypeControl: false,
      streetViewControl: false,
    });

    // لو عندنا موقع دقيق — ضع marker مبدئي وفعّل التأكيد
    if (exactMatch) {
      markerInstance = new google.maps.Marker({
        position: { lat, lng },
        map: mapInstance,
      });
      chosenAddr.textContent = locationCheck?.place?.formatted_address || "";
      btnSubmit.dataset.address = locationCheck?.place?.formatted_address || "";
      btnSubmit.disabled = false;
    }

    mapInstance.addListener("click", async (e) => {
      const clickLat = e.latLng.lat();
      const clickLng = e.latLng.lng();

      if (distanceKm(clickLat, clickLng, _cityLat, _cityLng) > 100) {
        mapNotice.textContent = "يرجى اختيار موقع داخل المنطقة الصحيحة";
        mapNotice.classList.remove("hidden");
        return;
      }

      if (markerInstance) markerInstance.setMap(null);
      markerInstance = new google.maps.Marker({
        position: { lat: clickLat, lng: clickLng },
        map: mapInstance,
      });

      // Reverse geocode
      try {
        const resp = await fetch(
          `https://maps.googleapis.com/maps/api/geocode/json?latlng=${clickLat},${clickLng}&key=${window._googleMapsKey}&language=ar`
        );
        const geoData = await resp.json();
        const addr = (geoData.status === "OK" && geoData.results.length)
          ? geoData.results[0].formatted_address
          : `${clickLat.toFixed(5)}, ${clickLng.toFixed(5)}`;
        chosenAddr.textContent = addr;
        btnSubmit.dataset.address = addr;
        addrInput.value = addr;
      } catch {
        const fallback = `${clickLat.toFixed(5)}, ${clickLng.toFixed(5)}`;
        chosenAddr.textContent = fallback;
        btnSubmit.dataset.address = fallback;
      }

      mapNotice.classList.add("hidden");
      btnSubmit.disabled = false;
    });
  }

  // تهيئة الخريطة فوراً
  const doInit = () => initMap(_cityLat, _cityLng);
  if (mapsLoaded) doInit();
  else pendingMapInits.push(doInit);

  // تأكيد من الـ input النصي (الاحتياطي)
  btnConfirmAddr.addEventListener("click", async () => {
    const addr = addrInput.value.trim();
    if (!addr) return;
    card.remove();
    appendBubble(`${fieldLabel}: ${addr}`, "user");
    await sendAction({ confirmed_location: addr, location_field: locationField }, null);
  });

  // تأكيد من الخريطة
  btnSubmit.addEventListener("click", async () => {
    const addr = btnSubmit.dataset.address;
    if (!addr) return;
    card.remove();
    appendBubble(`${fieldLabel}: ${addr}`, "user");
    await sendAction({ confirmed_location: addr, location_field: locationField }, null);
  });

  chatArea.appendChild(card);
  scrollBottom();
}

/* ══════════════════════════════════════════
   NOTES CARD
══════════════════════════════════════════ */
function appendNotesCard() {
  const tpl = document.getElementById("tpl-notes-card");
  const card = tpl.content.cloneNode(true).querySelector(".notes-card");

  const notesInput = card.querySelector(".notes-input");
  const skipBtn    = card.querySelector(".btn-skip-notes");
  const saveBtn    = card.querySelector(".btn-save-notes");

  skipBtn.addEventListener("click", () => {
    card.remove();
    appendBubble("تخطي الملاحظات", "user");
    sendAction({ skip_notes: "1" }, null);
  });

  saveBtn.addEventListener("click", () => {
    const text = notesInput.value.trim();
    if (!text) return;
    card.remove();
    appendBubble(text, "user");
    sendAction({ notes_text: text }, null);
  });

  chatArea.appendChild(card);
  scrollBottom();
}

/* ══════════════════════════════════════════
   PROCESS SERVER RESPONSE
══════════════════════════════════════════ */
let _notesCardShown = false;

function processResponse(data) {
  sessionId = data.session_id;

  // لو في عنوان يحتاج تأكيد — أظهر بطاقة الخريطة فقط وأوقف الباقي
  const locationChecks = data.location_checks || {};
  const hasLocationCheck = Object.keys(locationChecks).length > 0;

  if (hasLocationCheck) {
    for (const [field, check] of Object.entries(locationChecks)) {
      if (window._googleMapsKey) loadGoogleMaps(window._googleMapsKey);
      appendMapCard(field, check);
    }
    // لا نكمل — ننتظر تأكيد العنوان أولاً
    return;
  }

  if (data.complete) {
    isComplete = true;

    // نسأل عن الملاحظات قبل المراجعة
    if (!_notesCardShown) {
      _notesCardShown = true;
      appendBubble("هل لديك أي ملاحظات خاصة للشحنة؟", "bot");
      appendNotesCard();
      return;
    }

    appendBubble("تم! الطلب اكتمل. إليك ملخص المعلومات:", "bot", data.reasoning || null);
    showSummary(data.order);
    disableInput();
    return;
  }

  const question = data.next_question || "هل لديك معلومات إضافية؟";
  appendBubble(question, "bot", data.reasoning || null);

  // بطاقات التفاعل بناءً على السياق
  if (data.unit_suggestions?.length) {
    appendUnitButtons(data.unit_suggestions);
  } else if (data.weight_mode === "dimensions") {
    appendDimensionsCard();
  } else if (data.weight_mode === "estimate" && (question.includes("وزن") || isWeightEstimateQuestion(question))) {
    appendWeightButtons();
  } else if (isShippingTypeQuestion(question)) {
    appendShippingButtons();
  }
}

/* ══════════════════════════════════════════
   SEND ACTION (selected_unit, selected_weight, confirmed_location, etc.)
══════════════════════════════════════════ */
async function sendAction(params, displayText) {
  if (!sessionId) return;

  if (displayText) appendBubble(displayText, "user");
  showTyping();
  setInputLoading(true);

  const formData = new FormData();
  formData.append("session_id", sessionId);
  for (const [k, v] of Object.entries(params)) {
    formData.append(k, v);
  }

  try {
    const res = await fetch(`${API_BASE}/chat/action`, {
      method: "POST",
      body: formData,
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }
    const data = await res.json();
    hideTyping();
    processResponse(data);
  } catch (err) {
    hideTyping();
    appendBubble(`⚠️ حدث خطأ: ${err.message}`, "bot");
  } finally {
    setInputLoading(false);
  }
}

/* ══════════════════════════════════════════
   SEND TEXT MESSAGE
══════════════════════════════════════════ */
async function sendMessage(forceText) {
  if (isComplete) return;

  const text = forceText || msgInput.value.trim();
  if (!text) return;

  if (!forceText) {
    msgInput.value = "";
    msgInput.style.height = "auto";
  }

  appendBubble(text, "user");
  showTyping();
  setInputLoading(true);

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
    hideTyping();
    processResponse(data);
  } catch (err) {
    hideTyping();
    appendBubble(`⚠️ حدث خطأ: ${err.message}`, "bot");
  } finally {
    setInputLoading(false);
    msgInput.focus();
  }
}

/* ══════════════════════════════════════════
   AUDIO RECORDING
══════════════════════════════════════════ */
async function toggleRecording() {
  if (isRecording) {
    stopRecording();
  } else {
    await startRecording();
  }
}

async function startRecording() {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    mediaRecorder = new MediaRecorder(stream);
    audioChunks = [];

    mediaRecorder.ondataavailable = (e) => {
      if (e.data.size > 0) audioChunks.push(e.data);
    };

    mediaRecorder.onstop = async () => {
      stream.getTracks().forEach(t => t.stop());
      const blob = new Blob(audioChunks, { type: "audio/webm" });
      await sendAudio(blob);
    };

    mediaRecorder.start();
    isRecording = true;
    micBtn.classList.add("recording");
    recordingStatus.classList.remove("hidden");
  } catch (err) {
    appendBubble("⚠️ تعذّر الوصول للميكروفون. تحقق من الإذن.", "bot");
  }
}

function stopRecording() {
  if (mediaRecorder && isRecording) {
    mediaRecorder.stop();
    isRecording = false;
    micBtn.classList.remove("recording");
    recordingStatus.classList.add("hidden");
  }
}

async function sendAudio(blob) {
  if (isComplete) return;
  showTyping();
  setInputLoading(true);

  const formData = new FormData();
  formData.append("audio", blob, "recording.webm");
  if (sessionId) formData.append("session_id", sessionId);

  try {
    const res = await fetch(`${API_BASE}/chat/audio`, {
      method: "POST",
      body: formData,
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    const data = await res.json();
    if (data.transcribed_text) {
      appendBubble(data.transcribed_text, "user");
    }
    hideTyping();
    processResponse(data);
  } catch (err) {
    hideTyping();
    appendBubble(`⚠️ ${err.message}`, "bot");
  } finally {
    setInputLoading(false);
    msgInput.focus();
  }
}

/* ══════════════════════════════════════════
   HELPERS
══════════════════════════════════════════ */
function setInputLoading(loading) {
  sendBtn.disabled = loading;
  micBtn.disabled  = loading;
}

function disableInput() {
  msgInput.disabled    = true;
  sendBtn.disabled     = true;
  micBtn.disabled      = true;
  msgInput.placeholder = "اكتمل الطلب";
}

function resetSession() {
  sessionId         = null;
  isComplete        = false;
  _notesCardShown   = false;
  chatArea.innerHTML = "";
  summaryCard.classList.remove("visible");
  newSessionBtn.classList.remove("visible");
  msgInput.disabled    = false;
  sendBtn.disabled     = false;
  micBtn.disabled      = false;
  msgInput.placeholder = "اكتب طلبك أو سجّل صوتاً...";
  msgInput.focus();
  appendWelcome();
}

function appendWelcome() {
  const welcome = document.createElement("div");
  welcome.className = "welcome-msg";
  welcome.innerHTML = `
    <strong>مرحباً بك في شحنة</strong>
    أخبرني بطلبك بكلامك الطبيعي وسأسألك فقط عما أحتاجه.
    <br><br>مثال: <em>"عندي مواد بناء من الرياض للدمام"</em>
  `;
  chatArea.appendChild(welcome);
}

/* ══════════════════════════════════════════
   FETCH MAPS KEY FROM BACKEND
══════════════════════════════════════════ */
async function fetchMapsKey() {
  try {
    const res = await fetch("http://192.168.68.51:8000/api/config");
    if (!res.ok) return;
    const data = await res.json();
    if (data.google_maps_key) {
      window._googleMapsKey = data.google_maps_key;
      loadGoogleMaps(data.google_maps_key);
    }
  } catch {
    // Maps اختياري — يعمل بدونه بالكتابة اليدوية
  }
}

/* ══════════════════════════════════════════
   EVENT LISTENERS
══════════════════════════════════════════ */
sendBtn.addEventListener("click", () => sendMessage());

msgInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendMessage();
  }
});

msgInput.addEventListener("input", () => {
  msgInput.style.height = "auto";
  msgInput.style.height = Math.min(msgInput.scrollHeight, 120) + "px";
});

micBtn.addEventListener("click", toggleRecording);

newSessionBtn.addEventListener("click", resetSession);

confirmOrderBtn.addEventListener("click", () => {
  appendBubble("تم تأكيد الطلب!", "bot");
  disableInput();
  confirmOrderBtn.disabled = true;
  confirmOrderBtn.textContent = "تم الإرسال ✓";
});

/* ══════════════════════════════════════════
   INIT
══════════════════════════════════════════ */
fetchMapsKey();
appendWelcome();
msgInput.focus();

/* ══════════════════════════════════════════
   VOICE CALL — Gemini Live API
══════════════════════════════════════════ */
const callBtn        = document.getElementById("call-btn");
const callOverlay    = document.getElementById("call-overlay");
const endCallBtn     = document.getElementById("end-call-btn");
const callStatus     = document.getElementById("call-status");
const callWave       = document.getElementById("call-wave");
const callMicInd     = document.getElementById("call-mic-indicator");
const callMessages   = document.getElementById("call-messages");
const callCards      = document.getElementById("call-cards");
const callRings      = document.getElementById("call-rings");

const WS_BASE = API_BASE.replace("/api/smart", "").replace("http://", "ws://").replace("https://", "wss://");

let callWs           = null;
let callSessionId    = null;
let callSavedOrders  = [];
let callMicStream    = null;
let callAudioCtx     = null;
let callAudioQueue   = [];
let callPlaying      = false;
let callScriptProc   = null;
let callSourceNode   = null;
let callWorkletNode  = null;

// ── Call messages ──────────────────────────────────────────────
function appendCallMsg(text, role) {
  // role: "ai" | "user"
  // تحديث آخر رسالة بدلاً من إضافة رسالة جديدة لنفس المتكلم (streaming)
  const last = callMessages.lastElementChild;
  if (last && last.dataset.role === role) {
    last.querySelector(".call-msg-bubble").textContent = text;
  } else {
    const wrap = document.createElement("div");
    wrap.className = `call-msg ${role}`;
    wrap.dataset.role = role;
    const label = document.createElement("div");
    label.className = "call-msg-label";
    label.textContent = role === "ai" ? "شحني" : "أنت";
    const bubble = document.createElement("div");
    bubble.className = "call-msg-bubble";
    bubble.textContent = text;
    wrap.appendChild(label);
    wrap.appendChild(bubble);
    callMessages.appendChild(wrap);
  }
  callMessages.scrollTop = callMessages.scrollHeight;
}

// ── Open call overlay ──────────────────────────────────────────
callBtn.addEventListener("click", startCall);
endCallBtn.addEventListener("click", endCall);

async function startCall() {
  callSessionId = sessionId || ("call_" + Date.now());

  // تأكد من تحميل Google Maps قبل بدء المكالمة
  if (window._googleMapsKey && !mapsLoaded) loadGoogleMaps(window._googleMapsKey);

  // Show overlay
  callOverlay.classList.remove("hidden");
  callBtn.classList.add("in-call");
  callStatus.textContent = "جارٍ الاتصال...";
  callCards.innerHTML = "";
  callMessages.innerHTML = "";
  callWave.classList.add("hidden");
  callMicInd.classList.add("hidden");
  callRings.classList.remove("hidden");

  // Connect WebSocket
  callWs = new WebSocket(`${WS_BASE}/ws/call/${callSessionId}`);
  callWs.binaryType = "arraybuffer";

  callWs.onopen = () => {
    callStatus.textContent = "جارٍ التحضير...";
    callRings.classList.remove("hidden");
    startCallMic();
  };

  callWs.onmessage = (evt) => {
    if (evt.data instanceof ArrayBuffer) {
      // Raw PCM audio from Gemini — play it
      playPcmChunk(evt.data);
      callWave.classList.remove("hidden");
      callMicInd.classList.add("hidden");
    } else {
      const msg = JSON.parse(evt.data);
      handleCallMessage(msg);
    }
  };

  callWs.onerror = (e) => {
    console.error("[callWs] error:", e);
    callStatus.textContent = "خطأ في الاتصال";
  };

  callWs.onclose = (e) => {
    console.warn("[callWs] closed — code:", e.code, "reason:", e.reason);
    callStatus.textContent = "انتهت المكالمة";
    stopCallMic();
  };
}

// ── End call ────────────────────────────────────────────────────
function endCall() {
  if (callWs) {
    callWs.send(JSON.stringify({ type: "end_call" }));
    callWs.close();
    callWs = null;
  }
  stopCallMic();
  callOverlay.classList.add("hidden");
  callBtn.classList.remove("in-call");
  callWave.classList.add("hidden");
  callMicInd.classList.add("hidden");
}

// ── Handle JSON messages from backend ──────────────────────────
function handleCallMessage(msg) {
  switch (msg.type) {
    case "connected":
      break;

    case "ready":
      callStatus.textContent = "قل \"مرحبا\" للبدء";
      callRings.classList.add("hidden");
      callMicInd.classList.remove("hidden");
      // بعد 3 ثوان ارجع للحالة العادية
      setTimeout(() => {
        callStatus.textContent = "متصل — شحني معك";
        callMicInd.classList.add("hidden");
      }, 3000);
      break;

    case "transcript":
      appendCallMsg(msg.text, "ai");
      callWave.classList.remove("hidden");
      callMicInd.classList.add("hidden");
      break;

    case "user_transcript":
      appendCallMsg(msg.text, "user");
      callMicInd.classList.remove("hidden");
      callWave.classList.add("hidden");
      break;

    case "show_map":
      callWave.classList.add("hidden");
      if (msg.hint_text) appendCallMsg(msg.hint_text, "ai");
      renderCallMapCard(msg);
      break;

    case "show_unit_options":
      callWave.classList.add("hidden");
      renderCallUnitCard(msg);
      break;

    case "show_weight_options":
      callWave.classList.add("hidden");
      renderCallWeightCard(msg);
      break;

    case "show_shipping_options":
      callWave.classList.add("hidden");
      renderCallShippingCard(msg);
      break;

    case "show_schedule_picker":
      callWave.classList.add("hidden");
      renderCallScheduleCard(msg);
      break;

    case "complete_order":
      handleCallComplete(msg);
      break;

    case "order_saved":
      // طلب جزئي — احفظ الطلب الأول والمكالمة مستمرة
      callSavedOrders.push(msg.order);
      appendCallMsg("تم حفظ الطلب الأول ✓ الآن نكمّل الطلب الثاني...", "ai");
      break;

    case "error":
      callStatus.textContent = "خطأ: " + msg.message;
      break;
  }
}

// ── Send function response back to Gemini ──────────────────────
function sendFunctionResponse(callId, name, result) {
  if (callWs && callWs.readyState === WebSocket.OPEN) {
    callWs.send(JSON.stringify({
      type: "function_response",
      call_id: callId,
      name: name,
      result: result,
    }));
  }
}

// ── Microphone → PCM 16kHz → WebSocket ───────────────────────
async function startCallMic() {
  try {
    callMicStream = await navigator.mediaDevices.getUserMedia({ audio: {
      sampleRate: 16000,
      channelCount: 1,
      echoCancellation: true,
      noiseSuppression: true,
    }});

    callAudioCtx = new AudioContext({ sampleRate: 16000 });
    const source = callAudioCtx.createMediaStreamSource(callMicStream);

    // ScriptProcessor as fallback (AudioWorklet needs HTTPS/localhost in some browsers)
    const bufferSize = 4096;
    callScriptProc = callAudioCtx.createScriptProcessor(bufferSize, 1, 1);
    callScriptProc.onaudioprocess = (e) => {
      if (!callWs || callWs.readyState !== WebSocket.OPEN) return;
      const float32 = e.inputBuffer.getChannelData(0);
      const int16 = float32ToInt16(float32);
      callWs.send(int16.buffer);
      // Show mic indicator while user is talking
      const rms = Math.sqrt(float32.reduce((s, x) => s + x * x, 0) / float32.length);
      if (rms > 0.01) {
        callMicInd.classList.remove("hidden");
        callWave.classList.add("hidden");
      }
    };

    source.connect(callScriptProc);
    callScriptProc.connect(callAudioCtx.destination);
  } catch (err) {
    callStatus.textContent = "تعذّر الوصول للميكروفون";
  }
}

function stopCallMic() {
  if (callScriptProc) { callScriptProc.disconnect(); callScriptProc = null; }
  if (callAudioCtx)   { callAudioCtx.close(); callAudioCtx = null; }
  if (callMicStream)  { callMicStream.getTracks().forEach(t => t.stop()); callMicStream = null; }
}

function float32ToInt16(buffer) {
  const out = new Int16Array(buffer.length);
  for (let i = 0; i < buffer.length; i++) {
    const s = Math.max(-1, Math.min(1, buffer[i]));
    out[i] = s < 0 ? s * 0x8000 : s * 0x7FFF;
  }
  return out;
}

// ── Play PCM 24kHz audio from Gemini ─────────────────────────
// Gemini Live returns PCM 24kHz 16-bit mono
let callPlayCtx = null;

function playPcmChunk(arrayBuffer) {
  if (!callPlayCtx) callPlayCtx = new AudioContext({ sampleRate: 24000 });
  if (callPlayCtx.state === "suspended") callPlayCtx.resume();

  try {
    const int16 = new Int16Array(arrayBuffer);
    const float32 = new Float32Array(int16.length);
    for (let i = 0; i < int16.length; i++) {
      float32[i] = int16[i] / 32768.0;
    }
    const audioBuffer = callPlayCtx.createBuffer(1, float32.length, 24000);
    audioBuffer.copyToChannel(float32, 0);
    callAudioQueue.push(audioBuffer);
    if (!callPlaying) drainAudioQueue();
  } catch (err) {
    console.error("[playPcmChunk] error:", err);
  }
}

function drainAudioQueue() {
  if (callAudioQueue.length === 0) { callPlaying = false; return; }
  callPlaying = true;
  const buf = callAudioQueue.shift();
  const src = callPlayCtx.createBufferSource();
  src.buffer = buf;
  src.connect(callPlayCtx.destination);
  src.onended = drainAudioQueue;
  src.start();
}

// ── Interactive cards during call ─────────────────────────────

function renderCallMapCard(msg) {
  const field   = msg.field;
  const address = msg.address;
  const callId  = msg.call_id;
  const label   = FIELD_LABELS[field] || field;

  console.log("[renderCallMapCard] field:", field, "address:", address, "mapsLoaded:", mapsLoaded, "key:", window._googleMapsKey ? "present" : "MISSING");

  const wrap = document.createElement("div");
  wrap.className = "chat-card map-card";
  wrap.innerHTML = `
    <div class="card-label">${label}: ${address}</div>
    <div class="map-notice">حدد الموقع بدقة على الخريطة</div>
    <div class="map-container" style="height:220px;border-radius:10px;"></div>
    <div class="map-chosen-address"></div>
    <div class="card-actions">
      <button class="btn-submit-address btn-primary-sm" disabled>تأكيد الموقع</button>
    </div>
  `;
  callCards.appendChild(wrap);

  const mapEl    = wrap.querySelector(".map-container");
  const addrEl   = wrap.querySelector(".map-chosen-address");
  const submitBtn= wrap.querySelector(".btn-submit-address");
  let chosenLat, chosenLng, chosenAddr;

  function doInit() {
    console.log("[renderCallMapCard] doInit — google.maps available:", typeof google !== "undefined");
    const defaultCoords = { lat: 24.7136, lng: 46.6753 }; // الرياض
    const map = new google.maps.Map(mapEl, {
      center: defaultCoords, zoom: 13,
      mapTypeControl: false, streetViewControl: false,
    });
    const marker = new google.maps.Marker({ map, position: defaultCoords, draggable: true });
    const geocoder = new google.maps.Geocoder();

    function updateFromLatLng(latlng) {
      chosenLat = latlng.lat(); chosenLng = latlng.lng();
      geocoder.geocode({ location: latlng }, (results, status) => {
        chosenAddr = (status === "OK" && results[0]) ? results[0].formatted_address : `${chosenLat.toFixed(5)}, ${chosenLng.toFixed(5)}`;
        addrEl.textContent = chosenAddr;
        submitBtn.disabled = false;
      });
    }

    map.addListener("click", (e) => { marker.setPosition(e.latLng); updateFromLatLng(e.latLng); });
    marker.addListener("dragend", (e) => updateFromLatLng(e.latLng));

    // Geocode the address
    geocoder.geocode({ address: address + "، السعودية" }, (results, status) => {
      console.log("[renderCallMapCard] geocode status:", status);
      if (status === "OK" && results[0]) {
        const loc = results[0].geometry.location;
        map.setCenter(loc); map.setZoom(15);
        marker.setPosition(loc);
        updateFromLatLng(loc);
      }
    });
  }

  if (mapsLoaded) {
    doInit();
  } else {
    // حمّل Maps إذا كان المفتاح متاحاً
    if (window._googleMapsKey) loadGoogleMaps(window._googleMapsKey);
    pendingMapInits.push(doInit);
  }

  submitBtn.addEventListener("click", () => {
    submitBtn.disabled = true;
    sendFunctionResponse(callId, "show_map", {
      field, lat: chosenLat, lng: chosenLng, address: chosenAddr,
    });
    wrap.querySelector(".map-notice").textContent = "✓ تم تأكيد الموقع";
    submitBtn.textContent = "تم ✓";
  });
}

function renderCallUnitCard(msg) {
  const units  = msg.units || [];
  const callId = msg.call_id;

  const wrap = document.createElement("div");
  wrap.className = "chat-card";
  wrap.innerHTML = `<div class="card-label">اختر وحدة البضاعة</div><div class="choice-buttons-row"></div>`;
  const row = wrap.querySelector(".choice-buttons-row");
  units.forEach(u => {
    const btn = document.createElement("button");
    btn.className = "choice-btn";
    btn.textContent = u;
    btn.addEventListener("click", () => {
      sendFunctionResponse(callId, "show_unit_options", { selected_unit: u });
      row.querySelectorAll(".choice-btn").forEach(b => b.disabled = true);
      btn.style.borderColor = "var(--primary)";
      btn.style.background  = "var(--primary-light)";
    });
    row.appendChild(btn);
  });
  callCards.appendChild(wrap);
}

function renderCallWeightCard(msg) {
  const callId = msg.call_id;
  const OPTIONS = [
    { label: "صغير",   desc: "أقل من 5 كجم",   val: "أقل من 5 كجم" },
    { label: "متوسط",  desc: "5 - 20 كجم",      val: "5-20 كجم" },
    { label: "كبير",   desc: "أكثر من 20 كجم",  val: "أكثر من 20 كجم" },
  ];

  const wrap = document.createElement("div");
  wrap.className = "chat-card";
  wrap.innerHTML = `<div class="card-label">تقدير الوزن</div><div class="choice-buttons-row"></div>`;
  const row = wrap.querySelector(".choice-buttons-row");
  OPTIONS.forEach(o => {
    const btn = document.createElement("button");
    btn.className = "choice-btn weight-btn";
    btn.innerHTML = `<strong>${o.label}</strong><span>${o.desc}</span>`;
    btn.addEventListener("click", () => {
      sendFunctionResponse(callId, "show_weight_options", { selected_weight: o.val });
      row.querySelectorAll(".choice-btn").forEach(b => b.disabled = true);
      btn.style.borderColor = "var(--primary)";
    });
    row.appendChild(btn);
  });
  callCards.appendChild(wrap);
}

function renderCallShippingCard(msg) {
  const callId = msg.call_id;
  const OPTIONS = [
    { label: "سريع",   desc: "توصيل في نفس اليوم أو اليوم التالي", val: "سريع" },
    { label: "مجدول",  desc: "حدد موعداً محدداً للاستلام",          val: "مجدول" },
  ];

  const wrap = document.createElement("div");
  wrap.className = "chat-card";
  wrap.innerHTML = `<div class="card-label">نوع الشحن</div><div class="choice-buttons-row"></div>`;
  const row = wrap.querySelector(".choice-buttons-row");
  OPTIONS.forEach(o => {
    const btn = document.createElement("button");
    btn.className = "choice-btn";
    btn.innerHTML = `<strong>${o.label}</strong><span>${o.desc}</span>`;
    btn.addEventListener("click", () => {
      sendFunctionResponse(callId, "show_shipping_options", { selected_shipping: o.val });
      row.querySelectorAll(".choice-btn").forEach(b => b.disabled = true);
      btn.style.borderColor = "var(--primary)";
      if (o.val === "مجدول") renderCallScheduleCard({ call_id: callId + "_sched" });
    });
    row.appendChild(btn);
  });
  callCards.appendChild(wrap);
}

function renderCallScheduleCard(msg) {
  const callId = msg.call_id;
  const tpl = document.getElementById("tpl-schedule-card");
  const card = tpl.content.cloneNode(true).firstElementChild;
  const dateInput = card.querySelector(".schedule-date");
  const timeInput = card.querySelector(".schedule-time");
  const confirmBtn= card.querySelector(".btn-confirm-schedule");

  const today = new Date().toISOString().split("T")[0];
  dateInput.min = today;
  dateInput.value = today;

  function checkReady() { confirmBtn.disabled = !dateInput.value || !timeInput.value; }
  dateInput.addEventListener("change", checkReady);
  timeInput.addEventListener("change", checkReady);

  confirmBtn.addEventListener("click", () => {
    const text = `${dateInput.value} - ${timeInput.value}`;
    sendFunctionResponse(callId, "show_schedule_picker", { scheduled_time: text });
    confirmBtn.disabled = true;
    confirmBtn.textContent = "تم ✓";
  });

  callCards.appendChild(card);
}

async function handleCallComplete(msg) {
  const order = msg.order || {};
  sendFunctionResponse(msg.call_id, "complete_order", { result: "done" });

  setTimeout(() => {
    endCall();
    const allOrders = [...callSavedOrders, order].filter(o => o && Object.keys(o).length > 0);
    callSavedOrders = [];
    if (allOrders.length > 0) showSummary(allOrders);
  }, 3000);
}
