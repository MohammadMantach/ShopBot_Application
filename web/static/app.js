const state = {
  channel: "whatsapp",
  sessionId: null,
  phone: "+15551230001",
  shopId: "aura",
  callLive: false,
  callBusy: false,
  recognition: null,
  speaking: false,
  language: "en",
  ttsLang: "en-US",
  /** Locked for the whole Call: "ar" | "en" — never swap Salma/Jenny mid-call */
  callVoiceLock: null,
  holdTalk: false,
  silenceTimer: null,
  voicesReady: false,
  lastStillThere: null,
  audioEl: null,
  speakSeq: 0,
  ttsAbort: null,
  lastBotSpeech: "",
  lastBotSpeechAt: 0,
  greetedOnCall: false,
  fillerTimer: null,
  ttsBlobCache: {},
  callMicMuted: false,
  callRemoteMuted: false,
  customerMutedByOps: false,
  humanVoiceQueue: [],
  humanVoicePlaying: false,
  humanVoiceEl: null,
  customerVoiceRelayRec: null,
  customerVoiceRelayStream: null,
  customerVoiceRelayOn: false,
  customerVoiceRelayQueue: [],
  customerVoiceRelaySending: false,
  customerVoiceRelayTimer: null,
  customerVoiceRelayStopping: false,
  llm: { available: false, provider: "none" },
  agentMode: false,
  aiMuted: false,
  handoffId: null,
  customerView: true,
  seenMsgIds: new Set(),
  msgPoll: null,
  cart: { items: [], total: 0, count: 0 },
};

const SESSION_MAP_KEY = "shopbot_session_map_v1";
const LAST_ACTIVE_KEY = "shopbot_last_active_v1";

function sessionMapKey(shopId, phone, channel) {
  return `${shopId || "aura"}|${phone || ""}|${channel || "whatsapp"}`;
}

function loadSessionMap() {
  try {
    return JSON.parse(localStorage.getItem(SESSION_MAP_KEY) || "{}") || {};
  } catch (_) {
    return {};
  }
}

function rememberSession(sessionId, { shopId, phone, channel, handoffId } = {}) {
  if (!sessionId) return;
  const shop = shopId || state.shopId;
  const ph = phone || state.phone;
  const ch = channel || state.channel;
  const hid = handoffId != null ? handoffId : state.handoffId;
  const map = loadSessionMap();
  map[sessionMapKey(shop, ph, ch)] = {
    sessionId,
    shopId: shop,
    phone: ph,
    channel: ch,
    handoffId: hid || null,
    updatedAt: Date.now(),
  };
  try {
    localStorage.setItem(SESSION_MAP_KEY, JSON.stringify(map));
    localStorage.setItem(
      LAST_ACTIVE_KEY,
      JSON.stringify({
        sessionId,
        shopId: shop,
        phone: ph,
        channel: ch,
        handoffId: hid || null,
        updatedAt: Date.now(),
      })
    );
    // Keep Ops "selected reply" aligned with this console chat
    if (hid) {
      localStorage.setItem(
        "shopbot_ops_selected_handoff_v1",
        JSON.stringify({
          handoffId: Number(hid) || hid,
          sessionId,
          channel: ch,
          phone: ph,
          shopId: shop,
        })
      );
    }
  } catch (_) {}
}

function rememberedSessionFor(channel, { shopId, phone } = {}) {
  const map = loadSessionMap();
  return map[sessionMapKey(shopId || state.shopId, phone || state.phone, channel)] || null;
}

function lastActiveSession() {
  try {
    return JSON.parse(localStorage.getItem(LAST_ACTIVE_KEY) || "null");
  } catch (_) {
    return null;
  }
}

function clearRememberedSession(channel, { shopId, phone } = {}) {
  const map = loadSessionMap();
  const key = sessionMapKey(shopId || state.shopId, phone || state.phone, channel || state.channel);
  const dropped = map[key];
  delete map[key];
  try {
    localStorage.setItem(SESSION_MAP_KEY, JSON.stringify(map));
    const last = lastActiveSession();
    // Drop last-active if it pointed at the session we just cleared
    if (
      last &&
      (!dropped || last.sessionId === dropped.sessionId) &&
      (last.channel === (channel || state.channel) || last.channel === "call" || (channel || state.channel) === "voice") &&
      (last.shopId || "aura") === (shopId || state.shopId) &&
      (last.phone || "") === (phone || state.phone || "")
    ) {
      localStorage.removeItem(LAST_ACTIVE_KEY);
    }
  } catch (_) {}
}

/** Keep the address bar on the active session so reload restores THIS chat, not an old one. */
function syncSessionUrl() {
  try {
    const url = new URL(window.location.href);
    ["resume", "keep_history", "handoff", "customer_view"].forEach((k) => url.searchParams.delete(k));
    if (state.sessionId) url.searchParams.set("session_id", state.sessionId);
    else url.searchParams.delete("session_id");
    url.searchParams.set("channel", state.channel);
    url.searchParams.set("shop_id", state.shopId);
    if (state.phone) url.searchParams.set("phone", state.phone);
    else url.searchParams.delete("phone");
    window.history.replaceState({}, "", url.pathname + "?" + url.searchParams.toString());
  } catch (_) {}
}

const chatEl = document.getElementById("chat");
const phoneSelect = document.getElementById("phoneSelect");
const sessionInput = document.getElementById("sessionId");
const textInput = document.getElementById("textInput");
const fileInput = document.getElementById("fileInput");
const fileHint = document.getElementById("fileHint");
const voiceBox = document.getElementById("voiceBox");
const textComposer = document.getElementById("textComposer");

