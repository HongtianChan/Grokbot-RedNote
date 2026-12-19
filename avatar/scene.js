import { playOpen, playClose } from "./sfx.js";

const statusEl = document.getElementById("status");
const quotaEl = document.getElementById("quota");

// Official Grok Bot ogicon: body #E5050F, opaque white eyes.
// Hex so dark theme cannot invert the body. eyeColor paints the eyes
// instead of cutting them out as transparent holes.
// Live avatar runs at 60 fps via the official engine (rAF, maxFrameRate 60).
const ROBOT = {
  color: "#E5050F",
  eyeColor: "#FFFFFF",
  shape: "blob",
  reducedMotion: false,
  maxFrameRate: 60,
};

// Official `loading` uses the `progress` morph. The engine's morph
// duration table gives progress 2.5s per shot, then a 1.5s rest before
// it would loop. Play that shot once as the completion beat.
const LOADING_ONCE_MS = 2500;
const DONE_HOLD_MS = 1600;
const LANG_KEY = "grokbot-rednote-lang";
const COPY = {
  zh: {
    searching: "搜索中",
    searchingFor: "搜索中 · {q}",
    opening: "打开笔记中",
    done: "搜索完成！",
    limit: "今日搜索次数已用完",
    error: "出错了",
    leftToday: "今日剩余 {left}/{cap}",
    idleLines: [
      "今天想搜索什么呢",
      "右键可以关掉我",
      "拍拍我",
    ],
    results: "结果",
    showResults: "查看结果",
    switchLang: "换成英文？",
    clear: "清空",
    noResults: "暂无结果",
    resultsCleared: "结果已清空",
    clearFailed: "清空失败，请重试",
    untitled: "(无标题)",
    likes: "赞",
    wanLikes: "万赞",
    notes: "{n} 条",
    search: "搜索",
  },
  en: {
    searching: "Searching",
    searchingFor: "Searching · {q}",
    opening: "Opening note",
    done: "Search complete",
    limit: "Daily search limit reached",
    error: "Something went wrong",
    leftToday: "{left}/{cap} left today",
    idleLines: [
      "What shall we search?",
      "Right-click me to close",
      "Give me a pat",
    ],
    results: "Results",
    showResults: "Show results",
    switchLang: "Switch to Chinese?",
    clear: "Clear",
    noResults: "No results",
    resultsCleared: "Results cleared",
    clearFailed: "Could not clear. Try again.",
    untitled: "(Untitled)",
    likes: "likes",
    wanLikes: "k likes",
    notes: "{n} notes",
    search: "Search",
  },
};

let lang = "en";
try {
  const saved = localStorage.getItem(LANG_KEY);
  if (saved === "en" || saved === "zh") lang = saved;
} catch (_err) {
  lang = "en";
}

let statusKey = "";
let statusQuery = "";
let lastScenePayload = null;
let lastRecords = null;
let recordsNoteKey = "";

function t(key) {
  const pack = COPY[lang] || COPY.zh;
  return pack[key] || COPY.zh[key] || key;
}

function fill(key, values) {
  return Object.entries(values || {}).reduce(
    (text, [name, value]) => text.replaceAll("{" + name + "}", String(value)),
    t(key)
  );
}

let seq = 0;
let currentActivity = null;
let phase = "idle"; // "idle" | "waiting" | "completing" | "limited" | "error"
const actorSlot = document.getElementById("actor-slot");
let loadingStartedAt = 0;
let holdTimer = 0;

function paint(state, reset) {
  if (!window.setAvatar) return;
  window.setAvatar({
    state,
    color: ROBOT.color,
    eyeColor: ROBOT.eyeColor,
    shape: ROBOT.shape,
    reducedMotion: false,
    maxFrameRate: ROBOT.maxFrameRate,
    isPlaying: true,
    visible: true,
    reset: !!reset,
  });
}

function labelFor(payload) {
  if (!payload || !payload.busy) return { key: "", query: "" };
  if (payload.activity === "search") {
    const q = String(payload.keyword || "").trim();
    if (q && q.length <= 24 && !/^https?:/i.test(q)) return { key: "searchingFor", query: q };
    return { key: "searching", query: "" };
  }
  if (payload.activity === "note") return { key: "opening", query: "" };
  return { key: "", query: "" };
}

function liveStatusText() {
  if (!statusKey) return "";
  if (statusKey === "searchingFor") return fill("searchingFor", { q: statusQuery });
  return t(statusKey);
}

