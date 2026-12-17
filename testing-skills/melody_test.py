#!/usr/bin/env python3
"""Melody range checks for js/melody.js and the range-aware key advice in js/analytics.js.

Serves the repo on a local port and loads the real modules in headless Chrome (no network, no spend).
"""

import html
import json
import re
import socket
import subprocess
import sys
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

TEST_JS = r"""
import * as m from "./js/melody.js";
import * as a from "./js/analytics.js";
import { APP_VERSION } from "./js/core.js";
import { REVISIONS } from "./js/revisions.js";
const results = [];
const ok = (name, cond, detail = "") => results.push({ name, pass: !!cond, detail: String(detail) });
try { localStorage.clear(); } catch {}
const sheet = (key) => `{title: T}\n{key: ${key}}\n\n{start_of_verse}\n[${key}]la la [D]la\n{end_of_verse}`;

// The recording is in A; the sheet is G shapes with capo 2, so you sing the recording's notes.
const s1 = { id: "1", title: "One", key: "G", capo: 2, chordpro: sheet("G"), layout_prefs: {} };
s1.layout_prefs.melody = m.melodyFromRecording(s1, { recording_key: "A", low: 45, high: 64 });
const sung1 = m.sungRange(s1);
ok("Capo song sings the recording's notes", sung1.low === 45 && sung1.high === 64, JSON.stringify(sung1));
ok("The original recording's key is saved with the notes",
   s1.layout_prefs.melody.recording_key === "A" && s1.layout_prefs.melody.key === "G" && m.storedMelody(s1).recordingKey === "A");
ok("Correcting the notes by hand keeps the recording's key",
   m.melodyFromSung(s1, 44, 63).recording_key === "A" && m.melodyFromSung(s1, 44, 63).source === "you");
ok("Transposing up 2 raises the sung notes 2", m.sungRange({ ...s1, preferred_transpose: 2 }).high === 66);
ok("Half step down tuning lowers the sung notes", m.sungRange({ ...s1, tuning: "Eb Ab Db Gb Bb Eb" }).high === 63);
ok("A sheet rewritten in a new key keeps the melody with it",
   m.storedMelody({ ...s1, key: "A" }).low === s1.layout_prefs.melody.low + 2);
const s2 = { id: "2", title: "Two", key: "Em", capo: 0, chordpro: sheet("Em"), layout_prefs: {} };
s2.layout_prefs.melody = m.melodyFromRecording(s2, { recording_key: "G", low: 52, high: 67 });
ok("A relative major recording maps onto a minor sheet with no shift", m.sungRange(s2).low === 52);
ok("Note names", m.midiToNote(60) === "C4" && m.midiToNote(54) === "F#3" && m.noteToMidi("Bb3") === 58);
ok("Sung notes set by hand are saved against the written key",
   m.melodyFromSung({ ...s1, preferred_transpose: 1 }, 46, 65).low === 45 - 2);

const voice = { low: 45, high: 64 };
ok("A melody inside your range fits", m.rangeFit({ low: 47, high: 62 }, voice).miss === 0);
const her = m.rangeFit({ low: 57, high: 76 }, voice);
ok("A woman's melody fits an octave down", her.miss === 0 && her.octave === -12, JSON.stringify(her));
const noOctaveUp = m.rangeFit({ low: 49, high: 66 }, { low: 60, high: 77 });
ok("Never shifts a melody an octave up even if the voice range sits higher",
   noOctaveUp.octave === 0, JSON.stringify(noOctaveUp));
const best = m.bestRangeShift({ low: 48, high: 67 }, voice, "C");
ok("Three half steps too high moves down three", best.shift === -3 && best.fit.miss === 0, JSON.stringify(best));
const roomy = m.bestRangeShift({ low: 48, high: 60 }, { low: 45, high: 64 }, "C");
ok("A melody that already fits with room to spare stays where it is", roomy.shift === 0 && roomy.room === 2, JSON.stringify(roomy));
const tight = m.bestRangeShift({ low: 46, high: 65 }, { low: 45, high: 64 }, "C");
ok("A melody one step too high moves for room, not just to squeak inside",
   tight.fit.miss === 0 && tight.fit.high <= 64 && tight.fit.low >= 45 && tight.shift === -1, JSON.stringify(tight));
ok("A melody wider than your range can't fit", m.bestRangeShift({ low: 40, high: 70 }, voice, "C").fit.miss > 0);

// Ranges you set count; the same songs with AI estimates (estLib, below) must not.
const asYours = (s) => ({ ...s, layout_prefs: { ...s.layout_prefs, melody: { ...s.layout_prefs.melody, source: "you" } } });
const lib = [
  asYours({ ...s1, vocal_comfort: "sweet_spot" }),
  asYours({ ...s2, vocal_rating: 5 }),
  { id: "3", title: "High", key: "C", chordpro: sheet("C"), vocal_comfort: "high_stretch",
    layout_prefs: { melody: { low: 50, high: 70, key: "C", source: "you" } } },
  { id: "4", title: "Unknown", key: "D", chordpro: sheet("D"), layout_prefs: {} }
];
const r = m.deriveVocalRange(lib);
ok("Your range comes from the songs you sing well", r && r.low === 45 && r.high === 67 && r.stretchHigh === 70, JSON.stringify(r));
ok("Fewer than two rated songs with a melody gives no range", m.deriveVocalRange([lib[0]]) === null);
ok("Only songs with no range at all are offered an AI guess",
   m.songsMissingMelody(lib).map((x) => x.id).join() === "4", m.songsMissingMelody(lib).map((x) => x.id).join());

const rec = a.getIdealVocalRangeRecommendations(lib[2], lib);
ok("A too-high song moves to the key that leaves room at both ends of your range",
   rec.range && !rec.range.fits && rec.pureTranspose?.targetShapesKey === "Ab" && rec.range.after?.miss === 0
   && rec.range.after.low > r.low && rec.range.after.high < r.high,
   JSON.stringify({ range: rec.range, pt: rec.pureTranspose }));
ok("A song whose notes fit counts as a good fit in any key", a.getIdealVocalRangeRecommendations(lib[0], lib).isAlreadyIdeal === true);

// How it feels beats the numbers: a song marked too high moves down even when its notes "fit".
const feltHigh = { ...lib[0], id: "5", vocal_comfort: "high_stretch" };
const recHigh = a.getIdealVocalRangeRecommendations(feltHigh, [...lib, feltHigh]);
ok("A song you marked too high always gets a lower key", !recHigh.isAlreadyIdeal && recHigh.felt
   && recHigh.pureTranspose?.semitoneShiftFromCurrent < 0, JSON.stringify({ felt: recHigh.felt, pt: recHigh.pureTranspose }));
const feltLow = { id: "6", title: "Low", key: "E", chordpro: sheet("E"), vocal_comfort: "too_low", layout_prefs: {} };
const recLow = a.getIdealVocalRangeRecommendations(feltLow, [...lib, feltLow]);
ok("A song you marked too low always gets a higher key", recLow.felt && recLow.pureTranspose?.semitoneShiftFromCurrent > 0,
   JSON.stringify(recLow.pureTranspose));
const feltOne = { id: "7", title: "One star", key: "A", chordpro: sheet("A"), vocal_rating: 1, layout_prefs: {} };
ok("A 1★ song gets a key to try", !!a.getIdealVocalRangeRecommendations(feltOne, [...lib, feltOne]).pureTranspose);

m.setManualVocalRange({ low: 43, high: 72 });
ok("A range you set wins over the songs", m.getVocalRange(lib).from === "you" && m.getVocalRange(lib).high === 72);
ok("With your wider range the high song fits", a.getIdealVocalRangeRecommendations(lib[2], lib).range.fits === true);
m.setManualVocalRange(m.JOHN_MAYER_RANGE);
const jm = m.getVocalRange(lib);
ok("John Mayer range preset saves standard and falsetto top notes",
   jm.low === 43 && jm.high === 67 && jm.falsettoHigh === 74, JSON.stringify(jm));
const falHit = m.rangeFit({ low: 48, high: 71 }, jm);
const falMiss = m.rangeFit({ low: 48, high: 76 }, jm);
ok("Falsetto flag notes B4 inside D5 falsetto while still treating it as above standard range",
   falHit.miss > 0 && falHit.inFalsetto === true && falMiss.miss > 0 && falMiss.inFalsetto === false,
   JSON.stringify({ falHit, falMiss }));
const falShift = m.bestRangeShift({ low: 48, high: 71 }, jm, "C");
ok("Best range shift keeps songs inside standard voice rather than leaving them in falsetto",
   falShift.shift < 0 && falShift.fit.miss === 0 && falShift.fit.high <= jm.high, JSON.stringify(falShift));
m.setManualVocalRange(null);

const page = a.renderAnalyticsDashboardHTML(lib);
ok("My Keys shows your range", page.includes("Your vocal range") && page.includes("A2–G4"));
ok("Bad fit lists the too-high song with the notes it would sing",
   /Bad fit \(1\)/.test(page) && /Sings D3–A#4 • Rewrite in Ab to sing A#2–F#4/.test(page), page.match(/fit-song-sub">[^<]*/g));
ok("My Keys offers rough AI guesses only for songs with no range", page.includes("Get rough AI guesses for 1 song<"));
ok("My Keys says how many ranges count", page.includes("Your songs: 3 set by you, 1 with no range."), page.match(/Your songs:[^<]*/)?.[0]);

// AI estimates are shown but never used for your range, Bad fit, or key suggestions.
const asAi = (s) => (s.layout_prefs.melody ? { ...s, layout_prefs: { melody: { ...s.layout_prefs.melody, source: "ai", confidence: "high" } } } : s);
const estLib = lib.map(asAi);
ok("AI estimates are labeled, even high-confidence ones, and still show their notes",
   m.rangeStatus(estLib[0]) === "estimate" && m.trustedRange(estLib[0]) === null && m.sungRange(estLib[0]).low === 45);
ok("Your vocal range ignores AI estimates", m.deriveVocalRange(estLib) === null);
m.setManualVocalRange({ low: 45, high: 64 });
const estHigh = { ...estLib[2], vocal_comfort: null };
ok("An AI estimate past your range suggests nothing and isn't a Bad fit",
   a.getIdealVocalRangeRecommendations(estHigh, [estHigh]).range === null && !/Bad fit \(/.test(a.renderAnalyticsDashboardHTML([estHigh])));
const yourHigh = asYours(estHigh);
ok("The same notes set by you do count",
   a.getIdealVocalRangeRecommendations(yourHigh, [yourHigh]).range?.fits === false && /Bad fit \(1\)/.test(a.renderAnalyticsDashboardHTML([yourHigh])));
const estFelt = a.getIdealVocalRangeRecommendations(estLib[2], estLib);
ok("Your own rating still gets a key to try when the range is only an estimate",
   estFelt.range === null && estFelt.felt && estFelt.pureTranspose.semitoneShiftFromCurrent < 0, JSON.stringify(estFelt.felt));
m.setManualVocalRange(null);

// Verified ranges (as saved from sheet music), and what each change does to the label.
const checkedSong = { id: "v1", title: "Checked", key: "G", capo: 0, chordpro: sheet("G"), layout_prefs: {} };
checkedSong.layout_prefs.melody = m.melodyFromRecording(checkedSong, { recording_key: "G", low: 50, high: 66 }, "you");
checkedSong.layout_prefs.melody.original.verified = "Musicnotes";
ok("A range from a verified original is Verified and counts",
   m.rangeStatus(checkedSong) === "verified" && m.trustedRange(checkedSong).high === 66 && m.originalMelody(checkedSong).verified === "Musicnotes");
const checkedMoved = { ...checkedSong, key: "A", layout_prefs: { melody: m.melodyAfterKeyFix(checkedSong, "A") } };
ok("It stays Verified after a key fix and a transpose", m.rangeStatus(checkedMoved) === "verified" && m.rangeStatus({ ...checkedSong, preferred_transpose: 2 }) === "verified");
const handOver = { ...checkedSong, layout_prefs: { melody: m.melodyFromSung(checkedSong, 48, 60) } };
ok("Changing a verified song's notes by hand makes it Set by you, and keeps the verified original",
   m.rangeStatus(handOver) === "yours" && m.originalMelody(handOver).verified === "Musicnotes");
ok("No range has no label", m.rangeStatus({ id: "n", key: "G", chordpro: sheet("G"), layout_prefs: {} }) === null);
const guess = m.melodyFromRecording(checkedSong, { recording_key: "G", low: 57, high: 71 });
const ask = (s) => m.replaceRangeQuestion(s, guess) || "";
ok("Look up asks before replacing a range, showing both",
   ask(checkedSong).startsWith("Replace the verified range (D3–F#4) with the AI’s guess (A3–B4)?")
   && ask(handOver).startsWith("Replace the verified range (C3–C4)") && ask(estLib[0]).startsWith("Replace the current estimate")
   && ask(yourHigh).startsWith("Replace the range you set"), ask(checkedSong));
ok("Look up doesn't ask when there's nothing to replace", m.replaceRangeQuestion(lib[3], guess) === null);
ok("What's new lists this release first", REVISIONS[0]?.version === APP_VERSION && REVISIONS[0].notes.length > 0,
   `${REVISIONS[0]?.version} vs ${APP_VERSION}`);
// Original recording and this sheet, side by side. Made-up songs; the numbers are what matter.
const progression = (chords) => `{title: T}\n\n{start_of_verse}\n` +
  Array.from({ length: 3 }, () => chords.map((c) => `[${c}]la`).join(" ")).join("\n") + "\n{end_of_verse}";
// A band tuned down a half step plays C#m shapes, so the recording sounds in Cm (D#3–G#4).
// This sheet is in Am, standard tuning: 3 half steps lower (C3–F4).
// The same Am sheet tuned down a half step sounds in G#m: 4 half steps lower (B2–E4).
const ain = { id: "a1", title: "Half Step Song", key: "Am", capo: 0, chordpro: progression(["Am", "E", "F", "C"]), layout_prefs: {} };
ain.layout_prefs.melody = m.melodyFromRecording(ain, { recording_key: "Cm", low: 51, high: 68, confidence: "high" });
const ainSung = m.sungRange(ain);
ok("The original recording is saved exactly as the AI gave it",
   JSON.stringify(m.originalMelody(ain)) === JSON.stringify({ key: "Cm", low: 51, high: 68, source: "ai", confidence: "high" }), JSON.stringify(ain.layout_prefs.melody));
ok("A sheet 3 half steps below the original sings 3 half steps lower",
   ainSung.low === 48 && ainSung.high === 65 && m.shiftFromOriginal(ain) === -3, JSON.stringify({ ainSung, d: m.shiftFromOriginal(ain) }));
const ainHalf = { ...ain, tuning: "Eb Ab Db Gb Bb Eb" };
const ainHalfSung = m.sungRange(ainHalf);
ok("Am sheet tuned down a half step sings 4 half steps below Cm (B2-E4)",
   ainHalfSung.low === 47 && ainHalfSung.high === 64 && m.shiftFromOriginal(ainHalf) === -4, JSON.stringify({ ainHalfSung, d: m.shiftFromOriginal(ainHalf) }));
const same = { id: "a2", title: "Same", key: "F", capo: 2, chordpro: progression(["F", "C", "Dm", "Bb"]), layout_prefs: {} };
same.layout_prefs.melody = m.melodyFromRecording(same, { recording_key: "G", low: 50, high: 64 });
ok("A sheet that sounds in the original key (F shapes, capo 2 = G) sings the original notes",
   m.sungRange(same).low === 50 && m.sungRange(same).high === 64 && m.shiftFromOriginal(same) === 0);
const half = { id: "a3", title: "Tuned Down", key: "C#m", capo: 0, tuning: "Eb Ab Db Gb Bb Eb", chordpro: progression(["C#m", "B", "A", "E"]), layout_prefs: {} };
half.layout_prefs.melody = m.melodyFromRecording(half, { recording_key: "Cm", low: 51, high: 68 });
ok("C#m shapes tuned down a half step sound in Cm: the original notes, no shift",
   m.sungRange(half).low === 51 && m.shiftFromOriginal(half) === 0, JSON.stringify(m.sungRange(half)));
const moved = { ...ain, capo: 2, preferred_transpose: -1 };
ok("Capo and transpose move this sheet's notes but never the original",
   m.originalMelody(moved).low === 51 && m.sungRange(moved).low === 49 && m.shiftFromOriginal(moved) === -2);
const handSet = m.melodyFromSung(ain, 50, 62);
ok("Setting this sheet's notes by hand keeps the original recording", handSet.source === "you" && handSet.original?.key === "Cm" && handSet.original.low === 51);

// Old AI ranges (saved before originals were kept) are left as they are.
const oldAi = { id: "o1", title: "Old", key: "G", chordpro: progression(["G", "C", "D", "Em"]), layout_prefs: { melody: { low: 45, high: 62, key: "G", source: "ai", recording_key: "G" } } };
const oldYou = { ...oldAi, id: "o2", layout_prefs: { melody: { low: 45, high: 62, key: "G", source: "you" } } };
const oldUnknown = { ...oldAi, id: "o3", layout_prefs: { melody: { ...oldAi.layout_prefs.melody, original_unknown: true } } };
const refresh = m.songsMissingMelody([oldAi, oldYou, oldUnknown, ain]).map((x) => x.id).join();
ok("A song that already has any range, even an old AI one, is never offered for a bulk guess", refresh === "", refresh);
ok("An old AI range still shows, as an estimate", m.sungRange(oldAi).low === 45 && m.rangeStatus(oldAi) === "estimate");

// The sheet's key label against its chords.
const wrongLabel = { id: "k1", title: "Wrong", key: "E", chordpro: progression(["Am", "G", "F", "C"]), layout_prefs: {} };
const mm = m.sheetKeyMismatch(wrongLabel);
ok("Chords in Am under a key of E are flagged, with a key that fits the chords",
   mm && mm.written === "E" && mm.chords === "Am", JSON.stringify(mm));
ok("Am and C count as the same key (same chords): no flag",
   m.sheetKeyMismatch({ ...wrongLabel, key: "C" }) === null && m.sheetKeyMismatch({ ...wrongLabel, key: "Am" }) === null);
ok("A song that borrows a chord (D, C, G in D) isn't flagged",
   m.sheetKeyMismatch({ ...wrongLabel, key: "D", chordpro: progression(["D", "C", "G", "D"]) }) === null);
wrongLabel.layout_prefs.melody = m.melodyFromRecording(wrongLabel, { recording_key: "Cm", low: 55, high: 67 });
const fixedMelody = m.melodyAfterKeyFix(wrongLabel, "Am");
const fixedSong = { ...wrongLabel, key: "Am", layout_prefs: { melody: fixedMelody } };
ok("Fixing a wrong key label works the range out again from the original",
   m.sungRange(fixedSong).low === 52 && m.originalMelody(fixedSong).low === 55, JSON.stringify(m.sungRange(fixedSong)));

// Review follow-ups.
ok("Any spelling of a key maps to the one the key picker lists",
   m.canonicalKey("Gb") === "F#" && m.canonicalKey("D#m") === "Ebm" && m.canonicalKey("A#m") === "Bbm" && m.canonicalKey("Abm") === "G#m" && m.canonicalKey("C#") === "Db");
const yourOriginal = { ...wrongLabel, layout_prefs: { melody: m.melodyFromRecording(wrongLabel, { recording_key: "Cm", low: 55, high: 67 }, "you") } };
const afterYours = { ...yourOriginal, key: "Am", layout_prefs: { melody: m.melodyAfterKeyFix(yourOriginal, "Am") } };
ok("Fixing the key after you entered the original works the range out again from it",
   m.sungRange(afterYours).low === 52 && m.originalMelody(afterYours).source === "you", JSON.stringify(m.sungRange(afterYours)));
const handNotes = { ...wrongLabel, layout_prefs: { melody: m.melodyFromSung(wrongLabel, 50, 62) } };
const afterHand = { ...handNotes, key: "Am", layout_prefs: { melody: m.melodyAfterKeyFix(handNotes, "Am") } };
ok("Fixing the key keeps notes you set on this sheet by hand",
   m.sungRange(afterHand).low === 50 && m.sungRange(afterHand).high === 62, JSON.stringify(m.sungRange(afterHand)));

// One Sweet spot score, 1–5★ (v0.7.17). Old Range marks still count until the song is rated.
ok("Stars are the Sweet spot score", m.sweetSpot({ vocal_rating: 3 }) === 3 && m.sweetSpot({ vocal_rating: 3, vocal_comfort: "sweet_spot" }) === 3);
ok("An old Sweet spot mark counts as 5★, an old Too low or High stretch as 2★",
   m.sweetSpot({ vocal_comfort: "sweet_spot" }) === 5 && m.sweetSpot({ vocal_comfort: "too_low" }) === 2
   && m.sweetSpot({ vocal_comfort: "high_stretch" }) === 2 && m.sweetSpot({}) === null && m.sweetSpot({ vocal_rating: 0 }) === null);
ok("2★ and below is hard to sing", m.ratedHard({ vocal_rating: 2 }) && !m.ratedHard({ vocal_rating: 3 }) && !m.ratedHard({}));
const twoStarHigh = { ...lib[2], vocal_comfort: null, vocal_rating: 2 };
const rTwo = m.deriveVocalRange([lib[0], lib[1], twoStarHigh]);
ok("A 2★ song reaching past your good songs marks the stretch", rTwo && rTwo.stretchHigh === 70 && rTwo.stretchLow == null, JSON.stringify(rTwo));
const recTwo = a.getIdealVocalRangeRecommendations(twoStarHigh, [lib[0], lib[1], twoStarHigh]);
ok("A 2★ song whose notes run high gets a lower key", recTwo.felt && recTwo.pureTranspose?.semitoneShiftFromCurrent < 0, JSON.stringify(recTwo.felt));
const rateLib = [
  { id: "r1", title: "Bravo", artist: "Zed", key: "G", chordpro: sheet("G"), vocal_rating: 4, layout_prefs: { melody: { low: 47, high: 64, key: "G", source: "you" } } },
  { id: "r2", title: "alpha", artist: "Yan", key: "E", chordpro: sheet("E"), layout_prefs: {} },
  { id: "r3", title: "Charlie", artist: "Xu", key: "C", chordpro: sheet("C"), vocal_comfort: "too_low", layout_prefs: { melody: { low: 40, high: 55, key: "C", source: "ai" } } },
  { id: "r4", title: "Delta", artist: "Wu", key: "A", chordpro: sheet("A"), vocal_rating: 5, layout_prefs: {} }
];
const order = (sort) => a.sortSongsForRating(rateLib, sort).rows.map((r) => r.song.id).join();
ok("The table sorts by song name, ignoring capitals", order({ by: "title", dir: 1 }) === "r2,r1,r3,r4", order({ by: "title", dir: 1 }));
ok("Sweet spot sorts high to low first, unrated last", order({ by: "stars" }) === "r4,r1,r3,r2", order({ by: "stars" }));
ok("Sweet spot low to high puts the songs still to rate first", order({ by: "stars", dir: 1 }) === "r2,r3,r1,r4", order({ by: "stars", dir: 1 }));
ok("Range sorts by the highest note, songs with no range last", order({ by: "range" }) === "r1,r3,r2,r4" && order({ by: "range", dir: 1 }) === "r3,r1,r2,r4", order({ by: "range" }) + " / " + order({ by: "range", dir: 1 }));
ok("Sings in sorts by key from C", order({ by: "key" }) === "r3,r2,r1,r4", order({ by: "key" }));
const ratePage = a.renderAnalyticsDashboardHTML(rateLib, { tab: "songs", sort: { by: "title", dir: 1 } });
ok("Rate songs lists every song with five stars each",
   (ratePage.match(/data-rate-row=/g) || []).length === 4 && (ratePage.match(/class="rate-star[ "]/g) || []).length === 20);
ok("The chosen star is pressed and the ones below it are lit",
   /data-rate="4" data-rate-song="r1" aria-pressed="true"/.test(ratePage.replace(/\s+/g, " ")) && (ratePage.match(/rate-star is-on/g) || []).length === 4 + 2 + 5);
ok("Rate songs counts what's rated, and marks AI-estimate ranges", ratePage.includes("3 of 4 songs rated") && ratePage.includes("~E2–G3"), ratePage.match(/rate-count[^<]*<|~[^<]*/g));
ok("The sorted column says which way it's sorted", /aria-sort="ascending">\s*<button type="button" class="rate-sort is-sorted" data-sort="title"/.test(ratePage));
ok("My Keys has a Rate songs view and a Range & keys view",
   ratePage.includes('data-keys-tab="songs" aria-pressed="true"') && a.renderAnalyticsDashboardHTML(rateLib).includes('data-keys-tab="keys" aria-pressed="true"'));

document.getElementById("out").textContent = JSON.stringify(results);
"""


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path.startswith("/__melody_test.html"):
            body = f'<!doctype html><meta charset="utf-8"><pre id="out"></pre><script type="module">{TEST_JS}</script>'.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        super().do_GET()


def main():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = ThreadingHTTPServer(("127.0.0.1", port), partial(Handler, directory=str(ROOT)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        dom = subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", "--virtual-time-budget=5000",
             "--dump-dom", f"http://127.0.0.1:{port}/__melody_test.html"],
            capture_output=True, text=True, timeout=60,
        ).stdout
    finally:
        server.shutdown()
    m = re.search(r'<pre id="out">(.*?)</pre>', dom, re.S)
    if not m or not m.group(1).strip():
        print("FAIL: Chrome did not produce output:\n", dom[:2000], file=sys.stderr)
        sys.exit(2)
    results = json.loads(html.unescape(m.group(1)))
    failed = [r for r in results if not r["pass"]]
    for r in results:
        print(f"[{'PASS' if r['pass'] else 'FAIL'}] {r['name']}" + (f" — {r['detail']}" if not r["pass"] else ""))
    print(f"\nmelody_test: {len(results) - len(failed)}/{len(results)} passed.")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