const demos = {
  whatsapp: [
    "Where is my order? It was due yesterday.",
    "kifak",
    "3ndak sobbat?",
    "3ndak jzden?",
    "3ndak jazme?",
    "3ndak kabbout?",
    "wein talabi?",
    "وين طلبي؟",
    "عندك أحذية؟",
    "عندك جزم؟",
    "عندك جزدان؟",
    "warjini suwar el sneaker ahmar",
    "بدي لون ثاني",
    "Send me photos of Aura Runner in red",
    "I want a refund of 250 dollars",
  ],
  sms: ["Where is order 48213?", "wein talabi", "وين طلبي", "3ndak sobbat", "Yes please"],
  voice: [
    "Where is my order?",
    "wen talabe",
    "wein talabi",
    "وين طلبي",
    "if i cant return it",
    "فيني ارجعه",
    "3ndak sobbat",
    "I want a refund of two hundred fifty dollars",
    "Can I speak to a person?",
  ],
};

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/** Light WhatsApp-safe markdown: **bold**, `code`, newlines */
function formatBubbleHtml(text) {
  let html = escapeHtml(text || "");
  html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
  html = html.replace(/`([^`]+)`/g, "<code>$1</code>");
  html = html.replace(/\n/g, "<br>");
  return html;
}

const COLOR_WORD_RE =
  /\b(black|blue|red|green|navy|white|beige|gray|grey|crimson|orange|pink|brown|purple|yellow|gold|silver)\b/i;
const COLOR_PICK_RE =
  /^(black|blue|red|green|navy|white|beige|gray|grey|crimson|orange|pink|brown|purple|yellow|gold|silver)$/i;

function colorFromLabel(label) {
  const raw = String(label || "").trim();
  if (COLOR_PICK_RE.test(raw)) return raw.toLowerCase();
  // "Aura City Tote · black" / "Beige" captions
  const parts = raw.split(/[·|–—-]/).map((s) => s.trim()).filter(Boolean);
  for (let i = parts.length - 1; i >= 0; i--) {
    if (COLOR_PICK_RE.test(parts[i])) return parts[i].toLowerCase();
  }
  const m = raw.match(COLOR_WORD_RE);
  return m ? m[1].toLowerCase() : "";
}

function openPhotoLightbox(url, label) {
  let box = document.getElementById("photoLightbox");
  if (!box) {
    box = document.createElement("div");
    box.id = "photoLightbox";
    box.className = "photo-lightbox";
    box.innerHTML = `
      <div class="photo-lightbox-card" role="dialog" aria-modal="true">
        <img alt="" />
        <div class="photo-lightbox-actions">
          <button type="button" class="btn" data-action="pick" hidden>Choose this color</button>
          <button type="button" class="btn ghost" data-action="close">Close</button>
        </div>
      </div>`;
    document.body.appendChild(box);
    box.addEventListener("click", (e) => {
      if (e.target === box || e.target.dataset?.action === "close") closePhotoLightbox();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closePhotoLightbox();
    });
  }
  const img = box.querySelector("img");
  const pickBtn = box.querySelector('[data-action="pick"]');
  img.src = url;
  img.alt = label || "photo";
  const color = colorFromLabel(label);
  const canPick = !!color && state.channel !== "voice";
  pickBtn.hidden = !canPick;
  pickBtn.textContent = canPick ? `Choose ${color}` : "";
  pickBtn.onclick = () => {
    closePhotoLightbox();
    pickProductPhoto(color || label);
  };
  box.classList.add("open");
}

function closePhotoLightbox() {
  document.getElementById("photoLightbox")?.classList.remove("open");
}

function pickProductPhoto(label) {
  const pick = colorFromLabel(label) || String(label || "").trim();
  if (!pick || !COLOR_PICK_RE.test(pick)) return;
  if (!textInput) return;
  textInput.value = pick;
  sendText();
}

function addBubble(role, text, images = []) {
  const div = document.createElement("div");
  const uiRole = role === "assistant" ? "bot" : role === "agent" ? "agent" : role;
  div.className = `bubble ${uiRole}`;
  if (text) {
    const p = document.createElement("div");
    p.className = "bubble-text";
    if (uiRole === "bot" || uiRole === "system" || uiRole === "agent") {
      p.innerHTML = formatBubbleHtml(text);
    } else {
      p.textContent = text;
    }
    div.appendChild(p);
  }
  if (images?.length) {
    const thumbs = document.createElement("div");
    thumbs.className = "thumbs";
    for (const img of images) {
      const url = typeof img === "string" ? img : img?.url;
      if (!url) continue;
      const label = (img && (img.color_hint || img.angle)) || "photo";
      const wrap = document.createElement("button");
      wrap.type = "button";
      wrap.className = "thumb thumb-clickable";
      const colorPick = colorFromLabel(label);
      wrap.title = colorPick ? `View & choose ${colorPick}` : "View photo";
      wrap.setAttribute("aria-label", colorPick ? `Product photo ${label}` : "Product photo");
      const el = document.createElement("img");
      el.src = url;
      el.alt = label;
      el.loading = "lazy";
      el.draggable = false;
      el.onerror = () => {
        el.classList.add("broken");
        el.alt = "image unavailable";
      };
      wrap.appendChild(el);
      if (label && label !== "photo" && label !== "uploaded") {
        const cap = document.createElement("figcaption");
        cap.textContent = label;
        wrap.appendChild(cap);
      }
      wrap.addEventListener("click", () => openPhotoLightbox(url, label));
      thumbs.appendChild(wrap);
    }
    if (thumbs.childElementCount) div.appendChild(thumbs);
  }
  chatEl.appendChild(div);
  chatEl.scrollTop = chatEl.scrollHeight;
}

function system(text) {
  addBubble("system", text);
}

async function api(path, opts = {}) {
  const headers = {
    "Content-Type": "application/json",
    "X-Shop-Id": state.shopId || "aura",
    ...(opts.headers || {}),
  };
  const res = await fetch(`/api${path}`, { ...opts, headers });
  if (!res.ok) throw new Error(await res.text());
  return res.json();
}

function setVoiceStatus(msg) {
  const el = document.getElementById("voiceStatus");
  if (el) el.textContent = msg;
}

function renderChips() {
  const wrap = document.getElementById("chips");
  wrap.innerHTML = "";
  for (const t of demos[state.channel] || []) {
    const b = document.createElement("button");
    b.className = "chip";
    b.type = "button";
    b.textContent = t;
    b.onclick = () => {
      textInput.value = t;
      if (state.channel === "voice") {
        if (!state.callLive) {
          ensureVoices();
          state.callLive = true;
          voiceBox.classList.add("live");
          system("Call connected — chip as first turn");
          sendVoice(t);
        } else {
          if (state.callBusy || state.speaking) interruptBotForUser();
          sendVoice(t);
        }
      } else sendText();
    };
    wrap.appendChild(b);
  }
}

function renderLlmBanner(status) {
  let ban = document.getElementById("llmBanner");
  if (!ban) return;
  state.llm = status;
  const llmLabel = document.getElementById("llmLabel");
  const aiPill = document.getElementById("aiPill");
  const label = status.available ? `${status.provider} · live` : "offline heuristic";
  if (llmLabel) llmLabel.textContent = label;
  if (aiPill) aiPill.textContent = `AI · ${label}`;
  if (status.available) {
    ban.classList.add("ok");
    ban.innerHTML = `<strong>Live AI on</strong> — provider <code>${status.provider}</code>. Dynamic replies + vision. Call channel speaks with you live.`;
  } else {
    ban.classList.remove("ok");
    ban.innerHTML = `
      <strong>Enable free live AI</strong>
      <p>Paste a free <a href="https://aistudio.google.com/apikey" target="_blank" rel="noreferrer">Gemini API key</a>
      (or Groq key). Keys stay local in <code>.env</code>.</p>
      <div class="key-row">
        <input id="geminiKeyInput" type="password" placeholder="GEMINI_API_KEY" />
        <input id="groqKeyInput" type="password" placeholder="GROQ_API_KEY (optional)" />
        <button class="btn" type="button" id="btnSaveKeys">Save & activate</button>
      </div>`;
    document.getElementById("btnSaveKeys").onclick = saveKeys;
  }
}

const CHANNEL_META = {
  whatsapp: {
    title: "ShopBot",
    sub: "online · WhatsApp Business",
    meta: "WhatsApp",
    stageTitle: "WhatsApp Business",
    stageDesc: "Dark teal chat · photo attach · product cards",
    rules: ["Green WhatsApp chat surface", "Text + photos in and out", "Rich product replies"],
    placeholder: "Message on WhatsApp…",
  },
  sms: {
    title: "ShopBot",
    sub: "Text Message · SMS",
    meta: "Messages",
    stageTitle: "SMS / Messages",
    stageDesc: "Light iMessage bubbles · plain text only · no media",
    rules: ["iOS-style SMS bubbles", "Short plain text only", "Images are blocked by design"],
    placeholder: "Text message…",
  },
  voice: {
    title: "ShopBot",
    sub: "Voice call",
    meta: "Call",
    stageTitle: "Live Call",
    stageDesc: "Full call theater · mic in · AI speaks with TTS + barge-in",
    rules: ["Full-screen call theater", "AI speaks aloud (TTS)", "Continuous listen + barge-in"],
    placeholder: "",
  },
};

function applyChannelSkin(ch) {
  document.body.dataset.channel = ch;
  const panel = document.getElementById("channelPanel");
  if (panel) panel.dataset.channel = ch;
  document.querySelectorAll(".channel-card").forEach((el) => {
    el.classList.toggle("active", el.dataset.channel === ch);
  });
  const meta = CHANNEL_META[ch] || CHANNEL_META.whatsapp;
  const title = document.getElementById("headTitle");
  const sub = document.getElementById("headSub");
  const headMeta = document.getElementById("headMeta");
  const stageTitle = document.getElementById("stageTitle");
  const stageDesc = document.getElementById("stageDesc");
  if (title) title.textContent = meta.title;
  if (sub) sub.textContent = meta.sub;
  if (headMeta) headMeta.textContent = meta.meta;
  if (stageTitle) stageTitle.textContent = meta.stageTitle;
  if (stageDesc) stageDesc.textContent = meta.stageDesc;
  if (textInput) textInput.placeholder = meta.placeholder || "Message…";
  const rules = document.getElementById("channelRules");
  if (rules) rules.innerHTML = meta.rules.map((r) => `<li>${r}</li>`).join("");
  document.getElementById("chanLabel").textContent = ch === "voice" ? "call" : ch;
  if (fileHint) fileHint.textContent = defaultFileHint();
  renderChips();
}

async function saveKeys() {
  const gemini = document.getElementById("geminiKeyInput")?.value || "";
  const groq = document.getElementById("groqKeyInput")?.value || "";
  try {
    const status = await api("/llm/keys", {
      method: "POST",
      body: JSON.stringify({ gemini_api_key: gemini, groq_api_key: groq }),
    });
    system(status.available ? `Live AI activated (${status.provider})` : "Keys saved but provider not available yet");
    renderLlmBanner(status);
  } catch (e) {
    system(`Could not save keys: ${e.message}`);
  }
}

async function loadPhones() {
  const phones = await api(`/demo/phones?shop_id=${encodeURIComponent(state.shopId)}`);
  phoneSelect.innerHTML = (phones.phones || [])
    .map((p) => `<option value="${p.phone}">${p.name} · ${p.phone}</option>`)
    .join("");
  state.phone = phoneSelect.value;
}

function setHumanHandoffUi(on, handoffId = null) {
  // Console stays the CUSTOMER channel. Humans reply from Ops.
  state.aiMuted = !!on;
  state.agentMode = false;
  state.customerView = true;
  if (handoffId != null) state.handoffId = handoffId;
  const banner = document.getElementById("agentBanner");
  const mode = document.getElementById("modeLabel");
  const sendBtn = document.getElementById("btnSend");
  if (banner) banner.hidden = !on;
  if (mode) mode.textContent = on ? `Customer · human on Ops #${state.handoffId || "—"}` : "AI";
  if (sendBtn) sendBtn.textContent = "Send";
  if (textInput) textInput.placeholder = on ? "Reply to the human agent…" : "Message…";
  const headSub = document.getElementById("headSub");
  if (headSub) headSub.textContent = on ? "human from Ops · AI muted" : "online";
  if (on) {
    // Human handoff: do not run browser STT loop; use real mic relay only.
    stopListening(true);
    startCustomerVoiceRelay();
  } else {
    stopCustomerVoiceRelay();
    if (state.callLive && !state.callBusy && !state.callMicMuted && !state.customerMutedByOps) {
      startListening();
    }
  }
}

function stopMessagePoll() {
  if (state.msgPoll) {
    clearInterval(state.msgPoll);
    state.msgPoll = null;
  }
}

function startMessagePoll() {
  stopMessagePoll();
  state.msgPoll = setInterval(() => {
    syncChatFromServer({ reset: false }).catch(() => {});
  }, 2000);
}

