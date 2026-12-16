#!/usr/bin/env python3
"""Unit harness for js/pitch.js, the tuner's math (runs in headless Chrome with no network or spend).

Synthetic guitar-like tones (a weak fundamental under louder overtones, plus noise) check the pitch
finder on every string of standard, half step down, and drop D, at 44.1 and 48 kHz. Then the
tracker: a low E tuned down past halfway becomes Eb and the strings switch to half step down, the
note doesn't flicker at the halfway point, locking a string, ticks for tuned strings, and silence.
"""

import html
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PITCH_JS = ROOT / "js" / "pitch.js"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def inline_module(path: Path) -> str:
    code = path.read_text(encoding="utf-8")
    code = re.sub(r"^\s*import\s+.*?;\s*$", "", code, flags=re.M)
    code = re.sub(r"\bexport\s+(async\s+function|const|let|var|function|class)\b", r"\1", code)
    return code


def main():
    js_code = inline_module(PITCH_JS)
    page_html = f"""<!doctype html><meta charset="utf-8"><pre id="out"></pre><script>
{js_code}

const results = [];
function assert(name, cond, detail = "") {{
  results.push({{ name, pass: !!cond, detail: String(detail) }});
}}

// Repeatable noise
let seed = 12345;
const rand = () => {{ seed = (seed * 1103515245 + 12345) & 0x7fffffff; return seed / 0x7fffffff; }};

// A plucked-string stand-in: overtones louder than the fundamental, a little noise.
function tone(freq, sr, {{ n = 4096, harm = [0.35, 1, 0.75, 0.45, 0.25, 0.12], noise = 0.03, amp = 0.3 }} = {{}}) {{
  const buf = new Float32Array(n);
  const phase = rand() * Math.PI * 2;
  for (let i = 0; i < n; i++) {{
    let v = 0;
    harm.forEach((a, k) => {{ v += a * Math.sin(2 * Math.PI * freq * (k + 1) * i / sr + phase * (k + 1)); }});
    buf[i] = amp * v / harm.length + noise * (rand() * 2 - 1);
  }}
  return buf;
}}
const centsOff = (got, want) => 1200 * Math.log2(got / want);

// 1. Every string of the three tunings, from 40 cents flat to 25 sharp, at both sample rates
const midis = [38, 39, 40, 44, 45, 49, 50, 54, 55, 58, 59, 63, 64];
for (const sr of [44100, 48000]) {{
  for (const midi of midis) {{
    let worst = 0, misses = [];
    for (const c of [-40, -15, -4, 0, 6, 25]) {{
      const want = midiToFreq(midi) * Math.pow(2, c / 1200);
      const r = detectPitch(tone(want, sr), sr);
      const err = r ? Math.abs(centsOff(r.freq, want)) : Infinity;
      worst = Math.max(worst, err);
      if (err > 1.5) misses.push(c + ":" + (r ? r.freq.toFixed(2) : "null"));
    }}
    assert(`${{noteName(midi)}}${{noteOctave(midi)}} at ${{sr}} Hz within 1.5 cents`, misses.length === 0, `worst ${{worst.toFixed(2)}} ${{misses.join(" ")}}`);
  }}
}}

// 2. Right octave when the fundamental is very weak (a low string through a phone mic)
for (const midi of [38, 40, 45]) {{
  const want = midiToFreq(midi);
  const r = detectPitch(tone(want, 48000, {{ harm: [0.1, 1, 0.8, 0.5, 0.3] }}), 48000);
  assert(`weak fundamental ${{noteName(midi)}}${{noteOctave(midi)}} reads the right octave`, r && Math.abs(centsOff(r.freq, want)) < 2, r && r.freq);
}}
{{
  const want = midiToFreq(40);
  const r = detectPitch(tone(want, 48000, {{ harm: [1], noise: 0 }}), 48000);
  assert("pure sine low E", r && Math.abs(centsOff(r.freq, want)) < 0.5, r && r.freq);
}}

// 3. Silence and plain noise give no pitch
assert("silence gives no pitch", detectPitch(new Float32Array(4096), 48000) === null);
{{
  const quiet = tone(110, 48000, {{ amp: 0.002, noise: 0 }});
  assert("a very quiet tone is ignored", detectPitch(quiet, 48000) === null);
  const hiss = new Float32Array(4096).map(() => 0.2 * (rand() * 2 - 1));
  assert("noise alone gives no pitch", detectPitch(hiss, 48000) === null);
}}

// 3b. Phone mic: a soft low string with its fundamental cut by the mic, in room noise
function phoneMic(freq, sr, {{ rms = 0.004, room = 0.0006, n = 4096 }} = {{}}) {{
  const hp = (f) => {{ const r = (f / 150) ** 2; return r / Math.sqrt(1 + r * r); }};
  const harm = [1, 0.8, 0.6, 0.45, 0.3, 0.2].map((a, k) => a * hp(freq * (k + 1)));
  const norm = Math.sqrt(harm.reduce((t, a) => t + a * a / 2, 0));
  const buf = new Float32Array(n);
  const phase = rand() * 6.28;
  for (let i = 0; i < n; i++) {{
    let v = 0;
    harm.forEach((a, k) => {{ v += a * Math.sin(2 * Math.PI * freq * (k + 1) * i / sr + phase * (k + 1)); }});
    buf[i] = rms * v / norm + room * 1.7 * (rand() * 2 - 1);
  }}
  return buf;
}}
{{
  const gate = createLevelGate();
  let g;
  for (let i = 0; i < 20; i++) g = gate.next(rmsOf(phoneMic(100, 48000, {{ rms: 0, room: 0.0006 }})));
  assert("level gate settles at twice the room noise", g > 0.001 && g < 0.0014, g);
  for (let i = 0; i < 20; i++) g = gate.next(0.02);
  assert("a ringing string barely raises it", g < 0.0015, g);
  for (const midi of [38, 40, 45]) {{
    const want = midiToFreq(midi) * Math.pow(2, -8 / 1200);
    const buf = phoneMic(want, 48000);
    const r = detectPitch(buf, 48000, {{ minRms: g }});
    assert(`soft ${{noteName(midi)}}${{noteOctave(midi)}} through a phone mic is heard, within 2 cents`, r && Math.abs(centsOff(r.freq, want)) < 2, r && r.freq);
    assert(`the old fixed level (0.006) missed it`, detectPitch(buf, 48000, {{ minRms: 0.006 }}) === null);
  }}
  // A loud room: the gate rises with it, and noise alone gives nothing
  const loud = createLevelGate();
  let hits = 0;
  for (let i = 0; i < 40; i++) {{
    const buf = phoneMic(100, 48000, {{ rms: 0, room: 0.002 }});
    if (detectPitch(buf, 48000, {{ minRms: loud.next(rmsOf(buf)) }})) hits++;
  }}
  assert("a noisy room alone gives no readings", hits === 0, hits);
}}

// 4. The tracker
const at = (midi, cents) => ({{ freq: midiToFreq(midi) * Math.pow(2, cents / 1200) }});
let now = 0;
const feed = (tuner, reading, times = 1) => {{ let v; for (let i = 0; i < times; i++) {{ now += 50; v = tuner.update(reading, now); }} return v; }};
{{
  const t = createTuner({{ tuningId: "standard" }});
  let v = t.view(now);
  assert("starts with Play a string", !v.heard && v.status === "Play a string" && v.note === null);
  v = feed(t, at(40, -5), 5);
  assert("low E 5 cents flat", v.note === "E" && v.octave === 2 && v.stringIndex === 0 && v.tuningId === "standard" && v.status === "5 cents flat · tune up", JSON.stringify([v.note, v.stringIndex, v.status]));

  // Tune the low E down a half step, 5 cents at a time
  let flippedAt = null, sawEbTooEarly = false;
  for (let c = -10; c >= -100; c -= 5) {{
    v = feed(t, at(40, c), 3);
    if (v.note === "Eb" && flippedAt === null) flippedAt = c;
    if (v.note === "Eb" && c > -65) sawEbTooEarly = true;
  }}
  assert("E stays E until well past halfway", !sawEbTooEarly && flippedAt !== null && flippedAt <= -65, flippedAt);
  assert("tuned down, the low string becomes Eb in half step down",
    v.note === "Eb" && v.octave === 2 && v.tuningId === "half" && v.tuningLabel === "Half step down" && v.stringIndex === 0 && v.inTune,
    JSON.stringify([v.note, v.tuningId, v.stringIndex, v.inTune]));
  assert("the string row is relabeled Eb Ab Db Gb Bb Eb", v.strings.map((s) => s.name).join(" ") === "Eb Ab Db Gb Bb Eb", v.strings.map((s) => s.name).join(" "));

  // Wobbling right at halfway never flips the note
  const t2 = createTuner();
  feed(t2, at(40, 0), 3);
  let flips = 0, last = "E";
  for (let i = 0; i < 20; i++) {{
    const w = feed(t2, at(40, i % 2 ? -48 : -56));
    if (w.note !== last) {{ flips++; last = w.note; }}
  }}
  assert("no flicker between E and Eb at halfway", flips === 0, flips);

  // Keep going down to D: drop D
  for (let c = -105; c >= -200; c -= 5) v = feed(t, at(40, c), 3);
  assert("tuned down a whole step, the low string becomes D in drop D", v.note === "D" && v.tuningId === "drop_d" && v.stringIndex === 0 && v.inTune, JSON.stringify([v.note, v.tuningId]));
  // And back up to E
  for (let c = -195; c <= 0; c += 5) v = feed(t, at(40, c), 3);
  assert("tuned back up, it's E in standard again", v.note === "E" && v.tuningId === "standard" && v.inTune, JSON.stringify([v.note, v.tuningId]));
}}
{{
  // A new string takes over within a few readings, with no drag from the old one
  const t = createTuner();
  feed(t, at(40, 0), 5);
  let v = feed(t, at(45, -8), 3);
  assert("moving to the A string shows A and its own cents", v.note === "A" && v.stringIndex === 1 && v.cents === -8, JSON.stringify([v.note, v.cents]));
  // Held in tune: a tick on that string
  v = feed(t, at(45, 1), 3);
  assert("not ticked straight away", !v.strings[1].tuned);
  v = feed(t, at(45, 1), 10);
  assert("held in tune, the A string gets a tick", v.strings[1].tuned && !v.strings[0].tuned);
  // Silence
  v = feed(t, null, 30);
  assert("after silence: Play a string, needle centred", !v.heard && v.status === "Play a string" && v.cents === 0 && v.strings[1].tuned);
}}
{{
  // Locking a string
  const t = createTuner();
  let v = t.toggleLock(1, now);
  assert("tap the A string: locked on A", v.locked && v.note === "A" && v.stringIndex === 1);
  v = feed(t, at(40, 0), 4);
  assert("locked on A while playing low E: too low, needle pinned", v.note === "A" && v.cents === -50 && v.status === "Too low · tune up", JSON.stringify([v.note, v.cents, v.status]));
  v = t.toggleLock(1, now);
  assert("tap it again: automatic", !v.locked);
  v = feed(t, at(40, 0), 4);
  assert("automatic again follows the low E", v.note === "E" && v.stringIndex === 0, v.note);
}}
{{
  // Starts in the song's tuning
  const t = createTuner({{ tuningId: "half" }});
  let v = feed(t, at(44, 2), 4);
  assert("half step down song: Ab string shows Ab", v.note === "Ab" && v.tuningId === "half" && v.stringIndex === 1 && v.inTune, JSON.stringify([v.note, v.tuningId]));
  // A note no tuning uses: named, no string lit, tuning unchanged
  v = feed(t, at(48, 0), 4);
  assert("a C (not an open string) is named C, no string lit", v.note === "C" && v.octave === 3 && v.stringIndex === -1 && v.tuningId === "half", JSON.stringify([v.note, v.stringIndex, v.tuningId]));
  assert("unknown tuning id falls back to standard", createTuner({{ tuningId: "other" }}).view(0).tuningId === "standard");
}}

document.getElementById("out").textContent = JSON.stringify(results);
</script>"""

    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / "test.html"
        p.write_text(page_html, encoding="utf-8")
        dom = subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=5000", "--dump-dom", p.as_uri()],
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout

    m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
    if not m or not m.group(1).strip():
        print("FAIL: Chrome did not produce output:\n", dom[-2000:], file=sys.stderr)
        sys.exit(2)

    results = json.loads(html.unescape(m.group(1)))
    failed = [r for r in results if not r["pass"]]
    for r in results:
        status = "PASS" if r["pass"] else "FAIL"
        print(f"[{status}] {r['name']}" + (f" — {r['detail']}" if not r["pass"] else ""))
    print(f"\ntuner_test: {len(results) - len(failed)}/{len(results)} passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