function showLiveStatus(key, query) {
  statusKey = key || "";
  statusQuery = query || "";
  if (statusEl) {
    const steady = statusKey === "done" || statusKey === "limit" || statusKey === "error";
    statusEl.classList.toggle("steady", steady);
  }
  setStatusText(liveStatusText());
}

function setStatusText(text) {
  if (text) {
    statusEl.textContent = text;
    statusEl.classList.add("on");
    return;
  }
  statusEl.classList.remove("on");
  window.setTimeout(() => {
    if (!statusEl.classList.contains("on")) statusEl.textContent = "";
  }, 260);
}

function clearHold() {
  if (holdTimer) {
    clearTimeout(holdTimer);
    holdTimer = 0;
  }
}

async function waitForSetAvatar() {
  if (!document.querySelector("#avatar")) return false;
  const started = Date.now();
  while (!window.setAvatar) {
    if (Date.now() - started > 4000) return false;
    await new Promise((r) => setTimeout(r, 40));
  }
  return true;
}

// Standby is official `idle`: neutral eyes, looping. `happy` is the
// Done_A celebration, and its smile is the face that showed up when a
// search finished. `sad` is the error face (Blocked_B).
//
// In-flight search uses `streaming`. It keeps the eyes and a moving body.
// `searching` is the radar morph: it hides the eyes and leaves a still
// red circle, and that circle survives a later state change.
//
// When busy ends, the avatar is mounted again in `idle`. Updating the
// existing mount does not clear a held streaming face, so the circle
// would stay.

function isLimitState(payload) {
  return !!(
    payload &&
    (payload.limit_reached || payload.scene === "limit" || payload.activity === "limit")
  );
}

function isErrorState(payload) {
  if (!payload || isLimitState(payload)) return false;
  return !!(payload.scene === "error" || payload.error_state);
}

function hideCrying() {
  if (actorSlot) actorSlot.classList.remove("crying");
  if (statusEl) statusEl.classList.remove("steady");
}

function showCrying(kind, textKey) {
  clearHold();
  hideCrying();
  phase = kind;
  currentActivity = kind;
  if (actorSlot) actorSlot.classList.add("crying");
  showLiveStatus(textKey);
  if (window.setAvatar) paint("sad");
}

const QUOTA_ROTATE_MS = 4500;
let quotaSlide = 0;
let quotaTimer = 0;
let quotaFade = 0;
let lastQuota = null;
let idleRoundDone = false;

function idleLines() {
  const chatter = COPY[lang] && COPY[lang].idleLines;
  return Array.isArray(chatter) ? chatter.slice() : [];
}

function stopQuotaMotion() {
  if (quotaTimer) {
    window.clearInterval(quotaTimer);
    quotaTimer = 0;
  }
  if (quotaFade) {
    window.clearTimeout(quotaFade);
    quotaFade = 0;
  }
}

function hideQuota() {
  stopQuotaMotion();
  if (!quotaEl) return;
  quotaEl.classList.remove("on", "empty");
  quotaEl.hidden = true;
  quotaEl.textContent = "";
}

function paintQuotaText(text, dim, immediate) {
  if (!quotaEl) return;
  const apply = () => {
    quotaFade = 0;
    if (!quotaEl) return;
    quotaEl.textContent = text;
    quotaEl.classList.toggle("empty", dim);
    quotaEl.hidden = false;
    quotaEl.classList.add("on");
  };
  if (quotaFade) {
    window.clearTimeout(quotaFade);
    quotaFade = 0;
  }
  if (immediate) {
    apply();
    return;
  }
  quotaEl.classList.remove("on");
  quotaFade = window.setTimeout(apply, 220);
}

function showSearchQuota() {
  stopQuotaMotion();
  idleRoundDone = true;
  if (!quotaEl || !lastQuota) {
    hideQuota();
    return;
  }
  paintQuotaText(fill("leftToday", lastQuota), lastQuota.left <= 0, true);
}

function startIdleRound() {
  if (idleRoundDone || quotaTimer) return;
  const lines = idleLines();
  if (!lines.length) {
    idleRoundDone = true;
    hideQuota();
    return;
  }
  quotaSlide = 0;
  paintQuotaText(lines[0], false, true);
  quotaTimer = window.setInterval(() => {
    quotaSlide += 1;
    const current = idleLines();
    if (quotaSlide >= current.length) {
      idleRoundDone = true;
      hideQuota();
      return;
    }
    paintQuotaText(current[quotaSlide], false, false);
  }, QUOTA_ROTATE_MS);
}