/** Append-only sync from DB — never deletes messages; never wipes other side. */
async function syncChatFromServer({ reset = false } = {}) {
  if (!state.sessionId) return [];
  const data = await api(
    `/sessions/${encodeURIComponent(state.sessionId)}/messages?shop_id=${encodeURIComponent(state.shopId)}&limit=300`
  );
  if (reset) {
    state.seenMsgIds = new Set();
    chatEl.innerHTML = "";
  }
  const newAgentLines = [];
  const newAgentVoiceUrls = [];
  for (const m of data.messages || []) {
    if (m.id == null || state.seenMsgIds.has(m.id)) continue;
    state.seenMsgIds.add(m.id);
    const role =
      m.role === "assistant" ? "bot" : m.role === "agent" ? "agent" : m.role === "system" ? "system" : "user";
    const images = m.images || [];
    const voiceUrl = m.meta?.voice_url;
    if (!m.text && !images.length && !voiceUrl && role !== "user") continue;
    addBubble(role, m.text || (voiceUrl ? "Voice message" : ""), images);
    // Live Call: prefer real human voice clips from Ops; fallback to text-to-speech.
    if (!reset && role === "agent") {
      if (voiceUrl) newAgentVoiceUrls.push(voiceUrl);
      else if ((m.text || "").trim()) newAgentLines.push((m.text || "").trim());
    }
  }
  if (data.ai_muted || data.human_mode) {
    setHumanHandoffUi(true, data.handoff_id || state.handoffId);
  }
  state.customerMutedByOps = !!data.customer_muted;
  if (state.customerMutedByOps && state.callLive) {
    stopListening(true);
    stopCustomerVoiceRelay();
    setVoiceStatus("Your mic is muted by support.");
  } else if (state.callLive && state.aiMuted && !state.callMicMuted) {
    startCustomerVoiceRelay();
  }
  if (state.channel === "voice" && state.callLive && !state.callBusy) {
    if (newAgentVoiceUrls.length) {
      setVoiceStatus("Human agent speaking…");
      for (const u of newAgentVoiceUrls) state.humanVoiceQueue.push(u);
      playNextHumanVoice(() => {
        if (state.callLive && !state.callBusy) startListening();
      });
    } else if (newAgentLines.length && !(data.ai_muted || data.human_mode)) {
      const line = newAgentLines[newAgentLines.length - 1];
      setVoiceStatus("Human agent speaking…");
      speak(line, () => {
        if (state.callLive && !state.callBusy) startListening();
      }, state.ttsLang || ttsLocale(state.language || "ar"));
    }
  }
  return data.messages || [];
}

async function newSession({ forceFresh = false } = {}) {
  stopListening(true);
  stopMessagePoll();
  // Prefer restoring this channel's existing session (WhatsApp/SMS/Call) unless forced fresh
  if (!forceFresh) {
    const remembered = rememberedSessionFor(state.channel, {
      shopId: state.shopId,
      phone: state.phone,
    });
    if (remembered?.sessionId) {
      try {
        await resumeSession({
          sessionId: remembered.sessionId,
          channel: state.channel,
          phone: state.phone,
          shopId: state.shopId,
        });
        return;
      } catch (_) {
        clearRememberedSession(state.channel);
      }
    }
  }
  chatEl.innerHTML = "";
  state.seenMsgIds = new Set();
  setHumanHandoffUi(false);
  state.handoffId = null;
  const data = await api(
    `/session?channel=${encodeURIComponent(state.channel)}&phone=${encodeURIComponent(state.phone)}&shop_id=${encodeURIComponent(state.shopId)}`,
    { method: "POST" }
  );
  state.sessionId = data.session_id;
  sessionInput.value = data.session_id;
  document.getElementById("ver").textContent = data.version_id;
  rememberSession(state.sessionId);
  // New session becomes the persistent one (URL + localStorage) — reload must not revive the old chat
  syncSessionUrl();
  system(`Store ${data.shop_name || state.shopId} · ${state.channel} · ${data.session_id}`);
  renderChips();
  renderCart({ items: [], total: 0, count: 0 });
  refreshCart();
  loadRedactedHistory();
  startMessagePoll();
  if (state.channel === "voice" && state.callLive) {
    greetOnCall();
  }
}

/**
 * Resume existing WhatsApp/SMS/Call session as the CUSTOMER view.
 * Loads full history; polls so Ops human replies appear here. Never wipes DB.
 */
async function resumeSession({ sessionId, channel, phone, shopId, handoffId } = {}) {
  if (!sessionId) throw new Error("missing session_id");
  stopListening(true);
  stopMessagePoll();
  if (shopId) state.shopId = shopId;
  if (phone) {
    state.phone = phone;
    if (phoneSelect && [...phoneSelect.options].some((o) => o.value === phone)) {
      phoneSelect.value = phone;
    }
  }
  if (channel) {
    state.channel = channel === "call" ? "voice" : channel;
    applyChannelSkin(state.channel);
  }
  const shopSelect = document.getElementById("shopSelect");
  if (shopSelect && state.shopId) shopSelect.value = state.shopId;

  const sess = await api(`/sessions/${encodeURIComponent(sessionId)}?shop_id=${encodeURIComponent(state.shopId)}`);
  state.sessionId = sess.session_id || sessionId;
  sessionInput.value = state.sessionId;
  // Never adopt orphan/test phones (e.g. +15551239999) just because the session row has them.
  // The Customer dropdown is the source of truth for demo identity + orders.
  const optionPhones = phoneSelect ? [...phoneSelect.options].map((o) => o.value) : [];
  const pickKnown = (...cands) => cands.find((p) => p && optionPhones.includes(p));
  const chosenPhone =
    pickKnown(phone, phoneSelect?.value, state.phone, sess.phone_e164) || optionPhones[0] || state.phone;
  if (chosenPhone) {
    state.phone = chosenPhone;
    if (phoneSelect && optionPhones.includes(chosenPhone)) phoneSelect.value = chosenPhone;
  }
  if (sess.channel) {
    state.channel = sess.channel === "call" ? "voice" : sess.channel;
    applyChannelSkin(state.channel);
  }
  document.getElementById("ver").textContent = sess.version_id || "—";
  const hid = handoffId || sess.state?.human_handoff_id || null;
  if (hid) state.handoffId = hid;
  rememberSession(state.sessionId, {
    shopId: state.shopId,
    phone: state.phone,
    channel: state.channel,
    handoffId: hid,
  });
  await syncChatFromServer({ reset: true });
  const muted = !!(sess.state && (sess.state.ai_muted || sess.state.human_active || sess.state.human_pending));
  setHumanHandoffUi(muted, hid);
  system(
    `Restored ${state.channel} · session ${state.sessionId} · chat history preserved`
  );
  renderChips();
  refreshCart();
  loadRedactedHistory();
  startMessagePoll();
  if (state.channel === "voice" && handoffId) {
    ensureVoices();
    state.callLive = true;
    voiceBox.classList.add("live");
    setVoiceStatus("Customer call view — human agent replies from Ops. AI muted.");
  }
  syncSessionUrl();
  return sess;
}

function readResumeParams() {
  try {
    const q = new URLSearchParams(window.location.search);
    if (q.get("resume") !== "1" && q.get("keep_history") !== "1" && !q.get("session_id")) return null;
    if (q.get("resume") !== "1" && q.get("keep_history") !== "1" && !q.get("customer_view")) {
      // Bare session_id alone is enough to resume without wiping
      if (!q.get("session_id")) return null;
    }
    return {
      sessionId: q.get("session_id"),
      channel: q.get("channel") || "whatsapp",
      phone: q.get("phone") || state.phone,
      shopId: q.get("shop_id") || state.shopId,
      handoffId: q.get("handoff"),
    };
  } catch (_) {
    return null;
  }
}

async function uploadFiles() {
  const files = [...(fileInput?.files || [])];
  const uploaded = [];
  for (const file of files) {
    const fd = new FormData();
    fd.append("session_id", state.sessionId);
    fd.append("shop_id", state.shopId);
    fd.append("file", file);
    const res = await fetch("/api/media/upload", { method: "POST", body: fd });
    if (!res.ok) throw new Error("Upload failed");
    const data = await res.json();
    uploaded.push({
      media_id: data.media_id,
      url: data.url,
      kind: data.kind,
    });
  }
  if (fileInput) fileInput.value = "";
  return uploaded;
}

fileInput?.addEventListener("change", () => {
  const n = fileInput.files?.length || 0;
  fileHint.textContent = n ? `${n} photo(s) ready — real photos work best with Gemini` : defaultFileHint();
});

function defaultFileHint() {
  if (state.channel === "whatsapp") return "Attach real product photos — Gemini vision when AI is on";
  if (state.channel === "sms") return "SMS rejects images — use WhatsApp for photos";
  return "Voice cannot send photos";
}

function addTypingBubble() {
  const div = document.createElement("div");
  div.className = "bubble bot typing";
  div.dataset.typing = "1";
  div.innerHTML = `<div class="bubble-text"><span class="typing-dots" aria-label="Typing"><span></span><span></span><span></span></span></div>`;
  chatEl.appendChild(div);
  chatEl.scrollTop = chatEl.scrollHeight;
  return div;
}

function setBubbleText(el, text) {
  if (!el) return;
  el.classList.remove("typing");
  delete el.dataset.typing;
  let p = el.querySelector(".bubble-text");
  if (!p) {
    p = document.createElement("div");
    p.className = "bubble-text";
    el.prepend(p);
  }
  p.innerHTML = formatBubbleHtml(text || "");
  chatEl.scrollTop = chatEl.scrollHeight;
}

