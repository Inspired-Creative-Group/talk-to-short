---
name: talk-to-short
description: "Turn a recording of one person talking to camera into a finished vertical 9:16 short that shows what they are talking about: their own website pages, product photos and files appear on screen timed to their words, with a title card on frame one, captions, a typed comment ask, an end card with their logo, music (a built-in generated bed, their own track, or none) and sound, and an independent review before delivery. Use for a reel, TikTok, YouTube Short or vertical video made from a talking-head or phone recording plus a website or photos. Free local tools only. Not for: captions or subtitles only, cutting a long video into clips or highlights, AI-generated video, music or audio editing, landscape YouTube edits, or screen recordings with nobody talking."
---

# Talk to Short

In: a recording of one person talking to camera, plus their website and/or photos and files.
Out: a 1080x1920 MP4 that **shows what they are saying**, timed to the word.

Adds ten things a plain cut lacks: a title card on frame one, a real screen for each thing said, two layouts that trade places (face full frame / screen on top with the face below), section labels, one statement card and a name plate for the thing offered, a comment box that types the keyword, a held end card with their logo, music (the built-in bed, their own track, or none) and sound mixed to -14 LUFS, one colour system taken from their site, a wider face-led framing, and a review by a separate agent before the owner sees it.

## When to Use

| The request | What to do |
|---|---|
| "Turn my talking video into a reel / TikTok / Short that shows my site or photos" | Use this skill |
| Captions or subtitles only | Not this: burn captions in directly |
| Cut a long video or podcast into clips | Not this: that is clip picking |
| AI video or images, stock footage | Not this: only the person's own material |
| Music, audio cleanup, silence removal | Not this |
| Landscape or square edit | Not this: output is always 9:16 |
| Screen recording, nobody talking | Not this: it needs a speaker on camera |

## Hard rules

1. One working folder per video (`<work>`). Never delete it. After a change, rerun only the step that changed and the steps after it.
2. Every screen is the person's own material (their site, photos, files, an excerpt of their own text file) or their own spoken words set as a card. No invented graphics, AI images, stock footage, or logos and screenshots of other companies fetched for them. A section of their own page that shows partner logos is their material. The one drawn exception: `makingof.py` visuals, which show only numbers and pictures measured from this working folder, in a video about how the video itself was made.
2b. A card shows the thing. Never a card whose only content is the words being spoken while the captions show the same words.
3. Title card on frame one: at most 8 words and 48 characters, built from what they said. No claims they did not make.
4. Every time in `plan.json` comes from `<work>/cut/words.txt` (the cut timeline), never from `transcript/words.txt`.
5. Spell names and brand words the way the person's own site spells them (`fix` in plan.json).
6. LOOK before moving on: Read `framing_check.png`, every `material/sheet_NN.png` and every still as images. Script output alone is not enough.
7. The cut is never scored by the one who built it: a separate reviewer agent gets only the review folder and `references/reviewer-brief.md`.
8. At most 3 review rounds and at most 3 fix-list lines per round; then deliver the best version with its open issues.
9. Banners and pop-ups are hidden or the shot is dropped, never accepted. Never get around a bot check or a login: ask for screenshots.
10. Never publish, upload or post. The person posts.

## Before starting

