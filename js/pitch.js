// Tuner math (js/pitch.js): finds the pitch in a slice of microphone audio and decides which note
// and string the player is tuning. No DOM and no audio APIs, so it's tested on its own
// (testing-skills/tuner_test.py). js/tuner.js does the microphone and the screen.

export const A4 = 440;
// Guitar spelling: Eb, Ab, and Bb rather than D#, G#, and A#; C# and F# rather than Db and Gb.
export const NOTE_NAMES = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];

// Tunings the tuner recognizes by ear, low string first, as MIDI notes (E2 = 40). The ids match
// TUNINGS in js/chords.js, so the tuner starts in the song's tuning.
export const TUNER_TUNINGS = [
  { id: "standard", label: "Standard tuning", strings: [40, 45, 50, 55, 59, 64], names: ["E", "A", "D", "G", "B", "E"] },
  { id: "half", label: "Half step down", strings: [39, 44, 49, 54, 58, 63], names: ["Eb", "Ab", "Db", "Gb", "Bb", "Eb"] },
  { id: "drop_d", label: "Drop D", strings: [38, 45, 50, 55, 59, 64], names: ["D", "A", "D", "G", "B", "E"] }
];
const STRING_WORDS = ["low", "5th", "4th", "3rd", "2nd", "high"];

export const IN_TUNE_CENTS = 3;      // within this many cents counts as in tune
const SWITCH_CENTS = 65;             // past halfway (50) plus a margin, so the note doesn't flicker
const SWITCH_READINGS = 3;           // a new note must be heard this many times in a row
const TUNED_HOLD_MS = 400;           // in tune this long marks the string done
const SILENCE_MS = 1200;             // nothing heard this long: back to "Play a string"
const HISTORY = 5;                   // readings in the running median

export function midiToFreq(midi, a4 = A4) {
  return a4 * Math.pow(2, (midi - 69) / 12);
}

export function freqToMidi(freq, a4 = A4) {
  return 69 + 12 * Math.log2(freq / a4);
}

export function noteName(midi) {
  return NOTE_NAMES[((Math.round(midi) % 12) + 12) % 12];
}

export function noteOctave(midi) {
  return Math.floor(Math.round(midi) / 12) - 1;
}

/**
 * Find the pitch of one slice of audio with the YIN method (de Cheveigné and Kawahara, 2002).
 * It looks for the delay at which the wave best matches itself, which finds a guitar string's
 * fundamental even when its overtones are louder. Returns null for silence or no clear pitch.
 *   buf: Float32Array of samples (4096 at 44.1 or 48 kHz covers a low D at 73 Hz many times over)
 */
export function detectPitch(input, sampleRate, { minFreq = 60, maxFreq = 1100, threshold = 0.15, minRms = 0.0005, lowpassHz = 1200, maxAperiodicity = 0.3 } = {}) {
  let sumSq = 0;
  for (let i = 0; i < input.length; i++) sumSq += input[i] * input[i];
  const rms = Math.sqrt(sumSq / input.length);
  if (rms < minRms) return null;
  // Hiss and room noise above a guitar's range blur the match, so filter it out first.
  const buf = lowpassHz ? lowpass(input, sampleRate, lowpassHz) : input;
  const n = buf.length;

  const tauMin = Math.max(2, Math.floor(sampleRate / maxFreq));
  const tauMax = Math.min(Math.floor(sampleRate / minFreq), Math.floor(n / 2));
  const width = n - tauMax;
  const diff = new Float32Array(tauMax + 1);
  for (let tau = 1; tau <= tauMax; tau++) {
    let sum = 0;
    for (let i = 0; i < width; i++) {
      const d = buf[i] - buf[i + tau];
      sum += d * d;
    }
    diff[tau] = sum;
  }
  // Cumulative mean normalized difference: 1 at no delay, near 0 at the period.
  const cmnd = new Float32Array(tauMax + 1);
  cmnd[0] = 1;
  let running = 0;
  for (let tau = 1; tau <= tauMax; tau++) {
    running += diff[tau];
    cmnd[tau] = running > 0 ? (diff[tau] * tau) / running : 1;
  }

  let tau = -1;
  for (let t = tauMin; t <= tauMax; t++) {
    if (cmnd[t] < threshold) {
      while (t + 1 <= tauMax && cmnd[t + 1] < cmnd[t]) t++;
      tau = t;
      break;
    }
  }
  if (tau === -1) {
    // No dip under the threshold: take the deepest one, if it's clear enough.
    let best = tauMin;
    for (let t = tauMin + 1; t <= tauMax; t++) if (cmnd[t] < cmnd[best]) best = t;
    if (cmnd[best] > maxAperiodicity) return null;
    tau = best;
  }

  // Parabolic interpolation between neighbouring delays for sub-sample accuracy.
  let betterTau = tau;
  if (tau > 1 && tau < tauMax) {
    const a = cmnd[tau - 1], b = cmnd[tau], c = cmnd[tau + 1];
    const denom = a + c - 2 * b;
    if (denom !== 0) betterTau = tau + (a - c) / (2 * denom);
  }
  const freq = sampleRate / betterTau;
  if (!(freq >= minFreq && freq <= maxFreq)) return null;
  return { freq, clarity: 1 - cmnd[tau], rms };
}