function updateQuota(payload) {
  if (!quotaEl) return;
  const cap = Number(payload && payload.search_cap);
  const left = Number(payload && payload.searches_left);
  const searching = !!(payload && payload.busy);
  if (!Number.isFinite(cap) || cap <= 0 || !Number.isFinite(left)) {
    lastQuota = null;
  } else {
    const remaining = Math.max(0, Math.min(Math.floor(left), Math.floor(cap)));
    lastQuota = { left: remaining, cap: Math.floor(cap) };
  }
  if (searching) {
    showSearchQuota();
    return;
  }
  if (idleRoundDone) {
    hideQuota();
    return;
  }
  if (quotaTimer) {
    const lines = idleLines();
    if (quotaSlide < lines.length) paintQuotaText(lines[quotaSlide], false, true);
    return;
  }
  startIdleRound();
}

function settleIdle() {
  const finishedSearch = phase === "waiting" && currentActivity === "search";
  clearHold();
  hideCrying();
  const token = ++seq;
  phase = "idle";
  currentActivity = null;
  if (finishedSearch) {
    showLiveStatus("done");
    setChatOpen(true);
    holdTimer = window.setTimeout(() => {
      holdTimer = 0;
      if (token !== seq) return;
      if (phase !== "idle") return;
      showLiveStatus("");
      paint("idle", true);
    }, DONE_HOLD_MS);
  } else {
    showLiveStatus("");
  }
  if (window.setAvatar) {
    paint(finishedSearch ? "happy" : "idle", true);
    return;
  }
  void waitForSetAvatar().then((ok) => {
    if (!ok || token !== seq) return;
    if (phase !== "idle") return;
    paint(finishedSearch ? "happy" : "idle", true);
  });
}

window.setScene = async function setScene(payload) {
  lastScenePayload = payload;
  updateQuota(payload);
  const activity = payload && payload.busy ? payload.activity : null;

  // A running search is not a failure. Error and limit only show once
  // the bridge is idle, otherwise the wait pose is replaced by 出错了.
  if (activity) {
    clearHold();
    hideCrying();
    const label = labelFor(payload);
    showLiveStatus(label.key, label.query);
    currentActivity = activity;
    phase = "waiting";
    loadingStartedAt = Date.now();
    const token = ++seq;
    if (await waitForSetAvatar()) {
      if (token !== seq) return;
      if (phase !== "waiting") return;
      paint("streaming");
    }
    return;
  }

  if (isLimitState(payload)) {
    if (phase === "limited") {
      showLiveStatus("limit");
      return;
    }
    const token = ++seq;
    showCrying("limited", "limit");
    if (!window.setAvatar) {
      void waitForSetAvatar().then((ok) => {
        if (!ok || token !== seq) return;
        if (phase !== "limited") return;
        paint("sad");
      });
    }
    return;
  }

  if (isErrorState(payload)) {
    if (phase === "error") {
      showLiveStatus("error");
      return;
    }
    const token = ++seq;
    showCrying("error", "error");
    if (!window.setAvatar) {
      void waitForSetAvatar().then((ok) => {
        if (!ok || token !== seq) return;
        if (phase !== "error") return;
        paint("sad");
      });
    }
    return;
  }

  if (phase === "idle") return;
  settleIdle();
};

window.__xhsScene = function __xhsScene() {
  return {
    currentActivity,
    phase,
    holdTimer,
    loadingStartedAt,
    seq,
    loadingOnceMs: LOADING_ONCE_MS,
    minLoadingMs: LOADING_ONCE_MS,
    statusText: statusEl ? statusEl.textContent : "",
  };
};

function likeCount(note) {
  if (!note) return null;
  const raw = note.likes_count;
  if (raw !== null && raw !== undefined && raw !== "" && Number.isFinite(Number(raw))) {
    return Number(raw);
  }
  let text = String(note.likes || "").trim().replace(/,/g, "").replace(/^(点赞|赞)\s*/, "");
  text = text.replace(/\+$/, "").trim();
  if (!text) return null;
  let mult = 1;
  const suffix = text.slice(-1);
  if (suffix === "万" || suffix === "萬" || suffix === "w" || suffix === "W") {
    mult = 10000;
    text = text.slice(0, -1);
  } else if (suffix === "k" || suffix === "K") {
    mult = 1000;
    text = text.slice(0, -1);
  }
  const n = Number(text);
  return Number.isFinite(n) ? n * mult : null;
}