- Runs in Claude Code on a local machine (terminal, or the desktop app's local sessions) with ffmpeg, Python 3.9+, Whisper and a Chromium-family browser. It cannot run in a browser chat or a cloud session.
- `${CLAUDE_SKILL_DIR}` is the folder holding this SKILL.md; if it is not filled in, use that folder's absolute path. On Windows type `py` for `python3`. `<work>` is a new folder, e.g. next to the recording.
- `transcribe.py`, `gather.py` and `build.py` can outlast a 2-minute command limit: run them with a 10-minute timeout or in the background. The first transcribe also downloads the Whisper model (about 0.5 GB).
- Read the text views (`words.txt`, `catalog.md`, `captions.txt`), not the JSON. When a step fails, read its message and the end of `<work>/log/steps.jsonl`, then `references/troubleshooting.md`.

| | Formats |
|---|---|
| Recording | MP4, MOV, M4V, MKV, WebM (anything ffmpeg reads) with picture and sound; landscape or portrait, 720p to 4K; several takes are fine |
| Website | public pages; by default the given page plus links it finds, 4 pages in all |
| Photos, screenshots | JPG, PNG, WebP, GIF, HEIC/HEIF, BMP, TIFF, AVIF (HEIC outside macOS only if the ffmpeg build reads it) |
| Video clips to show | MP4, MOV, M4V, MKV, WebM, AVI; played silent in the top panel |
| Documents | PDF, first 3 pages with poppler's `pdftoppm`; without it the first page on macOS, nothing on Windows or Linux; Office files are not read |
| Text files | `.md`, `.markdown`, `.txt`: drawn as readable excerpts (about 9 lines each, at most 6 per file), or exactly the lines asked for with `--excerpt` |
| Output | MP4, H.264 + AAC 48 kHz, 1080x1920, 30 fps, faststart |

## Ask the person up front (one message)

Send all seven in one message, in plain words. Never leave out the music choice.

1. **The recording** file(s). Best is one where they talk about things their site or files actually show. A talk about ideas with nothing to show gets word cards and scores lower: say so, and offer to use another recording.
2. **What to show:** their website address, and/or a folder of about 10 to 15 of their own items: photos, screenshots, short video clips (played silent, cropped to the panel), PDFs (first 3 pages), text files, a logo file. Their own material only: no stock, no AI images, no pictures found online, no other companies' logos. Office files are not read: save them as PDF or screenshots. The folder is read with its subfolders, so it should hold only what they want shown. For things they talk about that their site does not show (other tools, a process, a place): their own screenshots or screen clips of those.
3. **No website:** the business name, a logo file and the brand colour, in the same reply.
4. **Music: one of three.** The skill connects to no music service and needs none.
   - **(a) The built-in bed** (default): generated by code on their machine, licence-clean, basic. Mood `calm`, `warm` or `upbeat`.
   - **(b) Their own track:** a file named `music.wav`, `music.mp3` or `music.m4a` in the working folder replaces the bed. Made with any tool or licensed anywhere; they must hold the rights. It plays from its start, is not looped, and fades out with the video: give one at least as long as the video.
   - **(c) No music** (`--no-music`): voice and sound effects only.

   What happens to either track: it sits under the voice, dips about 6 dB while they speak, comes back in the gaps, and the whole mix lands at -14 LUFS. How loud it sits is `music_level`: `quiet`, `normal` (default) or `loud`; it can change after they listen.
5. **The one thing a viewer should do** (order, book, visit). This becomes the end card line.
6. **The comment keyword** (one word, at most 14 letters), what they send to people who comment, and whether the recording says "comment KEYWORD" (the comment box types it as it is spoken). No keyword is fine: the end card then carries the action.
7. The spoken language, names that are easy to mishear, the name of the thing they offer (for the name plate).

Steps 0 to 4 need only the recording; start them while waiting. Without a site or files there is little to show: say so and ask for at least photos or screenshots.

## Process

### Step 0. Check the machine
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/doctor.py"
```
Gate: exit 0 ("Ready."). Exit 1: pass the `fix:` lines under each MISSING item to the person, stop, run it again once they have installed. `note` lines are advice; under 8 GB memory, use `--model base` in Step 1.

### Step 1. Transcribe
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/transcribe.py" "<work>" "<recording>" ["<take 2>" ...] [--language en]
```
Gate: Read `<work>/transcript/words.txt` end to end. Note the message, the takes, and names Whisper misheard. Pass on any HDR WARNING.

### Step 2. Choose what to keep (Claude)
Write `<work>/cut.json` with ranges of word numbers from `transcript/words.txt`, in playing order:
```json
{"keeps": [[0, 9], [14, 33], [41, 76]]}
```
Keep the best take of each line (usually the last complete one). Drop false starts, restarts, fumbled words, fillers that break a sentence, repeated lines, asides. A range never crosses a `# source` header. Sections may be reordered. Open on the strongest line: the voice runs under the title from frame one. Pauses inside a range are shortened automatically.
Gate: reading only the kept ranges gives the whole message, each line once. Write one sentence on what was dropped, for the checkpoint. Method and worked example: `references/cut-and-framing.md`.

### Step 3. Frame the speaker
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/frame.py" "<work>"
```
Gate: Read `<work>/framing_check.png` (left: full frame; right: the crop under a screen, the dark block = where the screen goes). Pass: whole head with air above, shoulders visible, nothing important cut at the sides, face clear of the dark block. Nudge with `--full-zoom 1.1` (tighter) or `0.9` (wider, only while the recording has room: a landscape recording has none), `--stack-zoom`, `--shift-y`. Exit 3 = no face found: Read `<work>/framing_grid.png`, read the face's centre x, centre y and width off it, rerun with `--face 0.52,0.40,0.14`. A NOTE about enlargement means a soft picture: tell the person. A NOTE that the crop "already uses the whole height" or "did not change" means the recording has no room: that is the framing it allows (say so if the review asks for a wider or lower frame).

### Step 4. Cut
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/cut.py" "<work>" [--max-gap 0.45]
```
Gate: exit 0. Read `<work>/cut/words.txt`: the new timeline that every plan time comes from. Rushed: `--max-gap 0.6`. Dragging: `0.35`. The speaker's colour is left as shot unless plan.json already holds a `look` (Step 7).

### Step 5. Gather the person's material
Run it once with the address given. `catalog.md` ends with the site's other pages: when one matches what is said, run it again with that page as one more `--url`.
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/gather.py" --out "<work>/material" --url https://example.com https://example.com/menu --files "<photos folder>"
```
`--max-pages N` (default 4, crawled pages included), `--no-crawl` for only the given pages. A text file in `--files` becomes excerpt shots; to show exact lines, add `--excerpt "<file>:27-29"` (repeatable; that file then gives only those excerpts). An excerpt shows what the file says: pick the lines that name the thing, not a whole page. **Every run starts the catalog over:** always pass every `--url` and every `--files` together. A folder passed to `--files` is read with its subfolders: pass a folder that holds only what should be shown.
Gate: Read `material/catalog.md`, then LOOK at every `material/sheet_NN.png` (each shot labelled with its id). Read `## Errors` and `## Skipped` there: both list what did not become a shot and why (exit 1 = no shots at all). A page blocked by a bot check or a login stays blocked: ask for screenshots, rerun with them in `--files`. A shot showing a banner, pop-up, chat bubble, half-loaded content or a blocked player's error box is never used (rows marked `[PLAYER]` hold a video or embed: a blocked one is an error box). After a second run, look at the sheets that hold new shots. The `logo:` line (present only when a site was captured) says whether the end card gets a logo or the site name, and `logo source:` says where it came from: the page's header (preferred), or the site's structured data or icons when the header had none. Read `material/logo.png` as an image either way. When it is not the logo their site shows today (an old name, a bare icon), ask for the logo file and set `brand.logo`.

**Optional, only when the person talks about how this video was made** (the cut, the captions, the screens):
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/makingof.py" "<work>"
```
It adds short clips drawn from this run's own numbers (recorded and kept length, the starts of the opening line, a caption with its word times, where the cut comes in) to the catalog as `mcut`, `mcaptions`, `mtakes`, `mpoint`; after the first `--stills-only` build, run it again for `mscreens` and `mlayout`. LOOK at `material/sheet_makingof.png`. `gather.py` starts the catalog over, so run it after gather. Never for a video about anything else.

### Step 6. Plan the screens (Claude)
Write `<work>/plan.json` (fields, limits, worked example: `references/plan-file.md`), then:
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/check_plan.py" "<work>"
```
The judgment the script cannot make:
- One real screen for each thing said, at the word that names it: "the seeded rye" gets the shot whose heading or text says Seeded rye. Match the noun to `catalog.md`, confirm on the sheet.
- Never a generic screen (a home page over a line about prices), never the same shot twice.
- Pick shots a phone can read: headings, hero sections, pictures. A section of paragraph text held for 8 s is unreadable at phone size: use its heading shot, hold it 3 to 4 s, or use an image from that page.
- **A card shows the thing.** A `points` line can carry a shot (`{"text": "The cuts", "shot": "f06"}`): the picture or clip fills the card's body when the line is said, with the words as a small tag. Prefer that to bare words.
- A words-only `points` card is the last resort, for things said that no shot shows (steps, other tools, a list): 1 to 5 short lines that sum up, not the sentence word for word. `check_plan.py` warns when a card or statement only repeats what the captions already show: change the wording, give it a shot, or drop the card. A words-only card held over about 7 s, or a second long one, reads as an empty panel and is what fails the review (both are WARNINGs): ask for screenshots first, and otherwise keep it short and give the face back.
- When the person names the thing they offer (a product, a download, a skill), set a `nameplate`: its name large, a small kicker, up to two tags (`"Free"`, `"Comment SKILL"`). Only the name and words they say.
- **When the things named that no shot shows add up to more than about 15 s: stop and ask the person once for their own screenshots or clips of them, before building.** If they have none, go on with points cards and say at delivery that real screens would score higher. `check_plan.py` refuses any face-only stretch over 12 s; `"face_only_ok": true` is for the person's choice only.
- A new screen where the talk moves on; no shot over 9 s; the first screen or card inside the first 10 s; no face-only stretch over about 8 s while there is something to show (the review fails a long static face); the top panel (title, screens, statement, ask) is up for 30 to 88% of the voice, and most of that should be real screens.
- Give the face back for personal lines.
- Title: the hook in their words, held to the first natural pause (2.5 to 4 s). Statement: the line that matters most, shortened, never the full spoken sentence (up to 3, far apart). Ask: from "comment" to the end of that sentence, at least 2.5 s. End line: the one thing to do.
- No "comment KEYWORD" in the recording: with a keyword the person agreed to, set the ask over the closing sentence (it types by itself). With no keyword, leave the ask out, make `end.line` the action, verb first ("Book a call"), with where to do it in `end.sub`, and say at delivery that there is no comment ask. Never invent a keyword, and never ship with an empty or vague end line.
- `fix` for every misheard name; 2 to 4 `accent_words` that carry the meaning.
- No site, or a blocked one: ask for the business name and a logo file; set `brand.name`, `brand.logo`, `brand.accent`.

Gate: exit 0, and each WARNING judged in one line: fixed, or kept with a reason.

### Step 7. Stills, checkpoint, render
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/build.py" "<work>" --version v01 --stills-only
```
Read every `<work>/out/stills/still_*.png` as an image (each panel, each picture inside a points card, the name plate, where each scrolling page ends up (when the scroll ends on a video player, an embed's grey box or a half-shown section, end the beat sooner or pick another shot), each label, and the speaker alone), and `<work>/cards/captions.txt` (every caption as it will appear; wrong words go in `fix`). Words that look misheard and cannot be settled from the site: list them for the person.

**Colour.** The stills step measures the speaker's skin. When it prints a `look:` NOTE (skin reads orange or oversaturated), Read `out/stills/look_as-shot.png`, `look_clean.png` and `look_natural.png` and put the three in the checkpoint: the person picks. `as-shot` is the default; `clean` is a mild correction; `natural` is stronger and is **never applied unasked**. Their pick goes in plan.json as `"look"`, then rerun `cut.py` (the build stops and prints the command when the cut and the plan disagree). It changes the speaker only, never the screens. Blown highlights (a bright patch on the forehead) are not recoverable: say so. `look.py "<work>" --always` writes the three stills on request.

**Checkpoint with the person, one message:** the screen list (time | what is said | screen and where it came from), one sentence on what the cut dropped, any doubtful words, the look stills if the NOTE printed, the still paths. Wait for a go. Apply changes and rerun `--stills-only`.

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/build.py" "<work>" --version v01
```
Gate: exit 0, `<work>/out/<name>_v01_1080x1920.mp4` exists, every check printed at the end is `true` (`review/v01/checks.json`). Music follows the person's choice: the built-in bed by default (`"mood"` in plan.json); a `music.wav`, `music.mp3` or `music.m4a` in `<work>` replaces it (the build prints `using your own music`); `--no-music` or `"music": false` leaves music out. Level: `"music_level"`, `quiet`, `normal` (default) or `loud`.

### Step 8. Independent review
1. Start a fresh subagent (Agent or Task tool). Its whole prompt: "Read and follow `<absolute path to this skill>/references/reviewer-brief.md`. The review folder is `<absolute path of work>/review/v01`." Nothing else: no plan, no transcript, no hopes.
2. When it replies:
```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/score.py" "<work>/review/v01"
```
- Exit 0: pass. Deliver.
- Exit 1: apply the top 3 lines of its fix list, build `--version v02`, and start a new reviewer on `review/v02`. A line the skill has no control for (a wider frame when frame.py printed "did not change", material that does not exist) is not applied and does not count: answer it with its reason in the delivery note. Trimming an aside is the builder's call; a fix that drops or reorders the person's argument is put to the person first. A line that reverses a fix made in an earlier round is not applied: note the disagreement. When a fix needs more than a limit allows (a fourth statement), use the nearest thing that fits (a label, a points card). Before building the next version, rerun `--stills-only` and look at any still that is new.
- Exit 2: the sheet is not filled in. Run the reviewer again.

| Changed | Rerun |
|---|---|
| plan.json | `build.py` with the next version |
| `look` in plan.json | `cut.py` (same `--max-gap`), `build.py` |
| `music_level` | `build.py` with the next version |
| framing | `frame.py` with every flag again (`--face` too), `cut.py`, `build.py` |
| cut.json | `frame.py` with the same `--face` and nudge flags as before, `cut.py`, re-read `cut/words.txt`, move every plan time using `cut/retime.txt` (old time -> new time of every word), `build.py` |
| material | `gather.py` with everything (then `makingof.py` if it was used), confirm the shot ids, `build.py` |

At most 3 rounds, then deliver the version with the highest weighted average among those whose measured checks all pass (within 0.2 of each other: the later one), with its open issues. Reviewers differ by about half a point between rounds: a near miss is reported as a near miss, not chased with a fourth round. With no subagent tool, review in a fresh pass strictly from the review folder, following the brief, without opening plan.json, and say in the delivery note that the review was not independent.

## Deliver: what to tell the owner

- The MP4 path, its length and size.
- What the cut dropped, in one sentence.
- Which page or file each screen came from.
- The scores against the gates, and every issue the review flagged that is still open.
- Which music it has: the built-in bed (generated by code, licence-clean, plain; name the mood), their own track, or none. Ask them to listen once. All three options stay open with one rebuild: another mood, quieter or louder (`music_level`), their own `music.wav`, `music.mp3` or `music.m4a` in the working folder, or no music (`--no-music`).
- The look applied to the speaker (`as-shot`, `clean`, `natural`) and that the other two can be had with one rerun.
- Fallbacks taken: no logo found (site name instead), a grey site colour (yellow accent instead), no site (name, logo and colour set by hand).
- Nothing was posted or uploaded. They post it.

## What it makes (fixed look; promise nothing more)

- FULL layout (speaker) and STACK (screen on top, accent seam line, speaker below).
- Cards in the person's words: title, statement, points list (each line may show a picture or clip in the card's body), name plate (kicker, name, up to two tags), comment box, end card.
- Captions of 1 to 3 words, upper case, the spoken word on an accent chip; in STACK they ride the seam line.
- Panels slide in from the top, or from the side when one follows another. Page captures scroll inside a browser frame showing their address; photos drift slowly. Shown whole and still, edges kept: PNG files (screenshots), text excerpts, and clips much taller than the panel (a phone recording sits whole in a thin frame). No zoom punches; no motion graphics beyond the optional making-of clips.
- The speaker's colour: as shot, or one of two fixed corrections (`clean`, `natural`) picked by the person. No other grading.
- Generated effects, and music by choice: a generated bed (`mood`: calm, warm, upbeat), the person's own track (`music.wav`, `music.mp3` or `music.m4a` in the working folder), or none. No music service is used. Three levels; the music dips about 6 dB under the voice and comes back in the gaps. Mixed to -14 LUFS, true peak at or under -1 dBTP. No voice EQ or cleanup.