function renderCart(cart) {
  const itemsEl = document.getElementById("cartItems");
  const totalEl = document.getElementById("cartTotal");
  const badge = document.getElementById("cartBadge");
  const panel = document.getElementById("cartPanel");
  if (!itemsEl) return;
  const items = (cart && cart.items) || [];
  const total = cart && cart.total != null ? Number(cart.total) : items.reduce((s, i) => s + Number(i.price || 0) * Number(i.qty || 0), 0);
  const count = cart && cart.count != null ? Number(cart.count) : items.reduce((s, i) => s + Number(i.qty || 0), 0);
  state.cart = { items, total, count };
  if (totalEl) totalEl.textContent = `$${total.toFixed(0)}`;
  if (badge) {
    badge.textContent = String(count);
    badge.hidden = count <= 0;
  }
  if (!items.length) {
    itemsEl.innerHTML = `<p class="hint empty-cart">Cart is empty.</p>`;
    return;
  }
  itemsEl.innerHTML = items
    .map((it) => {
      const img = it.image_url
        ? `<img src="${it.image_url}" alt="" />`
        : `<img src="" alt="" style="background:#222" />`;
      return `<div class="cart-line">${img}<div class="cart-line-meta"><strong>${escapeHtml(it.name || "Item")}</strong><span>${escapeHtml(it.color || "")} · $${Number(it.price || 0).toFixed(0)}</span></div><div class="cart-line-qty">x${Number(it.qty || 0)}</div></div>`;
    })
    .join("");
  if (panel) {
    panel.classList.remove("flash");
    void panel.offsetWidth;
    panel.classList.add("flash");
  }
}

async function refreshCart() {
  if (!state.sessionId) return;
  try {
    const cart = await api(
      `/cart?session_id=${encodeURIComponent(state.sessionId)}&shop_id=${encodeURIComponent(state.shopId || "aura")}`
    );
    renderCart(cart);
  } catch (_) {}
}

function focusCartPanel() {
  const panel = document.getElementById("cartPanel");
  if (!panel) return;
  panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
  panel.classList.remove("flash");
  void panel.offsetWidth;
  panel.classList.add("flash");
}

async function streamChat({ text, media_ids }) {
  const typing = addTypingBubble();
  let streamed = "";
  const res = await fetch("/api/chat/stream", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "X-Shop-Id": state.shopId || "aura",
    },
    body: JSON.stringify({
      text,
      channel: state.channel,
      phone: state.phone,
      session_id: state.sessionId,
      media_ids,
      shop_id: state.shopId,
    }),
  });
  if (!res.ok) {
    typing.remove();
    throw new Error(await res.text());
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let finalResult = null;
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const chunks = buffer.split("\n\n");
    buffer = chunks.pop() || "";
    for (const chunk of chunks) {
      const line = chunk.split("\n").find((l) => l.startsWith("data: "));
      if (!line) continue;
      let ev;
      try {
        ev = JSON.parse(line.slice(6));
      } catch (_) {
        continue;
      }
      if (ev.type === "delta" && typeof ev.text === "string") {
        streamed = ev.text;
        setBubbleText(typing, streamed);
      } else if (ev.type === "done" && ev.result) {
        finalResult = ev.result;
      } else if (ev.type === "error") {
        typing.remove();
        throw new Error(ev.message || "stream error");
      }
    }
  }
  if (!finalResult) {
    if (streamed) return { text: streamed, images: [] };
    typing.remove();
    throw new Error("Empty stream");
  }
  // Replace typing/stream bubble with final text + catalog images
  typing.remove();
  if (finalResult.text || (finalResult.images && finalResult.images.length)) {
    addBubble("bot", finalResult.text || "", finalResult.images || []);
  } else if (streamed) {
    addBubble("bot", streamed, []);
  }
  return finalResult;
}

async function sendText() {
  const text = textInput.value.trim();
  // Call channel: typed / chip text uses voice API + language_pref + TTS
  if (state.channel === "voice") {
    if (!text) return;
    textInput.value = "";
    if (!state.callLive) {
      ensureVoices();
      state.callLive = true;
      voiceBox.classList.add("live");
      system("Call connected");
    }
    if (state.callBusy || state.speaking) interruptBotForUser();
    sendVoice(text);
    return;
  }
  let uploaded = [];
  try {
    uploaded = await uploadFiles();
  } catch (e) {
    system(`Upload error: ${e.message}`);
    return;
  }
  const media_ids = uploaded.map((u) => u.media_id);
  if (!text && !media_ids.length) return;
  // Show customer bubble immediately (with any uploaded photos)
  const userLabel =
    text ||
    (media_ids.length === 1 ? "1 photo" : media_ids.length ? `${media_ids.length} photos` : "");
  addBubble(
    "user",
    userLabel,
    uploaded.map((u) => ({ url: u.url, color_hint: "uploaded" }))
  );
  textInput.value = "";
  try {
    const data = await streamChat({ text, media_ids });
    await markMessagesSeenFromServer();
    if (data.ai_muted || data.human_mode) {
      setHumanHandoffUi(true, data.handoff?.id || state.handoffId);
    }
    updateMeta(data);
    if (!data.cart) refreshCart();
    loadRedactedHistory();
  } catch (e) {
    system(`Error: ${e.message}`);
  }
}

/** Advance seen-message cursor without re-rendering (avoids wiping photos). */
async function markMessagesSeenFromServer() {
  if (!state.sessionId) return;
  try {
    const data = await api(
      `/sessions/${encodeURIComponent(state.sessionId)}/messages?shop_id=${encodeURIComponent(state.shopId)}&limit=300`
    );
    for (const m of data.messages || []) {
      if (m.id != null) state.seenMsgIds.add(m.id);
    }
  } catch (_) {}
}

async function loadRedactedHistory() {
  const box = document.getElementById("historyRedacted");
  if (!box || !state.sessionId) return;
  try {
    const data = await api(
      `/sessions/${encodeURIComponent(state.sessionId)}/messages?shop_id=${encodeURIComponent(state.shopId)}&redact=true&limit=200`
    );
    const rows = data.messages || [];
    if (!rows.length) {
      box.innerHTML = `<p class="hint">No messages yet.</p>`;
      return;
    }
    box.innerHTML = rows
      .map((m) => {
        const role = m.role === "assistant" ? "ShopBot" : m.role === "agent" ? "Human" : m.role === "system" ? "System" : "Customer";
        const html = m.text_html || escapeHtml(m.text || "");
        return `<div class="hist-row"><div class="hist-role">${escapeHtml(role)}</div><div>${html}</div></div>`;
      })
      .join("");
  } catch (e) {
    box.innerHTML = `<p class="hint">History unavailable: ${escapeHtml(e.message)}</p>`;
  }
}

function openReportModal() {
  return new Promise((resolve) => {
    let box = document.getElementById("reportModal");
    if (!box) {
      box = document.createElement("div");
      box.id = "reportModal";
      box.className = "report-modal";
      box.innerHTML = `
        <div class="report-modal-card" role="dialog" aria-modal="true" aria-labelledby="reportModalTitle">
          <h3 id="reportModalTitle">Report a problem</h3>
          <p class="hint">Describe what went wrong. Ops gets a handoff with this chat’s context.</p>
          <textarea id="reportModalText" rows="4" placeholder="e.g. Wrong product photo for the black tote…"></textarea>
          <div class="report-modal-actions">
            <button type="button" class="btn ghost" data-action="cancel">Cancel</button>
            <button type="button" class="btn" data-action="submit">Send report</button>
          </div>
        </div>`;
      document.body.appendChild(box);
    }
    const ta = box.querySelector("#reportModalText");
    const finish = (value) => {
      box.classList.remove("open");
      resolve(value);
    };
    box.onclick = (e) => {
      if (e.target === box || e.target.dataset?.action === "cancel") finish(null);
    };
    box.querySelector('[data-action="submit"]').onclick = () => finish((ta.value || "").trim());
    ta.value = "";
    box.classList.add("open");
    setTimeout(() => ta.focus(), 30);
  });
}

async function reportProblem() {
  if (!state.sessionId) {
    system("Start a session before reporting a problem.");
    return;
  }
  const note = await openReportModal();
  if (!note) return;
  try {
    const data = await api(`/sessions/${encodeURIComponent(state.sessionId)}/report`, {
      method: "POST",
      body: JSON.stringify({
        text: note,
        channel: state.channel,
        phone: state.phone,
        shop_id: state.shopId,
      }),
    });
    setHumanHandoffUi(true, data.handoff?.id || state.handoffId);
    await syncChatFromServer({ reset: false });
    system(`Problem reported · handoff #${data.handoff?.id || "—"} · AI muted · reply continues from Ops`);
    loadRedactedHistory();
  } catch (e) {
    system(`Report failed: ${e.message}`);
  }
}

function callLangPref() {
  return document.getElementById("callLangSelect")?.value || state.language || "en";
}

/** Same neural voice for every turn of this Call (Salma or Jenny) — ignore answer script flips. */
function lockedCallVoiceKey() {
  if (state.callLive && (state.callVoiceLock === "ar" || state.callVoiceLock === "en")) {
    return state.callVoiceLock;
  }
  const pref = callLangPref();
  return pref === "ar" || pref === "arabizi" ? "ar" : "en";
}

function lockCallVoiceFromPref(pref) {
  const p = pref || callLangPref();
  state.callVoiceLock = p === "ar" || p === "arabizi" ? "ar" : "en";
  state.ttsLang = state.callVoiceLock === "ar" ? "ar-EG" : "en-US";
}

function updateMeta(data) {
  document.getElementById("trace").textContent = data.trace_id || "—";
  document.getElementById("ver").textContent = data.version_id || "—";
  document.getElementById("tasks").textContent = (data.tasks || []).join(", ") || "—";
  if (data.language) {
    state.language = data.language;
    state.ttsLang = data.tts_lang || ttsLocale(data.language);
    const langLabel = document.getElementById("langLabel");
    if (langLabel) langLabel.textContent = data.language;
    // Do not overwrite Call selector mid-call — user force wins
  }
  if (data.filler) state.lastFiller = data.filler;
  if (data.still_there) state.lastStillThere = data.still_there;
  if (data.repeat_prompt) state.lastRepeat = data.repeat_prompt;
  const llmLabel = document.getElementById("llmLabel");
  if (llmLabel && data.llm) {
    llmLabel.textContent = data.llm.used ? `${data.llm.provider} · live` : llmLabel.textContent;
  }
  if (data.handoff) {
    system(`Handoff #${data.handoff.id} · ${data.handoff.reason || "open"} · human continues from Ops`);
    if (data.ai_muted || data.human_mode) setHumanHandoffUi(true, data.handoff.id);
  }
  if (data.ai_muted || data.human_mode) setHumanHandoffUi(true, data.handoff?.id || state.handoffId);
  if (data.cart) renderCart(data.cart);
}

