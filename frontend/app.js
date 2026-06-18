const API_BASE = "http://192.168.68.51:8000/api";

// ─── State ───────────────────────────────────────────────────────────────────
const state = {
  sessionId: null,
  order: null,
  missingGroups: [],
  mediaRecorder: null,
  audioChunks: [],
  isRecording: false,
  pendingLocationField: null,
  pendingLocationChecks: [],
  map: null,
  mapMarker: null,
  confirmedLatLng: null,
  selectedUnit: null,
  _notesAsked: false,
  _cityLat: null,
  _cityLng: null,
};

// ─── DOM refs ─────────────────────────────────────────────────────────────────
const $ = id => document.getElementById(id);
const screens = {
  initial: $("screen-initial"),
  questions: $("screen-questions"),
  map: $("screen-map"),
  notes: $("screen-notes"),
  review: $("screen-review"),
  success: $("screen-success"),
};

// ─── Screen management ───────────────────────────────────────────────────────
function showScreen(name) {
  Object.values(screens).forEach(s => { s.classList.remove("active"); s.classList.add("hidden"); });
  screens[name].classList.remove("hidden");
  screens[name].classList.add("active");
}

// ─── Error display ───────────────────────────────────────────────────────────
function showError(msg, elementId = "error-msg") {
  const el = $(elementId);
  if (!el) return;
  el.textContent = msg;
  el.classList.remove("hidden");
  setTimeout(() => el.classList.add("hidden"), 6000);
}

// ─── Loading state ───────────────────────────────────────────────────────────
function setLoading(buttonId, loading) {
  const btn = $(buttonId);
  if (!btn) return;
  btn.disabled = loading;
  btn.textContent = loading ? "جارٍ المعالجة..." : btn.dataset.originalText || btn.textContent;
  if (!btn.dataset.originalText && !loading) return;
  if (!btn.dataset.originalText) btn.dataset.originalText = btn.textContent;
}

// ─── MediaRecorder ───────────────────────────────────────────────────────────
async function startRecording(micBtnId, statusId) {
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    state.audioChunks = [];
    state.mediaRecorder = new MediaRecorder(stream, { mimeType: "audio/webm" });
    state.mediaRecorder.ondataavailable = e => state.audioChunks.push(e.data);
    state.mediaRecorder.start();
    state.isRecording = true;
    $(micBtnId).classList.add("recording");
    if (statusId) $(statusId).classList.remove("hidden");
  } catch {
    showError("تعذّر الوصول للميكروفون. تأكد من منح الإذن.");
  }
}

function stopRecording(micBtnId, statusId) {
  return new Promise(resolve => {
    state.mediaRecorder.onstop = () => {
      const blob = new Blob(state.audioChunks, { type: "audio/webm" });
      state.isRecording = false;
      $(micBtnId).classList.remove("recording");
      if (statusId) $(statusId).classList.add("hidden");
      resolve(blob);
    };
    state.mediaRecorder.stop();
    state.mediaRecorder.stream.getTracks().forEach(t => t.stop());
  });
}

// ─── API calls ───────────────────────────────────────────────────────────────
async function apiTranscribeOnly(audioBlob) {
  const form = new FormData();
  form.append("audio", audioBlob, "audio.webm");
  const res = await fetch(`${API_BASE}/transcribe-only`, { method: "POST", body: form });
  if (!res.ok) throw new Error("تعذّر تحويل الصوت. حاول مرة أخرى أو اكتب يدوياً.");
  const data = await res.json();
  return data.text;
}

async function apiTranscribeAndExtract(audioBlob) {
  const form = new FormData();
  form.append("audio", audioBlob, "audio.webm");
  const res = await fetch(`${API_BASE}/transcribe-and-extract`, { method: "POST", body: form });
  if (!res.ok) throw new Error((await res.json()).detail || "خطأ في الخادم");
  return res.json();
}