## Known limits

- Word timings: tested with the `whisper` command from openai-whisper only; faster-whisper and whisper.cpp are not wired in. `transcribe.py --words file.json` accepts word timings from anywhere (shape: `references/troubleshooting.md`).
- HDR phone footage is not tone-mapped: export an SDR copy if colours look flat.
- Face detection works in Chrome on macOS; elsewhere expect the grid and `--face` (one position for all recordings).
- Sites behind a bot check or a login cannot be captured. Carousels and tabs show their first state; video embeds show a poster.
- PDFs: first pages, best effort. Office documents are not read.
- A video clip given with `--files` plays silent in the top panel, cropped to fill it (shown whole when it is much taller than the panel, or with `"fit": "whole"`); it is never the main recording.
- Text files: plain Markdown and text only, short excerpts; tables, images and code colouring are not drawn. A long file needs `--excerpt` to show the right lines.
- The looks are two fixed corrections tuned on one orange-skinned recording; they do not fix clipped highlights, mixed light or a green or blue cast.
- The person's own track is not looped, trimmed to a section or beat-matched: it plays from its start and fades out at the end; a track shorter than the video ends early.
- The music dip was measured on a studio microphone; a noisy phone recording may hold the music down longer.
- Making-of visuals are fixed layouts in English, 8 s each (a longer screen loops); they need the run's own data and say nothing about other videos.
- A landscape recording, or one where the speaker sits close to the lens, gives a tight frame that cannot be widened; a portrait recording with room around the speaker frames best.
- A talk about things that exist only on other companies' sites needs the person's own screenshots; without them it gets points cards and the face, and scores lower.
- Frame one is the first kept word: if the speaker is looking down there, only a different opening line changes it.
- One speaker, one camera angle. Without a site, the name, logo and colour come only from `brand` in plan.json.
- Bundled fonts are Latin; for other scripts check the stills.
- The reviewer scores frames, not sound; loudness is measured in `checks.json`.