function stopSpeaking() {
  state.speakSeq += 1; // invalidate in-flight TTS fetches (filler vs reply races)
  clearFillerTimer();
  if (state.ttsAbort) {
    try {
      state.ttsAbort.abort();
    } catch (_) {}
    state.ttsAbort = null;
  }
  if (window.speechSynthesis) window.speechSynthesis.cancel();
  if (state.audioEl) {
    try {
      state.audioEl.onended = null;
      state.audioEl.onerror = null;
      state.audioEl.pause();
      state.audioEl.removeAttribute("src");
      state.audioEl.load();
    } catch (_) {}
    state.audioEl = null;
  }
  if (state.humanVoiceEl) {
    try {
      state.humanVoiceEl.onended = null;
      state.humanVoiceEl.onerror = null;
      state.humanVoiceEl.pause();
      state.humanVoiceEl.removeAttribute("src");
      state.humanVoiceEl.load();
    } catch (_) {}
    state.humanVoiceEl = null;
  }
  state.humanVoicePlaying = false;
  state.humanVoiceQueue = [];
  state.speaking = false;
  voiceBox.classList.remove("speaking");
}

function playNextHumanVoice(onDone) {
  if (state.humanVoicePlaying || !state.humanVoiceQueue.length || state.callRemoteMuted) {
    if (onDone && !state.humanVoiceQueue.length) onDone();
    return;
  }
  const url = state.humanVoiceQueue.shift();
  const audio = new Audio(url);
  state.humanVoiceEl = audio;
  state.humanVoicePlaying = true;
  state.speaking = true;
  voiceBox.classList.add("speaking");
  audio.onended = () => {
    state.humanVoicePlaying = false;
    state.speaking = false;
    voiceBox.classList.remove("speaking");
    state.humanVoiceEl = null;
    playNextHumanVoice(onDone);
  };
  audio.onerror = () => {
    state.humanVoicePlaying = false;
    state.speaking = false;
    voiceBox.classList.remove("speaking");
    state.humanVoiceEl = null;
    playNextHumanVoice(onDone);
  };
  audio.play().catch(() => {
    state.humanVoicePlaying = false;
    state.speaking = false;
    voiceBox.classList.remove("speaking");
    state.humanVoiceEl = null;
    playNextHumanVoice(onDone);
  });
}

function setCallMuteUi() {
  const me = document.getElementById("btnMuteCustomer");
  const human = document.getElementById("btnMuteHuman");
  if (me) me.textContent = state.callMicMuted ? "Unmute me" : "Mute me";
  if (human) human.textContent = state.callRemoteMuted ? "Unmute human" : "Mute human";
}

function preferredAudioMime() {
  if (!(window.MediaRecorder && MediaRecorder.isTypeSupported)) return "";
  if (MediaRecorder.isTypeSupported("audio/webm;codecs=opus")) return "audio/webm;codecs=opus";
  if (MediaRecorder.isTypeSupported("audio/webm")) return "audio/webm";
  if (MediaRecorder.isTypeSupported("audio/ogg;codecs=opus")) return "audio/ogg;codecs=opus";
  return "";
}

function audioBaseMime(mime) {
  const raw = String(mime || "audio/webm");
  return (raw.split(";", 1)[0].trim().toLowerCase() || "audio/webm");
}

async function flushCustomerVoiceRelayQueue() {
  if (state.customerVoiceRelaySending || !state.customerVoiceRelayQueue.length) return;
  state.customerVoiceRelaySending = true;
  try {
    while (state.customerVoiceRelayQueue.length) {
      const blob = state.customerVoiceRelayQueue.shift();
      if (!blob || blob.size < 400 || !state.sessionId) continue;
      const baseMime = audioBaseMime(blob.type);
      const ext = baseMime.includes("ogg") ? ".ogg" : ".webm";
      const fd = new FormData();
      fd.append("session_id", state.sessionId);
      fd.append("shop_id", state.shopId);
      fd.append("file", new File([blob], `cust-voice-${Date.now()}${ext}`, { type: baseMime }));
      const up = await fetch("/api/media/upload", {
        method: "POST",
        headers: { "X-Shop-Id": state.shopId },
        body: fd,
      });
      if (!up.ok) continue;
      const media = await up.json();
      await api(`/sessions/${encodeURIComponent(state.sessionId)}/customer-voice?shop_id=${encodeURIComponent(state.shopId)}`, {
        method: "POST",
        body: JSON.stringify({
          voice_url: media.url,
          voice_mime: media.mime || baseMime,
          transcript: "",
          handoff_id: state.handoffId || null,
          shop_id: state.shopId,
        }),
      });
    }
  } finally {
    state.customerVoiceRelaySending = false;
    if (state.customerVoiceRelayQueue.length) flushCustomerVoiceRelayQueue().catch(() => {});
  }
}

function enqueueCustomerVoiceSegment(blob) {
  if (!blob || state.customerMutedByOps || state.callMicMuted || !state.customerVoiceRelayOn) return;
  if (blob.size < 400) return;
  state.customerVoiceRelayQueue.push(blob);
  flushCustomerVoiceRelayQueue().catch(() => {});
}

function beginCustomerVoiceSegment() {
  if (!state.customerVoiceRelayOn || state.customerVoiceRelayStopping || !state.customerVoiceRelayStream) return;
  const stream = state.customerVoiceRelayStream;
  const mime = preferredAudioMime();
  let rec;
  try {
    rec = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
  } catch (_) {
    try { rec = new MediaRecorder(stream); } catch (__) { return; }
  }
  const chunks = [];
  state.customerVoiceRelayRec = rec;
  rec.ondataavailable = (e) => {
    if (e.data && e.data.size) chunks.push(e.data);
  };
  rec.onerror = () => stopCustomerVoiceRelay();
  rec.onstop = () => {
    if (state.customerVoiceRelayTimer) {
      clearTimeout(state.customerVoiceRelayTimer);
      state.customerVoiceRelayTimer = null;
    }
    if (chunks.length) {
      const blob = new Blob(chunks, { type: audioBaseMime(rec.mimeType || mime || "audio/webm") });
      enqueueCustomerVoiceSegment(blob);
    }
    // Complete files only: stop/restart (timeslice chunks are not playable alone).
    if (state.customerVoiceRelayOn && !state.customerVoiceRelayStopping) {
      beginCustomerVoiceSegment();
    }
  };
  try {
    rec.start();
  } catch (_) {
    stopCustomerVoiceRelay();
    return;
  }
  state.customerVoiceRelayTimer = setTimeout(() => {
    if (state.customerVoiceRelayRec === rec && rec.state === "recording") {
      try { rec.stop(); } catch (_) {}
    }
  }, 1200);
}

async function startCustomerVoiceRelay() {
  if (!state.callLive || !state.aiMuted || state.customerVoiceRelayOn || state.callMicMuted || state.customerMutedByOps) return;
  if (!(navigator.mediaDevices && window.MediaRecorder)) return;
  try {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });
    state.customerVoiceRelayStream = stream;
    state.customerVoiceRelayOn = true;
    state.customerVoiceRelayStopping = false;
    beginCustomerVoiceSegment();
  } catch (_) {}
}

function stopCustomerVoiceRelay() {
  state.customerVoiceRelayStopping = true;
  state.customerVoiceRelayOn = false;
  if (state.customerVoiceRelayTimer) {
    clearTimeout(state.customerVoiceRelayTimer);
    state.customerVoiceRelayTimer = null;
  }
  if (state.customerVoiceRelayRec && state.customerVoiceRelayRec.state !== "inactive") {
    try { state.customerVoiceRelayRec.stop(); } catch (_) {}
  }
  if (state.customerVoiceRelayStream) {
    try { state.customerVoiceRelayStream.getTracks().forEach((t) => t.stop()); } catch (_) {}
  }
  state.customerVoiceRelayRec = null;
  state.customerVoiceRelayStream = null;
  state.customerVoiceRelayQueue = [];
  state.customerVoiceRelaySending = false;
  state.customerVoiceRelayStopping = false;
}

/** Barge-in / chip while TTS plays — don't leave callBusy stuck forever */
function interruptBotForUser() {
  stopSpeaking();
  state.callBusy = false;
  clearSilenceWatch();
}

function normalizeEcho(s) {
  return String(s || "")
    .replace(/[\u064B-\u065F]/g, "") // strip tashkeel for compare
    .replace(/[^\u0600-\u06FFa-z0-9\s]/gi, " ")
    .replace(/\s+/g, " ")
    .trim()
    .toLowerCase();
}