async function apiTranscribeText(text) {
  const form = new FormData();
  form.append("text_only", text);
  // الـ backend يقبل نص مباشرة عبر endpoint مختلف
  const res = await fetch(`${API_BASE}/extract-text`, { method: "POST", body: form });
  if (!res.ok) throw new Error((await res.json()).detail || "خطأ في الخادم");
  return res.json();
}

async function apiResetUnit() {
  const form = new FormData();
  form.append("session_id", state.sessionId);
  form.append("reset_unit", "true");
  const res = await fetch(`${API_BASE}/answer`, { method: "POST", body: form });
  if (!res.ok) throw new Error((await res.json()).detail || "خطأ في الخادم");
  return res.json();
}

async function apiAnswer({ text, audio, selectedUnit, selectedWeight, confirmedLocation, locationField }) {
  const form = new FormData();
  form.append("session_id", state.sessionId);
  if (text) form.append("answer_text", text);
  if (audio) form.append("audio", audio, "audio.webm");
  if (selectedUnit) form.append("selected_unit", selectedUnit);
  if (selectedWeight) form.append("selected_weight", selectedWeight);
  if (confirmedLocation) form.append("confirmed_location", confirmedLocation);
  if (locationField) form.append("location_field", locationField);
  const res = await fetch(`${API_BASE}/answer`, { method: "POST", body: form });
  if (!res.ok) throw new Error((await res.json()).detail || "خطأ في الخادم");
  return res.json();
}

// ─── Process API response ─────────────────────────────────────────────────────
function processResponse(data) {
  state.sessionId = data.session_id;
  state.order = data.order;
  state.missingGroups = data.missing_groups || [];

  if (data.complete) {
    // لو الملاحظات فارغة نسأل عنها مرة واحدة قبل المراجعة
    if (state.order.notes === null && !state._notesAsked) {
      state._notesAsked = true;
      showNotesScreen();
      return;
    }
    showReviewScreen();
    return;
  }

  // فحص العناوين — نخزن كل العناوين المعلقة ونعالجها بالترتيب
  if (data.location_checks) {
    state.pendingLocationChecks = Object.entries(data.location_checks);
    const handled = handleNextLocationCheck();
    if (handled) return;
  }

  showQuestionScreen(data);
}

// ─── Question screen ──────────────────────────────────────────────────────────
function showQuestionScreen(data) {
  showScreen("questions");

  const totalFields = 12; // 12 حقل إلزامي (بدون notes الاختياري)
  const filledFields = Object.values(state.order).filter(v => v !== null).length;
  $("progress-fill").style.width = `${Math.round((filledFields / totalFields) * 100)}%`;

  const group = data.next_question;
  if (!group) return;

  $("question-text").textContent = group.question;
  $("unit-options").classList.add("hidden");
  $("shipping-options").classList.add("hidden");
  $("weight-estimate-options").classList.add("hidden");
  $("dimensions-input").classList.add("hidden");
  $("answer-area").classList.remove("hidden");

  document.querySelectorAll(".weight-btn").forEach(b => b.classList.remove("selected"));

  if (group.group_id === "shipping") {
    $("answer-area").classList.add("hidden");
    $("shipping-options").classList.remove("hidden");

  } else if (group.group_id === "goods_unit" && data.unit_suggestions?.length) {
    $("answer-area").classList.add("hidden");
    $("unit-options").classList.remove("hidden");
    const grid = $("unit-options");
    grid.innerHTML = "";
    data.unit_suggestions.forEach(unit => {
      const btn = document.createElement("button");
      btn.className = "option-btn";
      btn.textContent = unit;
      btn.dataset.value = unit;
      btn.onclick = () => submitUnit(unit);
      grid.appendChild(btn);
    });

  } else if (group.weight_mode === "dimensions" && group.missing_fields?.includes("goods_weight")) {
    // وحدة حجمية — نعرض حقول الأبعاد
    $("answer-area").classList.add("hidden");
    $("dimensions-input").classList.remove("hidden");
    $("dim-length").value = "";
    $("dim-width").value = "";
    $("dim-height").value = "";
    $("dim-volume-preview").textContent = "";

  } else if (group.weight_mode === "estimate" && group.missing_fields?.includes("goods_weight")) {
    $("answer-area").classList.add("hidden");
    $("weight-estimate-options").classList.remove("hidden");
  }

  $("answer-input").value = "";
}

