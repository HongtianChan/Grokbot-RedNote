// Qvantor, CC0. Bubble Pop opens the thought. Wooden Click puts it away.
// https://freesound.org/people/Qvantor/sounds/878245/
// https://freesound.org/people/Qvantor/sounds/878238/

const FILES = {
  open: new URL("./sounds/bubble-pop.mp3", import.meta.url),
  close: new URL("./sounds/wooden-click.mp3", import.meta.url),
};

let ctx = null;
const bytes = new Map();
const decoded = new Map();

function context() {
  const Ctor = window.AudioContext || window.webkitAudioContext;
  if (!Ctor) return null;
  if (!ctx) {
    try {
      ctx = new Ctor();
    } catch (_err) {
      return null;
    }
  }
  return ctx;
}

function fileBytes(name) {
  let pending = bytes.get(name);
  if (pending) return pending;
  pending = fetch(FILES[name])
    .then((response) => {
      if (!response.ok) throw new Error("sound " + response.status);
      return response.arrayBuffer();
    })
    .catch((err) => {
      bytes.delete(name);
      throw err;
    });
  bytes.set(name, pending);
  return pending;
}

function clip(audio, name) {
  let pending = decoded.get(name);
  if (pending) return pending;
  pending = fileBytes(name)
    .then((raw) => audio.decodeAudioData(raw.slice(0)))
    .catch((err) => {
      decoded.delete(name);
      throw err;
    });
  decoded.set(name, pending);
  return pending;
}

function play(name) {
  const audio = context();
  if (!audio) return;
  if (audio.state === "suspended") audio.resume().catch(() => {});
  clip(audio, name)
    .then((buffer) => {
      const source = audio.createBufferSource();
      const gain = audio.createGain();
      gain.gain.value = 0.6;
      source.buffer = buffer;
      source.connect(gain);
      gain.connect(audio.destination);
      source.start();
    })
    .catch(() => {});
}

fileBytes("open").catch(() => {});
fileBytes("close").catch(() => {});

export function playOpen() {
  play("open");
}

export function playClose() {
  play("close");
}