function formatLikes(value) {
  if (value === null || value === undefined || value === "") return "";
  const n = Number(value);
  if (!Number.isFinite(n)) return "";
  if (lang === "en") {
    if (n >= 1000) {
      const k = n / 1000;
      const text = k >= 10 ? String(Math.round(k)) : String(Math.round(k * 10) / 10);
      return text + t("wanLikes");
    }
    return n.toLocaleString("en-US") + " " + t("likes");
  }
  if (n >= 10000) {
    const wan = n / 10000;
    const text = wan >= 10 ? String(Math.round(wan)) : String(Math.round(wan * 10) / 10);
    return text + t("wanLikes");
  }
  return n.toLocaleString("en-US") + t("likes");
}

function escapeHtml(value) {
  return String(value || "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function noteItem(note) {
  const url = String((note && note.url) || "").trim();
  const title = String((note && note.title) || "").trim() || t("untitled");
  const author = String((note && note.author) || "").trim();
  const group = String((note && note.group) || "").trim();
  const likes = formatLikes(likeCount(note));
  const meta = [author, likes, group].filter(Boolean).join(" · ");
  const href = url ? escapeHtml(url) : "";
  const inner = `<span class="note-title">${escapeHtml(title)}</span><span class="note-meta">${escapeHtml(meta)}</span>`;
  if (href) {
    return `<li><a href="${href}" rel="noopener noreferrer">${inner}</a></li>`;
  }
  return `<li><div class="note-title">${inner}</div></li>`;
}

function formatRecordTime(value) {
  const text = String(value || "").trim();
  if (!text) return "";
  return text.replace("T", " ").replace(/[+-]\d{2}:\d{2}$/, "").replace(/Z$/, "");
}

function renderRecords(payload) {
  lastRecords = payload;
  const listEl = document.getElementById("records-list");
  const emptyEl = document.getElementById("records-empty");
  const noteEl = document.getElementById("records-status");
  const headingEl = document.getElementById("records-toggle-label");
  const clearBtn = document.getElementById("clear-records");
  if (!listEl) return;

  const records = Array.isArray(payload && payload.records) ? payload.records : [];
  if (headingEl) headingEl.textContent = records.length ? t("results") + " " + records.length : t("results");
  if (clearBtn) {
    clearBtn.textContent = t("clear");
    clearBtn.disabled = records.length === 0;
  }
  if (emptyEl) emptyEl.textContent = t("noResults");
  if (records.length) recordsNoteKey = "";
  if (noteEl) {
    if (recordsNoteKey) {
      noteEl.hidden = false;
      noteEl.textContent = t(recordsNoteKey);
    } else if (records.length) {
      noteEl.hidden = true;
    }
  }

  if (!records.length) {
    listEl.innerHTML = "";
    if (emptyEl) emptyEl.hidden = false;
    return;
  }

  if (emptyEl) emptyEl.hidden = true;
  listEl.innerHTML = records.map((record) => {
    const query = String((record && record.query) || "").trim() || t("search");
    const count = Number(record && record.count);
    const when = formatRecordTime(record && record.ts);
    const countText = Number.isFinite(count) ? fill("notes", { n: count }) : "";
    const meta = [when, countText].filter(Boolean).join(" · ");
    const notes = Array.isArray(record && record.notes) ? record.notes : [];
    return `<li class="record"><h3 class="record-query">${escapeHtml(query)}</h3><p class="record-meta">${escapeHtml(meta)}</p><ol class="note-list">${notes.map(noteItem).join("")}</ol></li>`;
  }).join("");
}

async function fetchRecords() {
  const response = await fetch("/records", { cache: "no-store" });
  if (!response.ok) throw new Error("records " + response.status);
  return response.json();
}

async function pollRecords() {
  if (!document.getElementById("records-list")) return;
  try {
    const data = await fetchRecords();
    renderRecords(data);
  } catch (_err) {
    // Keep the last painted list if the service is briefly unreachable.
  }
}

async function clearRecords() {
  const noteEl = document.getElementById("records-status");
  const clearBtn = document.getElementById("clear-records");
  if (clearBtn) clearBtn.disabled = true;
  try {
    const response = await fetch("/clear-records", {
      method: "POST",
      cache: "no-store",
    });
    const data = await response.json();
    if (!response.ok || !data || data.ok === false) {
      throw new Error((data && data.error) || "clear failed");
    }
    fetch("/clear-results", {
      method: "POST",
      cache: "no-store",
    }).catch(() => {});
    recordsNoteKey = "resultsCleared";
    renderRecords({ records: [], count: 0 });
    await pollRecords();
    if (noteEl && !(data.records && data.records.length)) {
      recordsNoteKey = "resultsCleared";
      noteEl.hidden = false;
      noteEl.textContent = t(recordsNoteKey);
    }
  } catch (_err) {
    if (noteEl) {
      recordsNoteKey = "clearFailed";
      noteEl.hidden = false;
      noteEl.textContent = t(recordsNoteKey);
    }
    if (clearBtn) clearBtn.disabled = false;
    await pollRecords();
  }
}

function setChatOpen(open) {
  const mid = document.getElementById("mid");
  const thought = document.getElementById("thought");
  const stage = document.getElementById("stage-area");
  const next = !!open;
  const wasOpen = !!(mid && mid.classList.contains("chat"));
  if (mid) mid.classList.toggle("chat", next);
  if (next !== wasOpen) {
    if (next) playOpen();
    else playClose();
  }
  if (thought) thought.setAttribute("aria-hidden", open ? "false" : "true");
  if (stage) {
    stage.setAttribute("aria-expanded", open ? "true" : "false");
    stage.setAttribute("aria-label", t("showResults"));
  }
  const langButton = document.getElementById("lang-toggle");
  if (langButton) langButton.setAttribute("aria-hidden", open ? "false" : "true");
  const handlers = window.webkit && window.webkit.messageHandlers;
  if (handlers && handlers.pet) handlers.pet.postMessage(open ? "open" : "close");
}

window.setThoughtOpen = setChatOpen;

function playBotHop() {
  if (!actorSlot) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  actorSlot.classList.remove("hop");
  void actorSlot.offsetWidth;
  actorSlot.classList.add("hop");
}

function bindChatToggle() {
  const stage = document.getElementById("stage-area");
  if (!stage || stage.dataset.chatBound === "1") return;
  stage.dataset.chatBound = "1";
  if (actorSlot && actorSlot.dataset.hopBound !== "1") {
    actorSlot.dataset.hopBound = "1";
    actorSlot.addEventListener("animationend", (event) => {
      if (event.target !== actorSlot || event.animationName !== "bot-hop") return;
      actorSlot.classList.remove("hop");
    });
  }
  const toggle = () => {
    playBotHop();
    const mid = document.getElementById("mid");
    setChatOpen(!(mid && mid.classList.contains("chat")));
  };
  stage.addEventListener("click", (event) => {
    event.stopPropagation();
    toggle();
  });
  stage.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    event.preventDefault();
    toggle();
  });
}