function selectUnit(unit) {
  document.querySelectorAll("#unit-options .option-btn").forEach(b => b.classList.remove("selected"));
  event.target.classList.add("selected");
  state.selectedUnit = unit;
}

async function submitUnit(unit) {
  document.querySelectorAll("#unit-options .option-btn").forEach(b => b.classList.remove("selected"));
  event.target.classList.add("selected");
  try {
    const data = await apiAnswer({ selectedUnit: unit });
    state.selectedUnit = null;
    processResponse(data);
  } catch (e) {
    showError(e.message);
  }
}

// ─── Location checks queue ────────────────────────────────────────────────────
function handleNextLocationCheck() {
  if (!state.pendingLocationChecks || state.pendingLocationChecks.length === 0) return false;

  const [field, info] = state.pendingLocationChecks.shift();

  if (info.status === "not_found" || info.type === "refine_location") {
    // لو عندنا إحداثيات المدينة من Places نفتح عليها مباشرة
    const cityLat = info.place?.lat || null;
    const cityLng = info.place?.lng || null;
    showMapScreen(field, info.message, true, cityLat, cityLng);
    return true;
  }

  if (info.status === "found") {
    const address = info.place.formatted_address || "";
    const isGeneral = address.split(",").length <= 2;
    if (isGeneral) {
      // عنوان عام — نفتح الخريطة على المدينة مباشرة
      showMapScreen(
        field,
        `أين بالضبط في ${info.place.name || address}؟`,
        true,
        info.place.lat,
        info.place.lng
      );
    } else {
      showMapConfirm(field, info.place);
    }
    return true;
  }

  return handleNextLocationCheck();
}

// ─── Map screen ───────────────────────────────────────────────────────────────
function showMapScreen(field, message, showMap = true, cityLat = null, cityLng = null) {
  state.pendingLocationField = field;
  state.confirmedLatLng = null;
  state._cityLat = cityLat;
  state._cityLng = cityLng;

  $("map-question").textContent = message;
  $("map-address-input").value = "";
  $("map-selected-address").textContent = "";
  $("btn-confirm-location").disabled = true;
  $("btn-submit-address").disabled = true;

  // نبدأ بوضع الإدخال
  $("map-input-mode").classList.remove("hidden");
  $("map-picker-mode").classList.add("hidden");

  showScreen("map");
}

function showMapConfirm(field, place) {
  state.pendingLocationField = field;
  state._cityLat = place.lat;
  state._cityLng = place.lng;

  $("map-question").textContent = "تأكيد موقع التسليم";
  $("map-address-input").value = place.formatted_address;
  $("map-selected-address").textContent = place.formatted_address;
  $("btn-submit-address").disabled = false;
  $("btn-confirm-location").disabled = false;
  state.confirmedLatLng = { lat: place.lat, lng: place.lng, address: place.formatted_address };

  $("map-input-mode").classList.remove("hidden");
  $("map-picker-mode").classList.add("hidden");

  showScreen("map");
}

function openMapPicker() {
  $("map-input-mode").classList.add("hidden");
  $("map-picker-mode").classList.remove("hidden");

  const lat = state._cityLat || 24.7136;
  const lng = state._cityLng || 46.6753;
  const zoom = (state._cityLat) ? 11 : 6;

  if (window.google) initMap(lat, lng, zoom);
}

