# Troubleshooting

First read only the failing step's own message (the scripts print what is wrong and what to do)
and the last lines of `<work>/log/steps.jsonl`. Fix the input, then rerun that step and the ones
after it. Never edit the scripts.

## Setup (Step 0)

| Symptom | Cause | Fix |
|---|---|---|
| `[MISSING] ffmpeg + ffprobe` | not installed or not on PATH | macOS `brew install ffmpeg`; Windows `winget install Gyan.FFmpeg`; Linux `sudo apt install ffmpeg` (or the distro's package). Open a new terminal, rerun `doctor.py` |
| `ffmpeg filters: missing ...` or `libx264 missing` | a stripped-down ffmpeg build | install a full build with the commands above. Text filters (drawtext, libass) are not needed: the browser draws all text |
| `[MISSING] local Whisper` | openai-whisper not installed | `pipx install openai-whisper`, or `python3 -m pip install --user openai-whisper` (Windows: `py -m pip install --user openai-whisper`, then add the Scripts folder pip names to PATH). Open a new terminal |
| `[MISSING] browser` | no Chrome, Edge, Brave or Chromium found | install any one (all free), or set `TALK_TO_SHORT_BROWSER` to the browser's executable path |
| `python3` not found on Windows | Windows names it `py` | type `py` wherever the steps say `python3` |
| `[note] memory: N GB` under 8 | small machine | close other apps; `transcribe.py ... --model base`; `TALK_TO_SHORT_THREADS=2` |
| Linux, snap Chromium will not start ("browser exited at start") | snap browsers may refuse a profile folder under `/tmp` (untested) | set `TMPDIR` to a folder under the home folder, or install a non-snap Chrome or Chromium |
| A command is cut off after 2 minutes with no result | the tool's command time limit; the first transcribe also downloads the model | rerun `transcribe.py`, `gather.py` or `build.py` with a 10-minute timeout or in the background |

## Recording and words (Steps 1, 2, 4)

| Symptom | Cause | Fix |
|---|---|---|
| `needs both picture and sound` | an audio-only or silent file | export the recording again with picture and sound |
| `WARNING: ... is HDR` | phone HDR video; it is not tone-mapped | if the stills look flat or grey, ask for an SDR export (most phone editors and free converters can) and start again |
| Names wrong in captions | Whisper mishears names and brand words | add `"heard": "Right"` to `fix` in plan.json, spelled as on the person's site; check `cards/captions.txt` after `--stills-only` |
| Captions run early or late on some words | Whisper's word times drift on fast or noisy speech | try `--language xx`, or `--model medium` (slower). A new transcript renumbers the words: rewrite `cut.json`, then redo Steps 3 onward |
| Wrong language detected | short or mixed-language recording | rerun Step 1 with `--language en` (or the right code) |
| `cut.json keep N: [a, b] crosses two recordings` | a range spans a `# source` line | split it into one range per recording |
| `cut.json keep N: [a, b] is not a valid word range` | numbers not from `transcript/words.txt`, or the transcript was redone | take the numbers from the current `transcript/words.txt` |
| Speech feels rushed or drags | pauses cut too hard or too soft | rerun `cut.py` with `--max-gap 0.6` or `0.35` |

### Word timings from another engine (`--words`)

```bash
python3 "${CLAUDE_SKILL_DIR}/scripts/transcribe.py" "<work>" "<recording>" ["<take 2>" ...] --words words.json
```

`words.json` is a list of words, or `{"words": [...]}`, one file for every recording:
`{"w": "Our", "s": 0.52, "e": 0.71, "src": 0}`. Text in `w` (or `word`), start and end in
seconds on that recording's own clock in `s`/`e` (or `start`/`end`), and `src` = the recording's
place in the command, from 0 (default 0). Whisper's own JSON, with words inside `segments`, is
not read as it is: flatten it into this list. `doctor.py` still marks Whisper MISSING and exits 1;
with a `--words` file, Step 0 passes when that is the only MISSING line.

## Framing (Step 3)

| Symptom | Cause | Fix |
|---|---|---|
| Exit 3, `Could not find a face automatically` | the face detector only works reliably in Chrome on macOS | Read `framing_grid.png`, rerun with `--face CX,CY,WIDTH` (see `cut-and-framing.md`) |
| `NOTE: recording N is small for a full-frame crop` | a 1080p or 720p landscape recording enlarged | expect a soft picture; tell the person; a portrait or 4K recording fixes it |
| Head cut, too tight, too low | the default seat does not suit this recording | `--full-zoom`, `--stack-zoom`, `--shift-y` (a positive value raises the speaker), then rerun `cut.py` |
| `--full-zoom 0.8` or `--shift-y` changes nothing in FULL | the crop already uses the recording's full height (every landscape recording) | accept it, or ask for a portrait recording; `--full-zoom` above 1 still tightens |

## The person's material (Step 5)

| Symptom | Cause | Fix |
|---|---|---|
| `the site showed a bot check or an access-denied page (not bypassed)`, or `HTTP 403` | the site blocks automated browsers | never try to get around it. Ask for screenshots of the pages (full-page if they can), rerun `gather.py` with every `--url` plus the screenshots in `--files` |
| A page needs a login | private page | ask for screenshots; same rerun |
| A banner, pop-up or chat bubble still shows in a shot | an overlay the capture did not recognise | do not use that shot. Pick another, or ask for a screenshot. Never accept the banner |
| A shot is blank, grey boxes, a spinner, missing images | the page draws late, or lazy content did not load | pick another shot; rerun `gather.py` (some pages load better on a second try); or ask for a screenshot |
| `still loading after 25 s, captured as it was` | a slow page | LOOK at that page's shots on the sheets before using them |
| A carousel, tab or slider shows only its first state; a video shows a still | captures freeze the page | ask for a screenshot of the state that is needed |
| Earlier shots vanished after a rerun | every `gather.py` run starts the catalog over | rerun with every `--url` and every `--files` together; then check the shot ids in plan.json still exist and still mean the same shot (a rerun can renumber a page's sections: look at `catalog.md` again) |
| `logo: none found` | no usable logo on the site | the end card shows the site name in type; or ask for a logo file and set `brand.logo`; say so at delivery |
| No site at all, or every page blocked: empty kicker and end card, yellow accent | the catalog has no name, address, logo or colour | ask for the business name and a logo file; set `brand.name`, `brand.logo`, `brand.host`, `brand.accent` (`plan-file.md`, "No site") |
| Unused takes or unrelated files appear as shots | a folder passed to `--files` is read with its subfolders | pass a folder that holds only what should be shown; rerun `gather.py` with everything |
| Accent comes out yellow `#FFC400` | the site's colour is grey, black or white | set `"brand": {"accent": "#RRGGBB"}` from the logo's colour, or keep the yellow |
| `PDF not rendered` or `only the first page was rendered` | no `pdftoppm` (poppler): a Mac then renders the first page only, Windows and Linux nothing | install poppler (`brew install poppler`, `sudo apt install poppler-utils`). Windows: ask for screenshots or PNG exports of the pages, or install a Windows build of poppler and put its `bin` folder on PATH |
| `could not read this image` on a HEIC or HEIF file, outside macOS | this ffmpeg build cannot decode HEIC | ask for JPG copies (phones can share photos as JPG) |
| `not an image, video, PDF or text file (.md, .txt)` | an Office document or another type | ask for a PDF export or screenshots |
| A text file's excerpts miss the lines that matter | automatic excerpts take the start of each section | rerun `gather.py` with everything plus `--excerpt "<file>:27-29"` for the exact lines (about 9 lines fit; an excerpt too long for one screen is not drawn and is listed under `## Skipped`: name fewer lines) |
| A text excerpt is hard to read at phone size | too many lines in one excerpt | fewer lines per `--excerpt`; two short excerpts beat one long one |
| A screenshot's edges or small print were cropped | JPG files fill the panel and drift | set `"fit": "whole"` on that beat (PNG files and text excerpts are whole by default; `"fit": "fill"` reverses it) |
| A tall phone clip sits small in the panel | clips much taller than the panel are shown whole in a thin frame | `"fit": "fill"` on the beat crops it to fill instead |
| `makingof.py`: `mscreens` / `mlayout` not made | they are built from stills of this video | run `build.py --stills-only` once, then `makingof.py` again |
| Making-of shots vanished | `gather.py` starts the catalog over | rerun `makingof.py` after every `gather.py` |
| A phone screenshot shows a browser bar with a file name | tall files are shown as pages | set `url_label` on that beat to the page's address |

## Plan and build (Steps 6, 7)

| Symptom | Cause | Fix |
|---|---|---|
| `ERROR:` lines from `check_plan.py` | a field over its limit or missing | each message names the field; see the tables in `plan-file.md` |
| `STOPPED at <step> (exit N)` | that step failed | read the message just above it, fix the input, rerun `build.py` |
| `the video clip is no longer at ...` | a clip given with `--files` was moved or deleted after `gather.py` ran | put it back, or rerun `gather.py` with everything |
| `shot file missing` | the material folder changed after planning | rerun `gather.py` with everything, check the ids |
| `STOPPED: plan.json asks for the look ...` | `look` in plan.json differs from the look the speaker videos were cut with | run the `cut.py` command it prints (about half a minute), then `build.py` again |
| The speaker's skin is orange or too red | warm light or a camera profile | Read the three `out/stills/look_*.png`, let the person pick, set `"look"` in plan.json, rerun `cut.py`. `natural` only on their say |
| No look stills were written | skin measured under the threshold, or the cut already carries a look | `look.py "<work>" --always` writes them anyway |
| A bright patch on the forehead stays after a look | the highlight was clipped in the recording | not recoverable; say so. Softer light or lower exposure next time |
| `the look needs ffmpeg's colorbalance and huesaturation filters` | an ffmpeg older than 5.1 or a stripped build | install a current full ffmpeg, or keep `as-shot` |
| Their own music is not used (the build makes the bed instead) | the file is not named `music.wav`, `music.mp3` or `music.m4a`, or is not in `<work>` itself | rename or move it; the build then prints `using your own music`. Other formats: convert to one of the three |
| Their own music stops before the end | the track is shorter than the video and is not looped | give a longer track, or one they have looped themselves |
| The end card shows an old or wrong logo | the page header had no recognisable logo, so it came from the site's structured data or icons (`logo source:` in `catalog.md` says which) | ask for the logo file and set `brand.logo` |
| Music too quiet or too loud under the voice | the default level is `normal` | `"music_level": "quiet"` or `"loud"` in plan.json, build the next version. The overall loudness stays -14 LUFS |
| Music pumps or stays low between sentences | background noise in the recording holds the dip open | `"music_level": "quiet"`, or `--no-music`; say that the recording is noisy |
| WARNING `... repeats the sentence being spoken word for word` / `only repeats the words being spoken` | a card that duplicates the captions | reword it shorter, give the line a `shot`, or drop the card |
| WARNING `the picture on line N shows for X s` | a points line with a picture arrives late in the card | end the card later, or give that line an `at` |
| The name on the name plate is small | a long name shrinks to fit two lines | break it with `\n` where it reads best, or shorten it (28 characters at most) |
| Text in another script (Cyrillic, Arabic, CJK) looks wrong | bundled fonts are Latin only | check the stills; the browser falls back to system fonts, which may not match |

## Measured checks and review (Steps 7, 8)

| Symptom | Cause | Fix |
|---|---|---|
| `loudness -14 LUFS (+/- 1.5)` is false | a very loud or crushed music file of their own, or a near-silent recording | rebuild with `--no-music` to see whether the music causes it; if the voice alone fails, tell the person the recording level is the problem |
| `true peak at or under -1 dB` is false | AAC encoding overshoots a little (the mix limits at -1.5 dBTP to leave room) | rebuild without their music file or with `--no-music`; if it still fails, report it as an open issue |
| `no black frames` is false | a black stretch in the recording, or a missing panel image | look at the sheets at those seconds; trim that part in `cut.json` or replace the beat |
| `no frozen picture before the end card` is false | the recording froze (dropped frames), or a still screen over a still face for 4 s or more | look at those seconds; cut the frozen part or change what is on screen |
| `end card holds 3 s or more` is false | `end.hold` under 3 | set `end.hold` to 3.5 |
| `score.py` exit 2, `not filled in` | the reviewer left a `?`, or wrote `7/10` or `7,5` | run a new reviewer; the brief says bare numbers only |
| Scores swing about half a point between reviewers | normal variation | compare the fix lists, not the totals; change few things per round |
| Still failing after 3 rounds | a limit of the material or the recording | deliver the best-scoring version with its open issues |

## Slow or tight machine

`TALK_TO_SHORT_THREADS=2` (or another number) before any command sets the threads ffmpeg and
Whisper use; fewer threads use less memory and run longer. `<work>/log/steps.jsonl` records each
step's seconds and peak memory. Whisper is the heaviest step (about 2.7 GB with the small model);
`--model base` is lighter and less accurate.

## From the first full rehearsal

| Symptom | Cause | Fix |
|---|---|---|
| `check_plan.py` ERROR: N s of face only | the talk names things the material does not show | a `points` card in the speaker's words; for long stretches ask the person for their own screenshots or clips; `face_only_ok` only on their say |
| the review keeps asking for a wider or lower frame | the crop already touches the edge of the recording (frame.py prints "did not change") | not fixable from this recording: say so in the delivery note, do not spend a round on it |
| the page that matters was not captured | the crawl follows links in page order | `catalog.md` lists the other pages: rerun with that address as one more `--url` |
| a section shot shows "couldn't verify your connection" or a grey box | an embedded video player that refuses automated browsers | never use it; catalog rows marked `[PLAYER]` need a look on the sheet |
| scores move half a point between rounds with no matching change | each round is a new reviewer | expected: deliver the best version after 3 rounds and report a near miss as one |
| the reviewer reports a missing caption word | sheets sample every 0.5 s | check `cards/captions.txt`; if the word is there, nothing to fix |
| plan times are all wrong after changing cut.json | the timeline moved | `cut/retime.txt` lists old -> new time for every word: move each plan time with it, then `check_plan.py` |
| frame one shows the speaker looking down or mid-blink | the video starts on the first kept word | open on a different line, or accept it; frames cannot be trimmed finer than a word |
| a points card shows numbers on a list that is not steps | lines are numbered by default | `"numbered": false` on that card |