/** Mic often hears the bot's own «مرحبا سارة…» — ignore that echo */
function isBotEcho(transcript) {
  const t = normalizeEcho(transcript);
  if (!t || t.length < 2) return true;
  const bot = normalizeEcho(state.lastBotSpeech);
  if (!bot) return false;
  const age = Date.now() - (state.lastBotSpeechAt || 0);
  if (age > 14000) return false;
  const compact = (s) => s.replace(/\bi m\b/g, "i am").replace(/\s+/g, " ").trim();
  const tc = compact(t);
  const bc = compact(bot);
  if (tc === bc || bc.includes(tc) || tc.includes(bc.slice(0, Math.min(40, bc.length)))) return true;
  // Greeting / identity fragments right after we greeted (STT often hears "I am ShopBot")
  if (
    state.greetedOnCall &&
    age < 12000 &&
    /^(مرحبا|اهلا|أهلا|اهلين|marhaba|ahla|hello|hi)\b/.test(tc)
  ) {
    return true;
  }
  if (
    state.greetedOnCall &&
    age < 12000 &&
    /\b(i am shopbot|i m shopbot|im shopbot|انا شوب|أنا شوب|شوببوت)\b/.test(tc)
  ) {
    return true;
  }
  // Overlap of significant tokens
  const tWords = tc.split(" ").filter((w) => w.length > 2);
  const bWords = new Set(bc.split(" ").filter((w) => w.length > 2));
  if (tWords.length && tWords.filter((w) => bWords.has(w)).length / tWords.length >= 0.6) return true;
  return false;
}

function ensureVoices() {
  if (!window.speechSynthesis) return;
  const load = () => {
    const v = window.speechSynthesis.getVoices() || [];
    if (v.length) state.voicesReady = true;
  };
  load();
  window.speechSynthesis.onvoiceschanged = load;
}

function pickVoice(ttsLang) {
  // Browser voices are English fallback only — Arabic Call always uses server Salma neural
  const voices = window.speechSynthesis?.getVoices?.() || [];
  if (!voices.length) return null;
  const want = (ttsLang || state.ttsLang || "en-US").toLowerCase();
  const prefix = want.split("-")[0];
  const score = (v) => {
    const lang = (v.lang || "").toLowerCase();
    const name = (v.name || "").toLowerCase();
    let s = 0;
    if (lang === want) s += 50;
    else if (lang.startsWith(prefix)) s += 30;
    if (prefix === "ar") {
      if (/arabic|naayf|hoda|salma|zeina|laith|tariq/.test(name)) s += 40;
      if (/ar-(sa|eg|ae|lb|jo|kw|bh|qa|om|iq|ma|tn|dz)/.test(lang)) s += 20;
    } else {
      if (/google|microsoft|natural|neural|zira|aria|jenny/.test(name)) s += 15;
    }
    if (v.localService) s += 5;
    return s;
  };
  return [...voices].sort((a, b) => score(b) - score(a))[0] || null;
}

function sttLocale(lang) {
  // Prefer ar-EG — Windows/Chromium often fails ar-SA recognition for Levantine callers
  if (lang === "ar" || lang === "arabizi") return "ar-EG";
  return "en-US";
}

function ttsLocale(lang) {
  // Arabic + Arabizi → Egyptian Salma (approved); English → US neural
  if (lang === "ar" || lang === "arabizi") return "ar-EG";
  return "en-US";
}

function detectSpokenLang(text) {
  const t = String(text || "");
  if (/[\u0600-\u06FF]/.test(t)) return "ar";
  if (/(?:^|[^0-9])[a-z]*[2356789][a-z]+|[a-z]+[2356789][a-z]*/i.test(t)) return "arabizi";
  if (/\b(wein|talab|talabi|badi|ba2der|ahla|kifak|marhaba|sobbat|sababit|kabbout|tmam|aywa)\b/i.test(t))
    return "arabizi";
  return null;
}

/** Call voice lock is authoritative — never swap persona because the answer text changed. */
function resolveSpeakLang(text, langHint) {
  const locked = lockedCallVoiceKey();
  if (locked === "ar") return "ar-EG";
  if (locked === "en") return "en-US";
  const pref = callLangPref();
  if (pref === "en") return "en-US";
  if (pref === "ar" || pref === "arabizi") return "ar-EG";
  const hint = (langHint || state.ttsLang || state.language || "").toLowerCase();
  if (hint === "en" || hint.startsWith("en")) return "en-US";
  if (hint === "ar" || hint === "arabizi" || hint.startsWith("ar")) return "ar-EG";
  if (/[\u0600-\u06FF]/.test(String(text || ""))) return "ar-EG";
  return "en-US";
}

function cleanSpeechText(text, speakLang) {
  let s = String(text || "")
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/[*_#~>`]/g, "")
    .replace(/\s*[·|]\s*/g, ". ")
    .replace(/\s+[-–—]\s+/g, ", ")
    .replace(/^\s*[-–—•]\s+/gm, "")
    .replace(/_/g, " ")
    .replace(/https?:\/\/\S+/g, "")
    .replace(/\s{2,}/g, " ")
    .trim();
  const ar = String(speakLang || "").toLowerCase().startsWith("ar");
  if (ar) {
    // Arabic-only substitutions — never inject Arabic into English speech
    s = s
      .replace(/\breturn_pending\b/gi, "بِانْتِظار الإرْجاع")
      .replace(/\breturn pending\b/gi, "بِانْتِظار الإرْجاع")
      .replace(/\breturn_received\b/gi, "وَصَل الإرْجاع")
      .replace(/\bout_for_delivery\b/gi, "طالِع لِلتَّوْصيل")
      .replace(/\bout for delivery\b/gi, "طالِع لِلتَّوْصيل")
      .replace(/\bin_transit\b/gi, "بِالطَّريق")
      .replace(/\bSara\b/g, "سارة")
      .replace(/\bOmar\b/g, "عُمَر")
      .replace(/\bShopBot\b/gi, "شوبْ بوت")
      .replace(/\bAura Runner Sneaker\b/gi, "كُنْدَرَة أورا رانَر");
  } else {
    // English path — strip any Arabic glyphs that would trigger wrong voice
    s = s
      .replace(/\bout_for_delivery\b/gi, "out for delivery")
      .replace(/\bin_transit\b/gi, "in transit")
      .replace(/\breturn_pending\b/gi, "waiting on return")
      .replace(/[\u0600-\u06FF]+/g, " ")
      .replace(/\s{2,}/g, " ")
      .trim();
  }
  return s;
}

function fillerFor(lang) {
  // Prefer short prewarmed line — same Salma voice as every other Call turn
  if (lang === "ar" || lang === "arabizi") return "لحظة.";
  return "One moment.";
}

function stillThereFor(lang) {
  if (state.lastStillThere) return state.lastStillThere;
  if (lang === "ar" || lang === "arabizi") return "بعدَك معي؟";
  return "Are you still there?";
}

function clearFillerTimer() {
  if (state.fillerTimer) {
    clearTimeout(state.fillerTimer);
    state.fillerTimer = null;
  }
}

/** Prefetch Salma MP3s so greeting/filler are instant (no cold robotic fallback) */
async function prefetchCallTts(langPref) {
  const arabic = langPref === "ar" || langPref === "arabizi";
  const phrases = arabic
    ? [
        "أهلين. أنا شوببوت. قلّي عن طلبَك، أو عن الإرجاع.",
        "لحظة.",
        "بعدَك معي؟",
      ]
    : ["Hi. I'm ShopBot. Tell me about your order or return.", "One moment."];
  const langKey = arabic ? "ar" : "en";
  await Promise.all(
    phrases.map(async (text) => {
      const key = `${langKey}|${text}`;
      if (state.ttsBlobCache[key]) return;
      try {
        const res = await fetch("/api/voice/tts", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Shop-Id": state.shopId || "aura" },
          body: JSON.stringify({ text, lang: langKey }),
        });
        if (!res.ok) return;
        state.ttsBlobCache[key] = await res.blob();
      } catch (_) {}
    })
  );
}

function speakBrowserEnglish(spoken, onDone) {
  if (!window.speechSynthesis) {
    if (onDone) onDone();
    return;
  }
  const u = new SpeechSynthesisUtterance(spoken);
  u.lang = "en-US";
  const voice = pickVoice("en-US");
  if (voice) u.voice = voice;
  u.rate = 1.02;
  u.onend = () => {
    state.speaking = false;
    voiceBox.classList.remove("speaking");
    if (onDone) onDone();
  };
  u.onerror = () => {
    state.speaking = false;
    voiceBox.classList.remove("speaking");
    if (onDone) onDone();
  };
  window.speechSynthesis.speak(u);
}

/** Neural TTS from server — lang must be "ar" or "en" (never mix voices) */
async function speakNeural(spoken, langKey, onDone, seq) {
  const arabic = langKey === "ar";
  setVoiceStatus(arabic ? "ShopBot يتكلم بالعربي…" : "ShopBot speaking…");
  const ac = new AbortController();
  state.ttsAbort = ac;
  const cacheKey = `${arabic ? "ar" : "en"}|${spoken}`;
  try {
    let blob = state.ttsBlobCache[cacheKey] || null;
    if (!blob) {
      const res = await fetch("/api/voice/tts", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Shop-Id": state.shopId || "aura" },
        body: JSON.stringify({ text: spoken, lang: arabic ? "ar" : "en" }),
        signal: ac.signal,
      });
      if (seq !== state.speakSeq) return;
      if (!res.ok) throw new Error(await res.text());
      blob = await res.blob();
      // Cache short phrases (greeting/filler) for instant replay
      if (spoken.length < 80) state.ttsBlobCache[cacheKey] = blob;
    }
    if (seq !== state.speakSeq) return;
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    state.audioEl = audio;
    audio.onended = () => {
      if (seq !== state.speakSeq) return;
      URL.revokeObjectURL(url);
      state.audioEl = null;
      state.speaking = false;
      voiceBox.classList.remove("speaking");
      if (onDone) onDone();
    };
    audio.onerror = () => {
      if (seq !== state.speakSeq) return;
      URL.revokeObjectURL(url);
      state.audioEl = null;
      state.speaking = false;
      voiceBox.classList.remove("speaking");
      // Never fall back to a different browser voice mid-call.
      setVoiceStatus(arabic ? "Arabic audio failed — retry call" : "English audio failed — retry call");
      if (onDone) onDone();
    };
    await audio.play();
  } catch (e) {
    if (e?.name === "AbortError" || seq !== state.speakSeq) return;
    state.speaking = false;
    voiceBox.classList.remove("speaking");
    // Keep the locked Call persona — no browser-voice swap.
    setVoiceStatus(arabic ? `Arabic TTS error: ${e.message || e}` : `English TTS error: ${e.message || e}`);
    if (onDone) onDone();
  }
}