function initMap(lat, lng, zoom) {
  const mapEl = $("map-container");
  state.map = new google.maps.Map(mapEl, {
    center: { lat, lng },
    zoom: zoom || 11,
    mapTypeControl: false,
  });

  const geocoder = new google.maps.Geocoder();

  state.map.addListener("click", e => {
    const { lat: latVal, lng: lngVal } = e.latLng.toJSON();
    if (state.mapMarker) state.mapMarker.setMap(null);
    state.mapMarker = new google.maps.Marker({ position: { lat: latVal, lng: lngVal }, map: state.map });

    geocoder.geocode({ location: { lat: latVal, lng: lngVal }, language: "ar" }, (results, status) => {
      if (status === "OK" && results[0]) {
        const address = results[0].formatted_address;
        $("map-selected-address").textContent = address;
        state.confirmedLatLng = { lat: latVal, lng: lngVal, address };
        $("btn-confirm-location").disabled = false;
      }
    });
  });
}

// أحداث شاشة الخريطة
$("btn-open-map").addEventListener("click", () => openMapPicker());

$("btn-back-to-input").addEventListener("click", () => {
  $("map-input-mode").classList.remove("hidden");
  $("map-picker-mode").classList.add("hidden");
});

$("map-address-input").addEventListener("input", () => {
  $("btn-submit-address").disabled = $("map-address-input").value.trim() === "";
});

// حساب المسافة بين نقطتين بالكيلومتر (Haversine)
function distanceKm(lat1, lng1, lat2, lng2) {
  const R = 6371;
  const dLat = (lat2 - lat1) * Math.PI / 180;
  const dLng = (lng2 - lng1) * Math.PI / 180;
  const a = Math.sin(dLat / 2) ** 2 +
    Math.cos(lat1 * Math.PI / 180) * Math.cos(lat2 * Math.PI / 180) * Math.sin(dLng / 2) ** 2;
  return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
}

// فتح الخريطة مباشرة على المدينة المستخرجة مع رسالة خطأ
function openMapWithError(msg) {
  $("map-question").textContent = msg;
  $("map-input-mode").classList.add("hidden");
  $("map-picker-mode").classList.remove("hidden");
  const lat = state._cityLat || 24.7136;
  const lng = state._cityLng || 46.6753;
  const zoom = state._cityLat ? 11 : 6;
  if (window.google) initMap(lat, lng, zoom);
}

// تأكيد عبر النص — نبحث في Google ونتحقق أن النتيجة داخل نطاق المنطقة المستخرجة
$("btn-submit-address").addEventListener("click", async () => {
  const text = $("map-address-input").value.trim();
  if (!text) return;
  setLoading("btn-submit-address", true);

  if (window.google) {
    const geocoder = new google.maps.Geocoder();
    geocoder.geocode({ address: text + " السعودية", language: "ar" }, (results, status) => {
      setLoading("btn-submit-address", false);
      if (status === "OK" && results[0]) {
        const loc = results[0].geometry.location;
        const resLat = loc.lat();
        const resLng = loc.lng();

        // تحقق أن النتيجة داخل 100كم من المدينة المستخرجة
        if (state._cityLat && state._cityLng) {
          const dist = distanceKm(state._cityLat, state._cityLng, resLat, resLng);
          if (dist > 100) {
            // خارج النطاق — نفتح الخريطة على المدينة الصحيحة
            openMapWithError("تعذّر التحقق من العنوان. حدّد الموقع على الخريطة");
            return;
          }
        }

        const address = results[0].formatted_address;
        state.confirmedLatLng = { lat: resLat, lng: resLng, address };
        // نفتح الخريطة على النتيجة للتأكيد
        $("map-input-mode").classList.add("hidden");
        $("map-picker-mode").classList.remove("hidden");
        $("map-selected-address").textContent = address;
        $("btn-confirm-location").disabled = false;
        initMap(resLat, resLng, 15);
        if (state.mapMarker) state.mapMarker.setMap(null);
        state.mapMarker = new google.maps.Marker({ position: { lat: resLat, lng: resLng }, map: state.map });
      } else {
        // ما لقى نتيجة — نفتح الخريطة مباشرة على المدينة المستخرجة
        openMapWithError("تعذّر التحقق من العنوان. حدّد الموقع على الخريطة");
      }
    });
  } else {
    setLoading("btn-submit-address", false);
    confirmAddressAndContinue(text);
  }
});

