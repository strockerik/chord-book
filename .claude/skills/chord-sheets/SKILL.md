---
name: chord-sheets
description: Rules and lessons for The Chord Book: making, importing, formatting, fitting, transposing, and key-fitting guitar chord sheets, plus vocal (melody) ranges, database fixes, testing, and deploying. Use before changing anything in js/ (chordpro, render, fit, chords, melody, analytics, song, library, ai), supabase/functions/import-sheet/, the testing-skills/ suites, or SQL for the owner's song library, and before advising the owner on a song's key, capo, or range.
---

# Chord Book: chord sheets, keys, and vocal ranges

The lessons from building, testing, and fixing The Chord Book (Nov–Dec 2026), written so the next
person or AI doesn't repeat the mistakes. Song-by-song cases, the owner's verified ranges, and the
history behind each rule are in `case-log.md` beside this file (private, git-ignored). Read it when
working on a specific song.

## 1. What the owner wants (the test for every change)

1. **Paste anything sloppy, get a clean sheet.** Phone copies, screenshots, hymnal photos, and messy
   pastes are the normal way songs arrive. The AI stays for messy input; building straight from a
   clean source is only a way to be more exact, never a replacement.
2. **Sheets are read while playing and singing.** Every chord sits on the syllable where it's
   played. One page is the goal. Choruses are written out in full each time they're sung, and are
   shortened only when the song won't otherwise fit on one page, or when the player turns on "Hide
   repeated choruses". Text is 11pt, never below 10.5pt, and never grows to fill space. Always
   "Chorus", never "Refrain".
3. **Tab is for memorizing a part, never read while singing.** Tab always spans the full page width
   (never squeezed into a column), sized as large as the width allows (7.5–10pt). The chords and words
   around it may still use two columns. "Hide tabs" sits beside Capo. Play never shows tab, only chords and
   words (`renderPerformSong` passes `hideTabs: true`, v0.7.13).
4. **Each chorus is checked on its own.** A later chorus can change key or words. Never replace it with
   a copy of the first.
5. **Vocal fit is about range, not key.** Judge a song by the lowest and highest notes its melody
   needs, then move it to the key that sits best in the singer's range. Key alone never flags a song.
   A song rated hard to sing always gets a concrete key, applied in one tap with Undo.
6. **Simple to use.** The song screen is Key, Capo, Play, and More; everything else goes under More.
   Plain words, no lost work, every sheet identical in look and structure.
7. **Private and careful with cost.** House Index members only. Song lyrics never go in the public
   repo (tests, comments, prompts, commit messages included): tests use made-up songs. AI cost stays
   low, but never at the cost of a worse sheet.

## 2. Sheet format (ChordPro as the app uses it)

- Header: `{title:}`, `{artist:}`, `{key:}` (the key of the chord shapes as written), `{capo:}`,
  `{tempo:}`, `{time:}`, `{tuning:}` (only when not standard), then a `Form:` line in the notes.
- Sections: `{start_of_verse: Verse 1}` … `{end_of_verse}`, and the same for chorus, pre_chorus,
  bridge, intro, outro, instrumental, tab. `{note: …}` after the start line is the margin note.
- A repeated chorus with the same words and chords is `{chorus}` (or `{chorus: Chorus (2x)}`). A
  chorus with different words or chords, or in a new key, is written out in full (`Chorus in D`).
- **`{chorus}` always means the FIRST main chorus** (not a pre- or post-chorus), or the chorus it names:
  `{chorus: Chorus 2}`. Every way into the book means that: the AI prompt, the direct Ultimate Guitar
  path, and the library loads all compare each chorus with the first. Standard ChordPro replays the
  most recent chorus instead. Until v0.7.12 the parser did too, so a repeat after a chorus with
  different words (or after a post-chorus) showed the wrong words. Each repeat records which chorus
  it plays (`repeatOf`), and nudges edit that one.