function speak(text, onDone, ttsLang) {
  stopSpeaking();
  // Voice lock wins over reply language / server tts_lang — same voice every turn.
  const lang = resolveSpeakLang(text, state.callVoiceLock || ttsLang || state.ttsLang || callLangPref());
  let spoken = cleanSpeechText(text, lang);
  // If Call is locked to Arabic but the draft is English-only, keep Salma by not falling back to Jenny.
  if (lang.startsWith("ar") && spoken && !/[\u0600-\u06FF]/.test(spoken)) {
    // Still speak with Salma (Edge can read Latin); do not switch to Jenny.
  }
  if (lang.startsWith("en") && spoken) {
    spoken = spoken.replace(/[\u0600-\u06FF]+/g, " ").replace(/\s{2,}/g, " ").trim() || spoken;
  }
  if (!spoken) {
    if (onDone) onDone();
    return;
  }
  const seq = state.speakSeq;
  state.speaking = true;
  state.lastBotSpeech = spoken;
  state.lastBotSpeechAt = Date.now();
  voiceBox.classList.add("speaking");
  if (state.callRemoteMuted) {
    state.speaking = false;
    voiceBox.classList.remove("speaking");
    setVoiceStatus("Incoming voice muted.");
    if (onDone) onDone();
    return;
  }
  // Locked Call voice: Salma (ar) or Jenny (en) for the whole call.
  if (lang.startsWith("ar")) {
    speakNeural(spoken, "ar", onDone, seq);
    return;
  }
  speakNeural(spoken, "en", onDone, seq);
}

function clearSilenceWatch() {
  if (state.silenceTimer) {
    clearTimeout(state.silenceTimer);
    state.silenceTimer = null;
  }
}

function armSilenceWatch() {
  clearSilenceWatch();
  if (!state.callLive) return;
  state.silenceTimer = setTimeout(() => {
    if (!state.callLive || state.callBusy || state.speaking || state.holdTalk) {
      armSilenceWatch();
      return;
    }
    const pref = callLangPref();
    speak(stillThereFor(pref), () => armSilenceWatch(), ttsLocale(pref));
  }, 14000);
}

async function sendVoice(transcript, conf = 0.92) {
  if (!state.callLive || state.callBusy) return;
  if (state.customerMutedByOps) {
    setVoiceStatus("Your mic is muted by support.");
    return;
  }
  syncSelectedPhone();
  const t = (transcript || "").trim();
  if (!t) return;
  // Ignore speaker echo of our own greeting / last reply (causes «مرحبا سارة» loops)
  if (isBotEcho(t)) {
    setVoiceStatus(
      callLangPref() === "en" ? "Listening…" : "عم اسمعك…"
    );
    return;
  }
  state.callBusy = true;
  clearSilenceWatch();
  stopListening(true);
  // Keep the Call's locked voice. Content language may follow speech, but TTS persona never swaps.
  const heard = detectSpokenLang(t);
  let pref = callLangPref();
  const voiceKey = lockedCallVoiceKey();
  if (heard) {
    // Allow ar <-> arabizi content sticky only when Call is already Arabic-locked.
    if (voiceKey === "ar" && (heard === "ar" || heard === "arabizi")) {
      pref = heard;
      state.language = heard;
      const sel = document.getElementById("callLangSelect");
      if (sel && (heard === "ar" || heard === "arabizi")) sel.value = heard;
    } else if (voiceKey === "en") {
      // English-locked Call: keep Jenny even if STT hears Arabizi fragments.
      pref = "en";
      state.language = "en";
    }
  }
  state.ttsLang = voiceKey === "ar" ? "ar-EG" : "en-US";
  const arabicMode = voiceKey === "ar";
  setVoiceStatus(arabicMode ? "عم فكر…" : "Thinking…");
  // Only speak filler if the reply is slow — avoids late filler overlapping the answer
  clearFillerTimer();
  if (!state.aiMuted) {
    state.fillerTimer = setTimeout(() => {
      state.fillerTimer = null;
      if (!state.callBusy || state.aiMuted) return;
      speak(fillerFor(voiceKey === "ar" ? "ar" : "en"), null, state.ttsLang);
    }, 450);
  }
  try {
    const data = await api("/voice/utterance", {
      method: "POST",
      body: JSON.stringify({
        transcript: t,
        phone: state.phone,
        session_id: state.sessionId,
        stt_confidence: conf,
        shop_id: state.shopId,
        language_pref: pref,
      }),
    });
    clearFillerTimer();
    stopSpeaking();
    updateMeta(data);
    await syncChatFromServer({ reset: false });
    if (data.ai_muted || data.human_mode || data.skip_tts || !data.text) {
      setHumanHandoffUi(true, data.handoff?.id || state.handoffId);
      setVoiceStatus("AI muted — human agent replies from Ops.");
      state.callBusy = false;
      if (state.callLive) startListening();
      loadRedactedHistory();
      return;
    }
    // Never let server language flip the Call voice mid-conversation.
    state.ttsLang = voiceKey === "ar" ? "ar-EG" : "en-US";
    if (voiceKey === "ar" && (data.language === "ar" || data.language === "arabizi")) {
      state.language = data.language;
    } else if (voiceKey === "en") {
      state.language = "en";
    }
    const tts = data.tts || data.text;
    speak(
      tts,
      () => {
        state.callBusy = false;
        if (state.callLive) startListening();
      },
      state.ttsLang
    );
    loadRedactedHistory();
  } catch (e) {
    stopSpeaking();
    system(`Error: ${e.message}`);
    state.callBusy = false;
    if (state.callLive) startListening();
  }
}

function stopListening(clearRec) {
  try {
    if (state.recognition) {
      state.recognition.onresult = null;
      state.recognition.onend = null;
      state.recognition.onerror = null;
      state.recognition.onspeechstart = null;
      try {
        state.recognition.stop();
      } catch (_) {}
      try {
        state.recognition.abort();
      } catch (_) {}
    }
  } catch (_) {}
  if (clearRec) state.recognition = null;
  voiceBox.classList.remove("listening");
}

function listeningStatus(pref) {
  if (pref === "ar" || pref === "arabizi") return "المكالمة مفتوحة — تكلم بالعربي، الرد بالعربي";
  return "Call open — speak anytime";
}

function startListening() {
  const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SpeechRecognition) {
    setVoiceStatus("Browser speech unavailable — use chips or type.");
    return;
  }
  if (!state.callLive || state.callBusy || state.callMicMuted || state.customerMutedByOps || state.aiMuted) return;
  stopListening(true);
  clearSilenceWatch();
  const rec = new SpeechRecognition();
  state.recognition = rec;
  const pref = callLangPref();
  rec.lang = sttLocale(pref);
  rec.continuous = true;
  rec.interimResults = true;
  rec.maxAlternatives = 1;
  let finalBuf = "";
  let bestConf = 0.9;
  let settleTimer = null;

  rec.onstart = () => {
    voiceBox.classList.add("listening");
    setVoiceStatus(listeningStatus(pref));
    armSilenceWatch();
  };
  rec.onspeechstart = () => {
    // Barge-in: talking over the bot stops TTS and unblocks the next utterance
    if (state.speaking || state.callBusy) interruptBotForUser();
    clearSilenceWatch();
  };
  rec.onresult = (ev) => {
    if (state.callBusy || state.speaking) return; // never capture while bot thinks/talks
    let interim = "";
    for (let i = ev.resultIndex; i < ev.results.length; i++) {
      const alt = ev.results[i][0];
      const piece = alt.transcript;
      if (typeof alt.confidence === "number" && alt.confidence > 0) bestConf = alt.confidence;
      if (ev.results[i].isFinal) finalBuf += piece + " ";
      else interim += piece;
    }
    if (interim) setVoiceStatus(`Hearing: ${interim}`);
    if (settleTimer) clearTimeout(settleTimer);
    if (finalBuf.trim()) {
      settleTimer = setTimeout(() => {
        const utterance = finalBuf.trim();
        finalBuf = "";
        if (utterance) sendVoice(utterance, Math.max(bestConf, 0.55));
      }, 700);
    }
  };
  rec.onerror = (ev) => {
    if (ev.error === "no-speech" || ev.error === "aborted") return;
    const pref = callLangPref();
    // Chromium on Windows often rejects ar-SA; retry ar-EG then keep Call usable via chips
    if (ev.error === "language-not-supported" || ev.error === "service-not-allowed") {
      if ((pref === "ar" || pref === "arabizi") && rec.lang !== "ar-EG") {
        try {
          rec.lang = "ar-EG";
          rec.start();
          setVoiceStatus("عم اسمعك (عربي)…");
          return;
        } catch (_) {}
      }
      setVoiceStatus("الميكروفون العربي غير متاح — استخدم الأزرار أو اكتب بالعربي.");
      return;
    }
    // Transient network glitches — auto-reopen instead of leaving Call dead
    if (ev.error === "network" || ev.error === "audio-capture") {
      setVoiceStatus(
        pref === "ar" || pref === "arabizi"
          ? "إعادة فتح الميكروفون… أو استخدم الأزرار"
          : "Reopening mic… or use chips"
      );
      setTimeout(() => {
        if (state.callLive && !state.callBusy) startListening();
      }, 900);
      return;
    }
    setVoiceStatus(`Mic error: ${ev.error}. Tap Mic to reopen.`);
  };
  rec.onend = () => {
    voiceBox.classList.remove("listening");
    // Keep the line open like a real call
    if (state.callLive && !state.callBusy) {
      setTimeout(() => {
        if (state.callLive && !state.callBusy) startListening();
      }, 280);
    }
  };
  try {
    rec.start();
  } catch (_) {
    setTimeout(() => {
      if (state.callLive && !state.callBusy) {
        try {
          rec.start();
        } catch (__) {
          setVoiceStatus("Could not open mic — allow permission, then tap Mic.");
        }
      }
    }, 400);
  }
}