async function confirmAddressAndContinue(address) {
  try {
    const data = await apiAnswer({
      confirmedLocation: address,
      locationField: state.pendingLocationField,
    });
    state.sessionId = data.session_id;
    state.order = data.order;
    state.missingGroups = data.missing_groups || [];
    const handled = handleNextLocationCheck();
    if (!handled) {
      if (data.complete) showReviewScreen();
      else showQuestionScreen(data);
    }
  } catch (e) {
    showError(e.message);
  }
}

// ─── Notes screen (اختياري) ───────────────────────────────────────────────────
function showNotesScreen() {
  showScreen("notes");
}

// ─── Review screen ────────────────────────────────────────────────────────────
function showReviewScreen() {
  showScreen("review");
  const o = state.order;
  const sections = [
    {
      title: "المرسل",
      rows: [
        ["الاسم", o.sender_name],
        ["الجوال", o.sender_phone],
        ["الموقع", o.sender_location],
      ],
    },
    {
      title: "المستلم",
      rows: [
        ["الاسم", o.receiver_name],
        ["الجوال", o.receiver_phone],
        ["الموقع", o.receiver_location],
      ],
    },
    {
      title: "البضاعة",
      rows: [
        ["النوع", o.goods_type],
        ["الوصف", o.goods_description],
        ["الوحدة", o.goods_unit],
        ["الوزن", o.goods_weight || null],
        ["القيمة", o.goods_value ? `${o.goods_value} ريال` : null],
      ],
    },
    {
      title: "الشحن",
      rows: [["النوع", o.shipping_type]],
    },
    ...(o.notes ? [{
      title: "ملاحظات",
      rows: [["ملاحظات", o.notes]],
    }] : []),
  ];

  $("review-content").innerHTML = sections.map(s => `
    <div class="review-section">
      <h3>${s.title}</h3>
      ${s.rows.map(([label, val]) => `
        <div class="review-row">
          <span class="review-label">${label}</span>
          <span class="review-value">${val || "—"}</span>
        </div>
      `).join("")}
    </div>
  `).join("");
}

// ─── Event listeners ──────────────────────────────────────────────────────────

// الميكروفون الأول
$("btn-mic").addEventListener("click", async () => {
  if (!state.isRecording) {
    await startRecording("btn-mic", "recording-status");
  } else {
    $("btn-mic").disabled = true;
    try {
      const blob = await stopRecording("btn-mic", "recording-status");
      const transcribed = await apiTranscribeOnly(blob);
      $("text-input").value = transcribed;
      $("text-input").focus();
    } catch (e) {
      showError(e.message);
    } finally {
      $("btn-mic").disabled = false;
    }
  }
});

// إرسال النص
$("btn-submit-text").addEventListener("click", async () => {
  const text = $("text-input").value.trim();
  if (!text) return;
  setLoading("btn-submit-text", true);
  try {
    const data = await apiTranscribeText(text);
    processResponse(data);
  } catch (e) {
    showError(e.message);
  } finally {
    setLoading("btn-submit-text", false);
  }
});

// ميكروفون الأسئلة
$("btn-answer-mic").addEventListener("click", async () => {
  if (!state.isRecording) {
    await startRecording("btn-answer-mic", null);
  } else {
    $("btn-answer-mic").disabled = true;
    try {
      const blob = await stopRecording("btn-answer-mic", null);
      const transcribed = await apiTranscribeOnly(blob);
      $("answer-input").value = transcribed;
      $("answer-input").focus();
    } catch (e) {
      showError(e.message);
    } finally {
      $("btn-answer-mic").disabled = false;
    }
  }
});