## Performance

Measured on the build machine at 4 threads, a 122 s 4K recording in three takes becoming a 105 s video: transcribe 31 to 58 s (2.4 to 2.7 GB peak, Whisper small), frame 4 s, cut 23 s (0.9 GB), gather 17 to 49 s per site (browser 1 to 2.7 GB), cards 19 s, sound 5 s, render 17 s (1.0 GB), review 6 s. About 2.5 to 3.5 minutes of machine time plus the planning (each review round adds a build of about 1 minute and a reviewer agent of 3 to 4 minutes, about 200,000 tokens); no step needs more than 3 GB. No slower laptop has been measured yet. `TALK_TO_SHORT_THREADS` sets the thread count; `<work>/log/steps.jsonl` records each step's time and memory.

## References

| File | Holds | Load when |
|---|---|---|
| `references/cut-and-framing.md` | reading words.txt, choosing keeps, framing checks and nudges | Steps 2 to 4 |
| `references/plan-file.md` | every plan.json field and limit (name plate, points pictures, `fit`, `look`, `music_level`), timing rules, warnings, shot choice, worked example | Step 6 |
| `references/reviewer-brief.md` | the reviewer's complete instructions | Step 8: the reviewer reads it; the builder does not need to |
| `references/troubleshooting.md` | symptom, cause, fix | a step fails or a gate does not pass |