// Two passes of a Butterworth low-pass biquad (4th order overall). Drops the first few
// milliseconds, where the filter is still settling.
function lowpass(input, sampleRate, cutoff) {
  const w = (2 * Math.PI * cutoff) / sampleRate;
  const alpha = Math.sin(w) / (2 * Math.SQRT1_2);
  const cos = Math.cos(w);
  const a0 = 1 + alpha;
  const b0 = (1 - cos) / 2 / a0, b1 = (1 - cos) / a0, b2 = b0;
  const a1 = (-2 * cos) / a0, a2 = (1 - alpha) / a0;
  let data = input;
  for (let pass = 0; pass < 2; pass++) {
    const out = new Float32Array(data.length);
    let x1 = 0, x2 = 0, y1 = 0, y2 = 0;
    for (let i = 0; i < data.length; i++) {
      const x = data[i];
      const y = b0 * x + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2;
      x2 = x1; x1 = x; y2 = y1; y1 = y;
      out[i] = y;
    }
    data = out;
  }
  const settle = Math.min(Math.floor(sampleRate / 200), data.length >> 3);
  return data.subarray(settle);
}

/** Loudness of a slice (root mean square). */
export function rmsOf(buf) {
  let sumSq = 0;
  for (let i = 0; i < buf.length; i++) sumSq += buf[i] * buf[i];
  return Math.sqrt(sumSq / buf.length);
}

/**
 * How loud a slice must be to count, set from the room. It follows the quietest recent sound
 * (the room's background noise) and asks for twice that, so a soft low string through a phone
 * mic is heard in a quiet room without noise moving the needle in a loud one. Measured on
 * simulated phone-mic plucks: twice the room never showed a wrong reading at three noise levels,
 * where the old fixed level (0.006) missed soft plucks entirely.
 */
export function createLevelGate({ min = 0.0005, factor = 2, risePerReading = 1.005 } = {}) {
  let floor = null;
  return {
    next(level) {
      // Drops at once to a quieter sound; creeps up slowly (doubles in about 7 s of readings).
      floor = floor === null || level < floor ? level : floor * risePerReading;
      return Math.max(min, factor * floor);
    }
  };
}