async function greetOnCall() {
  if (state.greetedOnCall) {
    // Already greeted this call — don't say «مرحبا سارة» again
    state.callBusy = false;
    startListening();
    return;
  }
  setVoiceStatus("Connecting…");
  state.callBusy = true;
  clearSilenceWatch();
  const pref = callLangPref();
  state.language = pref;
  state.ttsLang = ttsLocale(pref);
  // Same Levantine line as server TTS (never dense MSA tashkeel — that sounded robotic)
  const instant =
    pref === "ar" || pref === "arabizi"
      ? "أهلين. أنا شوببوت. قلّي عن طلبَك، أو عن الإرجاع."
      : "Hi. I'm ShopBot. Tell me about your order or return.";
  state.greetedOnCall = true;
  addBubble("bot", instant);
  const hello = pref === "ar" || pref === "arabizi" ? "مرحبا" : "Hello";
  // Prefetch filler while greeting plays so the next turn isn't late
  prefetchCallTts(pref);
  // Mark session greeted in background — don't block / don't re-speak server intro
  api("/voice/utterance", {
    method: "POST",
    body: JSON.stringify({
      transcript: hello,
      phone: state.phone,
      session_id: state.sessionId,
      stt_confidence: 0.99,
      shop_id: state.shopId,
      language_pref: pref,
    }),
  })
    .then((data) => updateMeta(data))
    .catch(() => {});
  speak(
    instant,
    () => {
      state.callBusy = false;
      setTimeout(() => {
        if (state.callLive && !state.callBusy) startListening();
      }, 350);
    },
    ttsLocale(pref)
  );
}

function syncSelectedPhone() {
  if (phoneSelect && phoneSelect.value) state.phone = phoneSelect.value;
  return state.phone;
}

function startCall() {
  ensureVoices();
  syncSelectedPhone();
  state.callLive = true;
  state.greetedOnCall = false;
  state.lastBotSpeech = "";
  state.ttsBlobCache = {};
  lockCallVoiceFromPref(callLangPref());
  state.callMicMuted = false;
  state.callRemoteMuted = false;
  setCallMuteUi();
  voiceBox.classList.add("live");
  system("Call connected — line stays open, talk naturally");
  prefetchCallTts(callLangPref());
  // Poll so Ops human replies land (and speak) during an active Call handoff
  startMessagePoll();
  greetOnCall();
  if (state.aiMuted) startCustomerVoiceRelay();
}

function endCall() {
  state.callLive = false;
  state.callBusy = false;
  state.holdTalk = false;
  state.greetedOnCall = false;
  state.callVoiceLock = null;
  state.callMicMuted = false;
  state.callRemoteMuted = false;
  setCallMuteUi();
  clearSilenceWatch();
  stopListening(true);
  stopCustomerVoiceRelay();
  stopSpeaking();
  voiceBox.classList.remove("live", "listening", "speaking");
  setVoiceStatus("Call ended.");
  system("Call ended");
}

async function setChannel(ch) {
  if (ch === state.channel && state.sessionId) {
    // Same channel — keep current chat; just re-sync
    await syncChatFromServer({ reset: false });
    return;
  }
  if (state.callLive) endCall();
  // Remember current channel session before switching away
  if (state.sessionId) rememberSession(state.sessionId);
  state.channel = ch;
  applyChannelSkin(ch);
  // Restore that channel's chat if we already had one — never wipe DB history
  await newSession({ forceFresh: false });
}

document.querySelectorAll(".channel-card").forEach((t) =>
  t.addEventListener("click", () => setChannel(t.dataset.channel))
);
document.getElementById("callLangSelect")?.addEventListener("change", (e) => {
  const lang = e.target.value;
  state.language = lang;
  // Explicit user change is the only allowed mid-call voice switch.
  lockCallVoiceFromPref(lang);
  if (!state.callLive) return;
  const announce =
    lang === "ar" || lang === "arabizi"
      ? "تمام. رح أحكي بالعربي."
      : "Okay. I'll speak English now.";
  // Restart STT in the new listen locale after the announce
  stopListening(true);
  speak(
    announce,
    () => {
      if (state.callLive && !state.callBusy) startListening();
    },
    state.ttsLang
  );
});
document.getElementById("btnSend").onclick = sendText;
document.getElementById("btnCart")?.addEventListener("click", () => {
  focusCartPanel();
  refreshCart();
});
document.getElementById("btnReport")?.addEventListener("click", reportProblem);
document.getElementById("btnLoadHistory")?.addEventListener("click", loadRedactedHistory);
document.getElementById("btnReset").onclick = () => {
  if (state.callLive) endCall();
  clearRememberedSession(state.channel);
  try {
    localStorage.removeItem(LAST_ACTIVE_KEY);
  } catch (_) {}
  newSession({ forceFresh: true });
};
textInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    sendText();
  }
});
document.getElementById("btnCallStart").onclick = startCall;
document.getElementById("btnCallEnd").onclick = endCall;
document.getElementById("btnListen").onclick = () => {
  if (!state.callLive) startCall();
  else if (state.aiMuted) {
    setVoiceStatus("Human support joined — your live voice is relayed directly.");
  } else if (!state.callBusy && !state.callMicMuted) {
    startListening();
  }
};
document.getElementById("btnMuteCustomer").onclick = () => {
  state.callMicMuted = !state.callMicMuted;
  setCallMuteUi();
  if (state.callMicMuted) {
    stopListening(true);
    stopCustomerVoiceRelay();
    setVoiceStatus("Your mic is muted.");
  } else if (state.callLive && !state.callBusy) {
    setVoiceStatus("Your mic is live.");
    startListening();
    if (state.aiMuted) startCustomerVoiceRelay();
  }
};
document.getElementById("btnMuteHuman").onclick = () => {
  state.callRemoteMuted = !state.callRemoteMuted;
  setCallMuteUi();
  if (state.callRemoteMuted) {
    stopSpeaking();
    setVoiceStatus("Human/agent voice muted.");
  } else {
    setVoiceStatus("Human/agent voice unmuted.");
  }
};

async function boot() {
  ensureVoices();
  const resume = readResumeParams();
  if (resume?.channel) state.channel = resume.channel === "call" ? "voice" : resume.channel;
  if (resume?.shopId) state.shopId = resume.shopId;
  if (resume?.phone) state.phone = resume.phone;
  applyChannelSkin(state.channel);
  const health = await api("/health");
  document.getElementById("ver").textContent = health.version;
  renderLlmBanner(health.llm || { available: false, provider: "none" });
  const shops = await api("/shops");
  const shopSelect = document.getElementById("shopSelect");
  shopSelect.innerHTML = (shops.shops || [])
    .map((s) => `<option value="${s.shop_id}">${s.name}</option>`)
    .join("");
  if (resume?.shopId && [...shopSelect.options].some((o) => o.value === resume.shopId)) {
    shopSelect.value = resume.shopId;
    state.shopId = resume.shopId;
  } else {
    state.shopId = shopSelect.value || "aura";
  }
  shopSelect.onchange = async () => {
    if (state.sessionId) rememberSession(state.sessionId);
    state.shopId = shopSelect.value;
    if (state.callLive) endCall();
    await loadPhones();
    await newSession({ forceFresh: false });
  };
  phoneSelect.onchange = async () => {
    if (state.sessionId) rememberSession(state.sessionId);
    state.phone = phoneSelect.value;
    if (state.callLive) endCall();
    await newSession({ forceFresh: false });
  };
  await loadPhones();
  const last = lastActiveSession();
  const explicitResume =
    !!resume?.sessionId &&
    (() => {
      try {
        const q = new URLSearchParams(window.location.search);
        return q.get("resume") === "1" || q.get("keep_history") === "1" || q.get("customer_view") === "1";
      } catch (_) {
        return false;
      }
    })();
  // Ops/handoff deep-link wins; otherwise the New-session last-active wins over a stale URL session_id
  const prefer =
    explicitResume && resume?.sessionId
      ? resume
      : last?.sessionId
        ? last
        : resume?.sessionId
          ? resume
          : null;
  if (prefer?.sessionId) {
    try {
      if (prefer.channel) {
        state.channel = prefer.channel === "call" ? "voice" : prefer.channel;
        applyChannelSkin(state.channel);
      }
      if (prefer.shopId && [...shopSelect.options].some((o) => o.value === prefer.shopId)) {
        shopSelect.value = prefer.shopId;
        state.shopId = prefer.shopId;
      }
      if (prefer.phone) {
        state.phone = prefer.phone;
        if ([...phoneSelect.options].some((o) => o.value === prefer.phone)) phoneSelect.value = prefer.phone;
      }
      await resumeSession(prefer);
      return;
    } catch (e) {
      if (explicitResume) {
        system(`Resume failed (${e.message}) — starting a fresh session. Prior DB messages were not deleted.`);
      }
      clearRememberedSession(prefer.channel, { shopId: prefer.shopId, phone: prefer.phone });
    }
  }
  await newSession({ forceFresh: false });
}

boot().catch((e) => system(`Boot error: ${e.message}`));
