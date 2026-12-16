// Tuner screen (js/tuner.js): the Tuner button in the top bar. Listens to the phone's microphone and shows how far
// the string being played is from its note. It only listens: it never plays a sound. The
// microphone goes into a measuring node that is never connected to the speaker.
// The math (pitch, notes, automatic E → Eb switching) is in js/pitch.js.

import { openSheet, setSheetCloseGuard } from "./core.js";
import { detectPitch, createTuner, createLevelGate, rmsOf } from "./pitch.js";

const DETECT_EVERY_MS = 50;
let audio = null;          // { ctx, stream, analyser, buf } while listening
let tuner = null;
let levelGate = null;    // how loud a sound must be, set from the room's background noise
let view = null;
let raf = 0;
let lastDetect = 0;
let shownCents = 0;        // the needle eases toward the reading so it doesn't jump
let wakeLock = null;
let lastSpoken = "";

const $ = (id) => document.getElementById(id);

export function initTuner() {
  // Closing the tuner, however it's closed, turns the microphone off.
  setSheetCloseGuard("tuner-modal", () => { stopListening(); return true; });
  $("tuner-strings")?.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-string]");
    if (!btn || !tuner) return;
    view = tuner.toggleLock(Number(btn.dataset.string), performance.now());
    render(view);
  });
  $("tuner-retry")?.addEventListener("click", () => startListening());
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && audio) {
      stopListening();
      showProblem("Paused while the app was in the background.", "Listen again");
    }
  });
}

/** Open the tuner. Call it straight from a tap: iPhone only starts audio inside one. */
export function openTuner(tuningId = "standard", trigger = null) {
  tuner = createTuner({ tuningId });
  shownCents = 0;
  lastSpoken = "";
  view = tuner.view(performance.now());
  render(view);
  setNeedle(0, false);
  openSheet("tuner-modal", trigger);
  startListening();
}

function startListening() {
  stopListening();
  hideProblem();
  const Ctx = window.AudioContext || window.webkitAudioContext;
  if (!navigator.mediaDevices?.getUserMedia || !Ctx) {
    showProblem("This browser can’t use the microphone, so the tuner can’t hear your guitar.", null);
    return;
  }
  // Made inside the tap, before any waiting, so iPhone lets it run.
  const session = { ctx: new Ctx(), stream: null, analyser: null, buf: null };
  audio = session;
  session.ctx.resume?.().catch(() => {});
  setMode("Starting…");
  navigator.mediaDevices.getUserMedia({
    // Voice processing (echo and noise cancelling, auto volume) bends a string's pitch: off.
    audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
    video: false
  }).then((stream) => {
    if (audio !== session) {           // closed while the permission question was up
      stream.getTracks().forEach((t) => t.stop());
      return;
    }
    session.stream = stream;
    const source = session.ctx.createMediaStreamSource(stream);
    const analyser = session.ctx.createAnalyser();
    analyser.fftSize = 4096;
    source.connect(analyser);           // listen only: nothing goes to the speaker
    session.analyser = analyser;
    session.buf = new Float32Array(analyser.fftSize);
    levelGate = createLevelGate();
    session.ctx.resume?.().catch(() => {});
    keepScreenOn();
    lastDetect = 0;
    raf = requestAnimationFrame(loop);
    render(view);
  }).catch((err) => {
    if (audio !== session) return;
    stopListening();
    const denied = err?.name === "NotAllowedError" || err?.name === "SecurityError";
    showProblem(denied
      ? "The tuner needs the microphone to hear your guitar. Allow it for this site in your browser’s settings, then tap Try again."
      : "Couldn’t start the microphone. Close other apps that are using it, then tap Try again.", "Try again");
  });
}

function stopListening() {
  if (raf) cancelAnimationFrame(raf);
  raf = 0;
  if (audio) {
    audio.stream?.getTracks().forEach((t) => t.stop());
    audio.ctx.close?.().catch(() => {});
    audio = null;
  }
  if (wakeLock) {
    wakeLock.release?.().catch(() => {});
    wakeLock = null;
  }
}

function loop(ts) {
  raf = requestAnimationFrame(loop);
  if (!audio?.analyser) return;
  if (ts - lastDetect >= DETECT_EVERY_MS) {
    lastDetect = ts;
    audio.analyser.getFloatTimeDomainData(audio.buf);
    const minRms = levelGate.next(rmsOf(audio.buf));
    view = tuner.update(detectPitch(audio.buf, audio.ctx.sampleRate, { minRms }), ts);
    render(view);
  }
  const target = view?.heard ? view.cents : 0;
  shownCents += (target - shownCents) * 0.3;
  setNeedle(shownCents, !!view?.inTune);
}

async function keepScreenOn() {
  try {
    wakeLock = await navigator.wakeLock?.request("screen");
  } catch { /* not offered, or the battery saver said no */ }
}

function setNeedle(cents, inTune) {
  const needle = $("tuner-needle");
  if (!needle) return;
  needle.setAttribute("transform", `rotate(${(cents * 0.9).toFixed(2)} 160 172)`);
  needle.classList.toggle("is-in-tune", inTune);
}

function setMode(text) {
  const el = $("tuner-mode");
  if (el) el.textContent = text;
}

function render(v) {
  if (!v) return;
  const panel = $("tuner-panel");
  panel?.classList.toggle("is-quiet", !v.heard);
  panel?.classList.toggle("is-in-tune", v.inTune);
  $("tuner-note").textContent = v.note ?? "–";
  $("tuner-octave").textContent = v.note ? String(v.octave) : "";
  $("tuner-freq").textContent = v.freq && v.targetFreq
    ? `${v.freq.toFixed(1)} Hz · target ${v.targetFreq.toFixed(1)} Hz`
    : v.note ? `Target ${v.targetFreq.toFixed(1)} Hz` : " ";
  $("tuner-status").textContent = v.status;
  $("tuner-tuning").textContent = v.tuningLabel;
  if (audio?.analyser) {
    setMode(v.locked ? `Locked on ${v.strings[v.stringIndex].name}` : "Listening");
  }
  $("tuner-hint").textContent = v.locked
    ? `Tuning the ${v.strings[v.stringIndex].label} only. Tap it again to go back to automatic.`
    : "Play one string at a time. Tap a string to lock onto it.";
  document.querySelectorAll("#tuner-strings button[data-string]").forEach((btn, i) => {
    const s = v.strings[i];
    btn.querySelector(".tuner-string-name").textContent = s.name;
    btn.querySelector(".tuner-string-sub").textContent = s.tuned && !s.active ? `${s.octave} ✓` : String(s.octave);
    btn.classList.toggle("is-active", s.active);
    btn.classList.toggle("is-tuned", s.tuned && !s.active);
    btn.setAttribute("aria-pressed", v.locked && s.active ? "true" : "false");
    btn.setAttribute("aria-label", `${s.label}${s.tuned ? ", in tune" : ""}`);
  });
  // Screen readers hear the note and when it's in tune, not every cent.
  const spoken = v.heard && v.note ? `${v.note}${v.inTune ? ", in tune" : ""}` : "";
  if (spoken !== lastSpoken) {
    lastSpoken = spoken;
    $("tuner-live").textContent = spoken;
  }
}

function showProblem(text, buttonLabel) {
  $("tuner-problem-text").textContent = text;
  const retry = $("tuner-retry");
  retry.hidden = !buttonLabel;
  if (buttonLabel) retry.textContent = buttonLabel;
  $("tuner-problem").hidden = false;
  setMode("Not listening");
}

function hideProblem() {
  $("tuner-problem").hidden = true;
}