// إرسال إجابة نصية
$("btn-send-answer").addEventListener("click", async () => {
  // لو شاشة الأبعاد مفتوحة
  if (!$("dimensions-input").classList.contains("hidden")) {
    const l = parseFloat($("dim-length").value);
    const w = parseFloat($("dim-width").value);
    const h = parseFloat($("dim-height").value);
    if (!l || !w || !h) { showError("أدخل الأبعاد الثلاثة"); return; }
    const dimText = `${l}م × ${w}م × ${h}م`;
    setLoading("btn-send-answer", true);
    try {
      const data = await apiAnswer({ selectedWeight: dimText });
      processResponse(data);
    } catch (e) {
      showError(e.message);
    } finally {
      setLoading("btn-send-answer", false);
    }
    return;
  }

  const text = $("answer-input").value.trim();
  if (!text && !state.selectedUnit) return;
  setLoading("btn-send-answer", true);
  try {
    const data = await apiAnswer({ text: text || undefined, selectedUnit: state.selectedUnit || undefined });
    state.selectedUnit = null;
    processResponse(data);
  } catch (e) {
    showError(e.message);
  } finally {
    setLoading("btn-send-answer", false);
  }
});

// زر تغيير الوحدة — يمسح goods_unit من الـ backend ويرجع لشاشة الوحدات
$("btn-change-unit").addEventListener("click", async () => {
  try {
    const data = await apiResetUnit();
    processResponse(data);
  } catch (e) {
    showError(e.message);
  }
});

// حقول الأبعاد — حساب الحجم لحظياً
["dim-length", "dim-width", "dim-height"].forEach(id => {
  $(id).addEventListener("input", () => {
    const l = parseFloat($("dim-length").value) || 0;
    const w = parseFloat($("dim-width").value) || 0;
    const h = parseFloat($("dim-height").value) || 0;
    if (l > 0 && w > 0 && h > 0) {
      const vol = (l * w * h).toFixed(2);
      $("dim-volume-preview").textContent = `الحجم = ${vol} م³`;
    } else {
      $("dim-volume-preview").textContent = "";
    }
  });
});


// أزرار الوزن التقديري — ترسل مباشرة بدون Gemini
document.querySelectorAll(".weight-btn").forEach(btn => {
  btn.addEventListener("click", async () => {
    document.querySelectorAll(".weight-btn").forEach(b => b.classList.remove("selected"));
    btn.classList.add("selected");
    try {
      const data = await apiAnswer({ selectedWeight: btn.dataset.value });
      processResponse(data);
    } catch (e) {
      showError(e.message);
    }
  });
});

// خيارات الشحن
document.querySelectorAll("#shipping-options .option-btn").forEach(btn => {
  btn.addEventListener("click", async () => {
    setLoading("btn-send-answer", true);
    try {
      const data = await apiAnswer({ text: btn.dataset.value });
      processResponse(data);
    } catch (e) {
      showError(e.message);
    } finally {
      setLoading("btn-send-answer", false);
    }
  });
});

// تأكيد الموقع من الخريطة
$("btn-confirm-location").addEventListener("click", async () => {
  if (!state.confirmedLatLng) return;
  setLoading("btn-confirm-location", true);
  try {
    await confirmAddressAndContinue(state.confirmedLatLng.address);
  } catch (e) {
    showError(e.message);
  } finally {
    setLoading("btn-confirm-location", false);
  }
});

// تخطي الملاحظات
$("btn-skip-notes").addEventListener("click", () => {
  showReviewScreen();
});

// حفظ الملاحظات والمتابعة
$("btn-save-notes").addEventListener("click", async () => {
  const notes = $("notes-input").value.trim();
  if (notes) {
    state.order.notes = notes;
  }
  showReviewScreen();
});

// تأكيد الطلب النهائي
$("btn-confirm-order").addEventListener("click", async () => {
  // هنا يتم إرسال state.order لـ API الحالية لشحنة
  $("order-number").textContent = `رقم الطلب: ${state.sessionId.slice(0, 8).toUpperCase()}`;
  showScreen("success");
});

// تعديل الطلب — يرجع لشاشة الأسئلة
$("btn-edit").addEventListener("click", () => {
  showScreen("questions");
  showQuestionScreen({ next_question: state.missingGroups[0] || null, unit_suggestions: [] });
});