function median(values) {
  const s = [...values].sort((a, b) => a - b);
  const mid = s.length >> 1;
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

/**
 * The tuner's memory between readings. Automatic by default: it follows the note being played,
 * so a low E tuned down past halfway becomes Eb, and the strings shown switch to the tuning that
 * note belongs to (standard, half step down, drop D). Tap a string to lock onto it instead.
 */
export function createTuner({ tuningId = "standard", a4 = A4 } = {}) {
  const state = {
    tuningId: TUNER_TUNINGS.some((t) => t.id === tuningId) ? tuningId : "standard",
    locked: null,          // string index, or null for automatic
    note: null,            // MIDI note being tuned to
    pending: null,         // a different note heard, not yet trusted
    pendingCount: 0,
    history: [],           // recent frequencies
    lastHeard: -Infinity,
    inTuneSince: null,
    tuned: new Set(),      // MIDI notes held in tune this session
    freq: null
  };

  const tuning = () => TUNER_TUNINGS.find((t) => t.id === state.tuningId);

  function chooseTuningFor(midi) {
    if (tuning().strings.includes(midi)) return;
    const other = TUNER_TUNINGS.find((t) => t.strings.includes(midi));
    if (other) state.tuningId = other.id;
  }

  function view(now) {
    const t = tuning();
    const heard = state.freq !== null && now - state.lastHeard < SILENCE_MS;
    const stringIndex = state.locked !== null ? state.locked : state.note !== null ? t.strings.indexOf(state.note) : -1;
    let cents = null;
    if (state.note !== null && state.freq !== null) cents = 1200 * Math.log2(state.freq / midiToFreq(state.note, a4));
    const shownCents = cents === null ? 0 : Math.max(-50, Math.min(50, Math.round(cents)));
    const inTune = heard && cents !== null && Math.abs(cents) <= IN_TUNE_CENTS;
    let status = "Play a string";
    if (heard && cents !== null) {
      if (inTune) status = "In tune";
      else if (cents < -50) status = "Too low · tune up";
      else if (cents > 50) status = "Too high · tune down";
      else if (cents < 0) status = `${-Math.round(cents)} cents flat · tune up`;
      else status = `${Math.round(cents)} cents sharp · tune down`;
    }
    return {
      heard,
      locked: state.locked !== null,
      tuningId: t.id,
      tuningLabel: t.label,
      note: state.note === null ? null : (stringIndex >= 0 ? t.names[stringIndex] : noteName(state.note)),
      octave: state.note === null ? null : noteOctave(state.note),
      freq: heard ? state.freq : null,
      targetFreq: state.note === null ? null : midiToFreq(state.note, a4),
      cents: heard ? shownCents : 0,
      exactCents: heard ? cents : null,
      inTune,
      stringIndex,
      status,
      strings: t.strings.map((midi, i) => ({
        name: t.names[i],
        octave: noteOctave(midi),
        label: `${STRING_WORDS[i]} ${t.names[i]} string`,
        active: i === stringIndex,
        tuned: state.tuned.has(midi)
      }))
    };
  }

  return {
    /** Feed one reading from detectPitch (or null for silence); returns what to show. */
    update(reading, now) {
      if (!reading) {
        state.inTuneSince = null;
        if (now - state.lastHeard > SILENCE_MS) state.history = [];
        return view(now);
      }
      if (now - state.lastHeard > SILENCE_MS) state.history = [];
      state.lastHeard = now;
      state.history.push(reading.freq);
      if (state.history.length > HISTORY) state.history.shift();
      // A big jump (a new string) restarts the median so the old string doesn't drag it.
      const latest = reading.freq;
      if (state.history.length > 1 && Math.abs(1200 * Math.log2(latest / median(state.history.slice(0, -1)))) > 150) {
        state.history = [latest];
      }
      const freq = median(state.history);
      state.freq = freq;
      const m = freqToMidi(freq, a4);

      if (state.locked !== null) {
        state.note = tuning().strings[state.locked];
      } else {
        const nearest = Math.round(m);
        if (state.note === null) {
          state.note = nearest;
          chooseTuningFor(nearest);
        } else if (Math.abs(m - state.note) * 100 >= SWITCH_CENTS) {
          if (state.pending === nearest) state.pendingCount++;
          else { state.pending = nearest; state.pendingCount = 1; }
          if (state.pendingCount >= SWITCH_READINGS) {
            state.note = nearest;
            state.pending = null;
            state.pendingCount = 0;
            state.inTuneSince = null;
            chooseTuningFor(nearest);
          }
        } else {
          state.pending = null;
          state.pendingCount = 0;
        }
      }

      const cents = 1200 * Math.log2(freq / midiToFreq(state.note, a4));
      if (Math.abs(cents) <= IN_TUNE_CENTS && tuning().strings.includes(state.note)) {
        if (state.inTuneSince === null) state.inTuneSince = now;
        if (now - state.inTuneSince >= TUNED_HOLD_MS) state.tuned.add(state.note);
      } else {
        state.inTuneSince = null;
      }
      return view(now);
    },
    /** Tap a string: lock onto it. Tap the same one again to go back to automatic. */
    toggleLock(index, now = 0) {
      state.locked = state.locked === index ? null : index;
      state.pending = null;
      state.pendingCount = 0;
      state.inTuneSince = null;
      if (state.locked !== null) state.note = tuning().strings[state.locked];
      return view(now);
    },
    view
  };
}
