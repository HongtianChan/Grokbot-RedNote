import { playClose, playOpen } from "./sfx.js";

const POLL_MS = 250;
let lastSignature = "";
let polling = false;

function signature(data) {
  if (!data) return "";
  return [
    data.busy,
    data.activity,
    data.keyword,
    data.limit_reached,
    data.error_state,
    data.scene,
    data.status_text,
    data.searches_left,
    data.search_cap,
  ].join("|");
}

async function poll() {
  if (polling) return;
  polling = true;
  try {
    const response = await fetch("/status", { cache: "no-store" });
    if (!response.ok || !window.setScene) return;
    const data = await response.json();
    const next = signature(data);
    if (next === lastSignature) return;
    lastSignature = next;
    window.setScene(data);
  } catch (_err) {
    // The service may still be starting, or it has already exited.
  } finally {
    polling = false;
  }
}

window.petSound = function (name) {
  if (name === "close") playClose();
  else if (name === "open") playOpen();
};

function hop() {
  const slot = document.getElementById("actor-slot");
  if (!slot) return;
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  slot.classList.remove("hop");
  void slot.offsetWidth;
  slot.classList.add("hop");
}

window.petHop = hop;

function host() {
  if (!window.chrome || !window.chrome.webview) return null;
  return window.chrome.webview;
}

window.addEventListener("pointerdown", (event) => {
  if (event.button !== 0) return;
  hop();
  const view = host();
  if (view) view.postMessage("drag");
});

window.addEventListener("contextmenu", (event) => {
  event.preventDefault();
  const view = host();
  if (view) view.postMessage("menu");
});

window.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const view = host();
  if (view) view.postMessage("close");
});

const slot = document.getElementById("actor-slot");
if (slot) {
  slot.addEventListener("animationend", (event) => {
    if (event.target !== slot || event.animationName !== "bot-hop") return;
    slot.classList.remove("hop");
  });
}

poll();
window.setInterval(poll, POLL_MS);