- Compare every chorus with the first, word by word and chord by chord, before calling it a repeat.
  When a different chorus came in between, the import writes the repeat out in full anyway
  (`sheetToChordPro`), so no ChordPro reader can show the wrong one.
- Repeats: a whole section repeated is `Bridge (2x)` in its label; some lines repeated get a
  `(Repeat 4x)` line; a chord-only line keeps its count on the line, `[A/C#]   [D] (x4)`, which the
  sheet shows as ×4.
- Chord-only lines: `[G]   [C]   [D]`. Bar charts `| A | C#m7 | Bsus |` become chord-only lines. A
  dashed run `A/C#-D` is two quick chords: `[A/C#] [D]`. `G (hold)` puts `[G]` on the next word and keeps
  `(hold)`.
- Backing vocals stay in parentheses on their own lines. A sung line over about 40 characters is
  broken at a natural phrase.
- Genre is broad: worship, country, rock, pop, stored in `layout_prefs.genre`.
- The chord grammar is `isValidChordToken` (chord_net.ts, mirrored in js/chords.js). Use it
  everywhere. A second, stricter grammar once silently dropped lines with `6/9`, `Δ`, `-7`, or `mmaj7`.
- Slash-chord basses are named from the root, never from the key's accidentals (`spellBass`,
  `respellSlashChord` in js/chords.js; v0.7.14): D/F#, E/G#, A/C#, C/Bb, G/F#. Before, a song in or
  rewritten to a flat key showed D/Gb. Tritones (C/F#) and #5/b6 (C/G#) keep their spelling. The
  display respells stored sheets too; `Chords to Add/Chord Book - Respell Slash Chords.sql` fixes the
  saved text (same rule, checked against the JS on 2,023 chords in PGlite).
- Guitar chord diagrams (`js/chords.js`, `js/render.js`): keep `QUALITY_RE` synced with
  `isValidChordToken` (including acoustic `2`/`4`, power, and slash chords), keep `padLeft = 26` so
  barre labels (`4fr`, `10fr`) never clip on the left, and use dynamic 4–5 fret spans.

## 3. Importing (`supabase/functions/import-sheet/`)

One Edge Function, five modules: `index.ts` (requests, AI calls), `chord_net.ts` (grammar and
validation), `layout.ts` (placement and repairs), `pdf.ts` (PDF text positions), and `ug.ts`
(Ultimate Guitar pages). The owner deploys it by pasting `supabase/paste/import-sheet.ts`, built by
`python3 scripts/bundle_import_sheet.py` (the policy test fails if it's stale), or by Supabase CLI.

**Two paths.**
- **Track A, built straight from the page:** Ultimate Guitar links. Its page data has the title,
  artist, key, capo, and tuning; `[ch]…[/ch]` marks every chord; `[Verse 1]`-style headers name the
  sections. A small Haiku 5.5 call (no lyrics sent) fills in tempo, genre, and a clean title. It falls
  back to Track B when the parse looks weak: fewer than 4 chord lines; phone-split lines (median line
  under 12 characters); a verse with no chords (hymns that print chords only on verse 1); or any
  `[ch]` line that can't be read cleanly. Single-song PDFs can also take Track A, but in testing none of
  the real PDFs did, so don't rely on it.
- **Track B, the AI (Sonnet 5.5):** everything else, and any Track A fallback.

**Ultimate Guitar traps.**
- `[tab]…[/tab]` wraps every chord-line-plus-lyric pair. It is **not** guitar tab. Real tab is found
  by its line shape (`e|--3--`).
- Text before the first section header (band, album, year, "Chords:", chord-shape lists like
  `Bm - x24432`) isn't song content.
- A short cue under a chord line ("Palm muted", "Let ring", "Drums in") is a margin note, not lyrics.
- Repeat counts are one or two digits (`x4`, `(x12)`). `x24432` is a chord shape, not a repeat.

**AI calls (Sonnet 5.5 / Haiku 5.5).**
- Turn thinking off explicitly: `thinking: {type: "between_tools"}` for Sonnet 5.5,
  `{type: "disabled"}` for Haiku 5.5. Both think by default, thinking counts against `max_tokens`, and
  the calls were tuned without it. Import `max_tokens` is 16000.
- Sonnet 5.5 rejects forced `tool_choice`. Use `{type: "auto"}` with `strict: true` tools (every
  object `additionalProperties: false`, every property required) and nudge once if the reply is prose.
- The repair turn sends the AI's reply back **exactly as received** (content, thinking blocks, and the
  real tool id), continuing the conversation actually sent. Validation edits a copy. A rebuilt or edited
  turn is rejected by thinking models.
- A reply with no tool call is an error, never "empty but fine". (A melody reply without the tool once
  marked 25 songs "unknown" for good.)
- Cache the PDF block (`cache_control`) so each song of a set-list PDF reuses it.
- Check the daily cap before any paid call and fail closed. Owner and test accounts are exempt via
  the `CB_UNLIMITED_EMAILS` secret. Refuse a linked page with no chords before spending anything.

**Prompt rules that came from real failures.**
- Ultimate Guitar pages often state no key. Track A names it from how the chords fit (`inferKeyByFit`),
  never from the last chord: a song in B whose lines end on E was labeled E.
- Key: the key the source states. If none, the song's home key at the start: the chord its opening
  section comes home to, which is often not the first chord (a song in D can open on G). Sonnet 5.5
  read "the key the song starts in" as the first chord.
- Section names in the source can be wrong: a "Chorus" whose words never come back is a verse.
- Hymns: give later verses the chords printed on verse 1, on matching syllables.
- Copy chords exactly (A2 stays A2), never fill a song in from memory, and drop chord-shape diagrams,
  CCLI and copyright lines, and site clutter.

**Placement and repair, in order (`tidySheet`).**
1. `applyPlacementNotes`: the AI writes "D over river, A over morning" before each line. If the line it
   wrote already puts every chord on its word, keep it. When the same word is named again ("Am over be,
   G over be"), use the word's next appearance. The old rule stacked all four chords of a chorus that
   repeats one phrase on its first word.
2. `realignToLayout`: wherever exact positions exist (PDF text layer, pasted fixed-width text, a page's
   own columns), the source line replaces the AI's. Match only when the chords agree (same names, or
   mostly the same roots), so a chorus in a new key never takes the old chords. Use each source line
   once, in order, so repeated words with different chords keep theirs. Put back lines the AI joined or
   split. When the AI repeats a line's ending ("…, let it go, let it go"), the source line wins.
3. `restoreChangedChoruses`: when the source names its sections, compare each chorus the AI marked as
   a repeat with the source's chorus at that spot, and write out any that differ. It only runs when the
   source's first chorus matches the sheet's first chorus.
4. `collapseWrittenRepeats`, then `correctKeyLabel`: relabel only when the source states no key, the
   chords fit another key at 90% or better while fitting the AI's key at 75% or less, and the song ends
   on the new key's home chord. That leaves songs on a borrowed chord (D–C–G in D) and songs that
   change key at the end alone.

**Text clean-up.** Ultimate Guitar text carries non-breaking spaces and look-alike letters (Cyrillic
С, О). Normalize them before parsing. Photos may be sideways or two-column; copying spacing from a
photo only helps for fixed-width (chord app) type, never printed hymnals.

**Known limits.** Anthropic's content filter refuses some lyrics; the app says to paste the text and
use the free import, which formats on the device. A tab-only source has no chords to place.

**Fix this song (v0.7.12).** In More, the player says what's wrong in plain words, optionally with a link or
the correct text. The function's `fix` request returns the whole corrected sheet plus a one-line
summary, or a question when it needs a source. Rules: change only what was asked; never fill in words
or chords from memory; every chord checked, with one repair turn (reply sent back as received). The
app shows the changed lines by section (`sheetChanges`) before anything is saved. Apply keeps the old
version in `cb_song_revisions`, saves with Undo, and refuses if the song changed meanwhile. A key-label
change over the same chords re-anchors the melody.

## 4. Fitting a sheet to the page (`js/fit.js`, `js/render.js`, `js/send.js`)

- The ladder, in order: 11pt → two columns → snug spacing → shorten repeats ("Repeat Chorus", "Repeat
  Verse") → wrap long lines → 10.5pt → another page. Before adding a page, try other page breaks.
- Three columns is the last resort before another page (the owner's choice, v0.7.19), only for songs
  whose lines are short: at most 1 in 10 lines too long for a third of the page, never more than 4.
  It restarts at 11pt with every chorus written out (`restoreRepeats`), then shortens only if it must.
  A 1-column or 2-column choice on the song turns it off. The Happy Song (47 lines, 12 sections) needed
  ~1,180px per column in two columns against 860px; most of the gap was 12 section headings, not words.
  The single-song HTML download is never page-fitted; only set-list packets and the on-screen sheet are.
- A repeat may print as a reminder only to reach the fewest pages (one, for a 1-sheet song), or as a
  last resort at the page limit. A song running onto another page anyway writes every chorus out:
  Rubin and Cherise (two different choruses) showed "Repeat Chorus" on page 2 and nobody could tell
  which. Print (`send.js`) writes shortened parts out again (`collapseRepeatedChoruses(pages,
  {undo: true})`) before trying more pages. A reminder names a numbered chorus: "Repeat Chorus 1".
- Repeated sections count in full but may print as reminders. Any repeated non-tab section can become
  "Repeat <kind>". Real verses are never identical, so test fixtures need distinct verses.
- Tab: `column-span: all`, one size for every tab block in the song (the widest fills the width,
  7.5–10pt), up to 8 pages. In `js/chordpro.js`, `isTabStaffLine` detects raw tab rows inside
  non-tab sections (including alternate-tuning prefixes like `eb|` or `C#|`) and pulls an immediately
  preceding plain-text chord-label line into the same monospace `{ tab }` block so labels stay
  column-aligned and hide cleanly with "Hide tabs". `js/render.js` adds `.has-tab` on any section
  containing a tab block; `style.css` (`column-span: all`), `js/fit.js` (`collapseRepeatedChoruses`),
  and `js/send.js` (`twoColumns`) must all match `.has-tab` alongside `.type-tab`.
- Safari: two-column sheets need `markColumnEnds` (no padding at column ends), or the right column
  shifts. Guard any refit on `fonts.ready` (`refitAfterFonts`), or tab songs loop forever.
- Print (`send.js` `fitPrintPages`) is embedded with `toString`, so it must be self-contained.
- Some songs measure 1.5–2 pages even with every step. Let them run on; never shrink below 10.5pt.

## 5. Transposing, capo, tuning, and keys

- Sounding key = written key + transpose + capo + tuning (half step down = −1).
- `{chorus}` repeats must never share chord objects with the chorus they copy. The parser deep-clones
  their segments, and `transposeChordPro` skips repeat directives. Before v0.7.8, every "Rewrite in"
  moved Chorus 1 once more for each repeat. All 16 loaded songs with repeats broke at every shift.
- Minor keys are listed by pitch (`ALL_MINOR_KEYS`). A list in the wrong order once sent Am to F#m.
- Tab is never transposed: mechanical fret shifts (`+N`) destroy open strings and create unplayable
  stretches, so playing in another open key requires re-arranging by ear or sliding a capo. A rewrite
  that changes the chords asks first if the song has tab (`hasGuitarTab`). Taking only the capo off
  doesn't ask, since the tab still matches. Cancel restores the key and capo on screen.
- A rewrite saves the on-screen capo, keeps the melody's notes (moved to the new key, with the original
  untouched), and clears a "hard to sing" rating, since it described the old key. Undo restores it all.
- Nudging a chord inside a `{chorus}` repeat edits the chorus it repeats (the last full chorus before
  it), not always Chorus 1.
- Key label vs. chords (`sheetKeyMismatch`): a quiet hint, never an automatic change. Relative keys
  count as one (Am = C). It needs 8 or more chords played, the written key fitting under 50%, and
  another key fitting 85% or more. A song that opens on its minor home chord is named minor. Fixing the
  label (`fixSheetKey`) also updates `{key:}` and re-anchors the melody, with Undo.
- When proposing a key: prefer capo positions 1–5. Past 5 the guitar sounds thin, and capo-9 tips were
  removed.

## 6. Vocal ranges (`js/melody.js`, `js/analytics.js`)

**Storage** (`layout_prefs.melody`), MIDI numbers (60 = C4):
```
{ low, high, key,                // this sheet's notes, against its written key (no capo, standard tuning)
  source: "ai" | "you", from: "original" | "sheet", confidence,
  recording_key,                  // the original recording's key
  original: { key, low, high, source, confidence, verified?: "Musicnotes" } }
```
- `low`/`high`/`key` are the one saved source for the sheet. What's sung now is always worked out
  (`sungRange` = stored + transpose + capo + tuning) and never saved separately, or it drifts.
- `original` is the recording in **concert pitch**: the key it actually sounds in, with notes in the
  same pitch. A band tuned down a half step playing C#m shapes sounds in Cm. Mixing shape keys with
  sounding notes put whole songs a half step off.
- The melody pickers in More (`refreshMelodyPickers()`, js/song.js) always show `sungRange(shown)`,
  the notes as sung in the key on screen, without jumping an octave, and save hand edits back against
  the written key.
- `melodyFromRecording` moves the recording's notes to the sheet by the smallest key interval (6 half
  steps or less). A sheet 7 or more half steps from the recording can land an octave off. Fitting
  allows for that.

**Trust (v0.7.9; don't undo this).**
- Every range is labeled **Verified**, **Set by you**, or **Estimate** (`rangeStatus`). Only Verified and
  Set by you count for the vocal range, Bad fit, and key suggestions (`trustedRange`). Estimates are
  only shown.
- AI melody recall is not reliable. Against 10 ranges from sheet music, 0 of 45 AI answers had both
  notes within a half step, and they averaged about 6 off. Taking the middle of three answers didn't
  help, nor did leaving out the sheet's chords. The AI also tends to return the sheet's key rather than
  the recording's. Never run lookups on their own. **Look up** asks before replacing any range, showing
  both, and offers Undo. The bulk button only fills songs with no range.
- Verified ranges come from sheet music. Male vocal lines are printed in treble clef an octave above
  how they sound, so subtract 12. Note simplified arrangements (moved to the album key) and editions with
  no vocal line (no range). Saving an unchanged verified original keeps it verified; changing a note
  makes it "Set by you".

**Fitting a song to the voice.**
- Try the melody's own octave or an octave down, never up (`rangeFit`).
- `bestRangeShift` picks the move that gets every note inside first, then room at both ends (up to a
  whole step each side), then the smallest move, then one of the singer's favourite keys.
- **One score (v0.7.17):** Sweet spot, 1–5★, stored in `vocal_rating`. Always read it with
  `sweetSpot(song)` (js/melody.js), never `vocal_rating` directly: songs marked on the retired Range
  scale (`vocal_comfort`) count as 5★ (Sweet spot) or 2★ (Too low / High stretch) until rated, and
  that old mark still says which way to move. Rating a song clears `vocal_comfort`. 4–5★ songs make up
  the voice; 1–2★ is hard to sing. My Keys opens on **Rate songs**, a sortable table of every song with
  a pop-up of its chords (no tab) and Previous / Next, so the owner can sing and rate down the list.
- A song rated too high, too low, or 1–2★ always gets a key that moves the way the rating says, even
  with no trusted range.
- Bad fit lists songs rated hard to sing and songs whose trusted range runs past the voice. A range
  that exactly fills the voice fits but has no room: say so rather than calling it a sweet spot.
- The owner's preset voice is the "John Mayer range": G2–G4 standard (43–67), falsetto to D5 (74).
  Falsetto is shown for reference; songs are matched to the standard range.
- Fix-key buttons: when only the capo needs to come off, say "No capo". In half-step-down tuning, a
  capo on the same shapes beats a rewrite into hard shapes (e.g. "Am shapes + capo 1", not "Bbm").

## 7. The owner's database

- The owner runs all SQL in the Supabase SQL Editor. Never use a service key or admin scripts from an
  automated session. SQL that names songs or holds lyrics lives in `Chords to Add/` (git-ignored).
- Run a read-only check first, and repair only what it shows. Make repairs idempotent and guarded
  (check the current chords before moving them). The ChordPro column in `public.cb_songs` is
  `chordpro` (not `body`). Never parse or splice multi-line sections with regexes in PostgreSQL: under
  POSIX ARE rules, the first quantifier sets greediness for the entire branch, so `[^}]*` before `.*?`
  turns `.*?` greedy across multiple `{end_of_chorus}` blocks and shifts later verses and ending
  choruses too. Always split and edit ChordPro line-by-line in PL/pgSQL.
- `cb_songs` has a trigger that sets `updated_at` on every update, so timestamps show whether a script
  ran. Every row a script updates shares one timestamp.
- Match titles case-insensitively, with curly apostrophes made straight.
- Check a key-fit audit before trusting it. It missed 20% of broken choruses, mostly in songs whose
  correct chorus already fits the key poorly. Compare each section with the originally loaded chords;
  every section of a correct rewrite moves by the same amount.
- Test SQL locally in PGlite (`npm:@electric-sql/pglite`, real Postgres in Deno) against the app's own
  JavaScript before handing it over. Start PGlite before installing any `window` shim.
- A song's range written by SQL as "you" with a verified original counts and is never replaced by a
  bulk guess. Keep a range the owner set by hand (`from: "sheet"`) and only fill its `original`.

## 8. Testing

Run all of these before any deploy, and confirm each one printed its own count:
- `chords_test.py` (grammar, transposition, diagrams)
- `chordpro_test.py` (parse/serialize, repeats, nudges, tab detection; `inline_module` must strip
  `export` from `export async function` as well as sync declarations when bundling ES modules into a
  classic `<script>` for headless Chrome)
- `edge_function_policy_test.py` (caps, logging, safety, prompt rules, paste-file sync, no automatic
  lookups)
- `melody_test.py` (range math, trust, Bad fit, What's new)
- `tuner_test.py` (pitch finder accuracy on every string with noise, automatic E → Eb → D switching,
  locking, ticks, silence)
- `import_layout_test.py` (needs Deno; type-checks the function and the paste copy, then placement and
  Track A checks)
- `behaviour_test.py` and `render_fit_test.py` (headless Chrome: saving, Undo, Play, fitting, 360–430px
  viewports)

Also:
- **Paid live imports:** `ai_import_live_test.py --spend` signs in as the test account and runs the
  `House Index Test/` set plus links (paid testing is approved). Each case replaces its own songs. The
  report shows `placed_by` (layout, ai-copy, ai) and scores against the library.
- **Transposition audit:** every loaded song at every shift from −6 to +6. Each played chord moves by
  exactly the shift, words and sections stay, and the round trip restores the sheet.
- **End-to-end:** Playwright with WebKit (Safari's engine) and Chrome (`channel="chrome"`), at phone
  and desktop sizes, with a fake AI and database. Stub `window.confirm` in the page instead of
  Playwright dialog handling, and skip screenshots in WebKit runs (both stalled WebKit). Use Chrome for
  screenshots.
- **iPhone status bar:** check the pinned top bar against WebKit's rule: hit-test 4px down at top
  centre, take the first fixed or sticky ancestor, at least 90% wide, more than 10px tall, mostly opaque,
  no backdrop-filter. Check at rest and scrolled.

Session scratch space can be wiped between days, taking Playwright (1.65.2), Deno, and its package
cache with it. Reinstall, use a fresh `DENO_DIR`, and rerun. A suite that printed no count didn't run.

## 9. Deploying

- Bump the version in four places: `APP_VERSION` (js/core.js), `VERSION` (sw.js), the version text in
  index.html, and a new first entry in js/revisions.js (the What's new list; a test checks it).
- Function changes: rebuild the paste file, run the policy and import-layout tests, and tell the owner
  to paste `supabase/paste/import-sheet.ts`.
- Push only when the owner asks. GitHub Pages deploys `main`. Confirm the live `APP_VERSION`, then
  compare the changed files with the live copies.
- On iPhone, a fixed, page-coloured bar at the top (`.status-bar-cap`) keeps the app out of the blurred
  status bar. Sticky doesn't work there, because html and body hide sideways overflow.

## 10. How to work with the owner

- Show results, not process. Say plainly what was checked and what wasn't (a real iPhone, the live
  account).
- Test a reviewer's or another AI's claims against the code and data before agreeing. Several confident
  summaries (repair counts, "verified" ranges, "all songs in key") were wrong in the details.
- Don't count other AIs' remembered numbers (keys, ranges) as facts.

## 11. Tuner (top bar since v0.7.15; under More in v0.7.14)

- `js/pitch.js` is pure math: YIN pitch detection after a 1.2 kHz 4th-order low-pass (without the
  filter, 10 dB of hiss gave up to 20 cents of error; with it, half a cent), and `createTuner`, which
  follows the note played. A note switches only 65 cents past the old one, heard three times in a
  row, so it never flickers at halfway. The string row follows the note's tuning: tune the low E down
  and it becomes Eb with the half-step-down strings, then D in drop D. Tap a string to lock onto it.
- `js/tuner.js` does the microphone and screen. It only listens: the microphone goes into an
  AnalyserNode that is never connected to the speaker (the owner never wants it to make a sound; the
  end-to-end test fails on any connection to the speaker). Voice processing (echo and noise cancelling,
  auto volume) is off because it bends pitch. The AudioContext is made inside the tap (iPhone rule).
  Closing it any way stops the microphone (a sheet close guard), and so does the app going to the
  background. It keeps the screen awake while open.
- Loudness gate (v0.7.16): `createLevelGate` follows the room's background noise and asks for twice
  it (never under 0.0005 RMS). The first fixed gate (0.006) never heard a soft pluck through a phone
  mic, whose low-cut weakens low strings; the owner reported the low strings as hard to pick up. Room
  noise alone gives no readings because YIN's clarity check rejects it, so the gate can sit low. A
  fixed 0.0015 gate made the needle jumpy in a noisy room; a longer window (8192) didn't help.
- Testing the screen: replace `getUserMedia` with an oscillator stream on `MediaStreamDestination`.
  In WebKit, define it on `MediaDevices.prototype`, and keep a reference to any track you wrap, or
  WebKit replaces the wrapper and the wrap is lost.

## 12. Layout on wide screens

- Above 860px the song list sits beside the sheet; `#toggle-song-list-btn` (left of the song bar)
  hides it so chords and tab use the whole width (`body.song-list-hidden`). A sideways phone (touch
  screen under 500px tall) starts hidden and tucks the list away after a pick; computers start shown.
  Each remembers its own choice. A short desktop window is not a sideways phone (render_fit_test runs
  in a 420px frame).
- `viewport-fit=cover`: keep content clear of the side cutout with `env(safe-area-inset-left/right)`.
- A button style that sets `.is-active` colors must set text and background together: the Tabs
  button once kept white text on a light background while tabs were hidden.