function startRecordsPanel() {
  if (!document.getElementById("thought")) return;
  bindChatToggle();
  const clearBtn = document.getElementById("clear-records");
  if (clearBtn) {
    clearBtn.addEventListener("click", () => {
      clearRecords().catch(() => {});
    });
  }
  pollRecords();
  window.setInterval(() => {
    pollRecords();
  }, 2000);
}

function applyLanguage() {
  document.documentElement.lang = lang === "en" ? "en" : "zh-Hans";
  const button = document.getElementById("lang-toggle");
  if (button) {
    button.textContent = t("switchLang");
    button.setAttribute("aria-label", t("switchLang"));
  }
  const headingEl = document.getElementById("records-toggle-label");
  const clearBtn = document.getElementById("clear-records");
  const emptyEl = document.getElementById("records-empty");
  const stage = document.getElementById("stage-area");
  if (stage) stage.setAttribute("aria-label", t("showResults"));
  if (!lastRecords && headingEl) headingEl.textContent = t("results");
  if (clearBtn) clearBtn.textContent = t("clear");
  if (emptyEl) emptyEl.textContent = t("noResults");
  if (lastRecords) renderRecords(lastRecords);
  if (statusKey && statusEl) statusEl.textContent = liveStatusText();
  if (lastScenePayload) updateQuota(lastScenePayload);
}

function bindLanguageToggle() {
  const button = document.getElementById("lang-toggle");
  if (!button || button.dataset.bound === "1") return;
  button.dataset.bound = "1";
  button.addEventListener("click", () => {
    lang = lang === "en" ? "zh" : "en";
    try {
      localStorage.setItem(LANG_KEY, lang);
    } catch (_err) {
      // The window still switches for this visit.
    }
    applyLanguage();
  });
}

async function boot() {
  bindLanguageToggle();
  applyLanguage();
  startRecordsPanel();
  if (await waitForSetAvatar()) paint("idle");
}

boot();

(function previewFromQuery() {
  try {
    const params = new URLSearchParams(window.location.search);
    const scene = params.get("preview") || params.get("scene");
    if (scene === "limit") {
      window.setScene({ limit_reached: true, scene: "limit", status_text: "今日搜索次数已用完" });
    } else if (scene === "error") {
      window.setScene({ error_state: true, scene: "error", status_text: "出错了" });
    }
  } catch (err) {
    // Ignore preview parse errors.
  }
})();
