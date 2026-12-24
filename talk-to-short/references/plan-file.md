# plan.json: the screen plan

`<work>/plan.json` says what appears in the top panel, and when. `check_plan.py <work>` checks it
and turns it into `<work>/timeline.json`; `build.py` runs that check first and stops on any ERROR.

## Times

- Every time is seconds on the **cut timeline**: `<work>/cut/words.txt`. Never use the times in
  `transcript/words.txt`; they belong to the raw recordings.
- Each line of `cut/words.txt` starts with the time of its first word. For a word in the middle
  of a line, look it up in `<work>/cut/words.json` (`w` = word, `s` = start, `e` = end).
- `at` snaps to the **start** of the nearest word (if one is within 0.35 s), then moves 0.10 s
  earlier so the screen lands just before the word.
- `to` snaps to the **end** of the nearest word (within 0.35 s), plus 0.06 s, never past the end
  of the voice. Setting `to` at the start of the next phrase can snap to the end of that phrase's
  first word; set it to the end of the last word the screen covers when that matters.
- Everything is rounded to a frame (1/30 s).

## Fields

| Field | Needed | Limits and defaults (as `check_plan.py` enforces them) |
|---|---|---|
| `name` | no | names the output file `out/<name>_<version>_1080x1920.mp4`; lower case and hyphens; default `short` |
| `title.text` | **yes** | frame one and the thumbnail; at most 8 words and 48 characters |
| `title.accent` | no | a phrase inside the text, drawn in the accent colour |
| `title.until` | no | a number; default 2.2; under 1.2 s is an error |
| `title.kicker` | no | small line above the headline; default `brand.name`, else the site name |
| `beats[].shot` | **yes** | a shot id from `material/catalog.json` |
| `beats[].at`, `.to` | **yes** | numbers; at least 1.2 s after snapping |
| `beats[].fit` | no | `"whole"` shows the picture or clip entire and still, edges kept, on the dark panel; `"fill"` crops it to fill the panel (photos then drift). Default: whole for PNG files, text excerpts and clips much taller than the panel; fill for everything else |
| `beats[].url_label` | no | text in the browser bar of a page shot; default the page address, shortened to fit (for a file, its file name: set this) |
| `beats[].say` | no | a note of the words the shot covers; not drawn; handy for the screen list |
| `labels[].at`, `.text` | **yes** | small pill, 1 to 24 characters; `dur` default 2.4 s |
| `statement.at`, `.to`, `.text` | no; all three when given | a card for the line that matters most, shortened: not the spoken sentence word for word (WARNING); at most 60 characters; `accent` optional (drawn in the contrast colour). `statement` may also be a list of up to 3 such cards |
| `points[].at`, `.to`, `.lines` | no | a card listing 1 to 5 things the speaker names, in their words; each line at most 26 characters; about a second a line plus one to read. A line may carry a shot: `{"text": "The cuts", "shot": "f06"}` (or the shot alone, `{"shot": "f05"}`): when the line is said, that picture or clip takes the card's body and the text sits on it as a small tag; it stays until the next line with a picture. Give each picture at least 1 s. A line without a shot shows the list so far. The first line arrives with the card: start the card on the word that names it. Each later line appears when one of its words (4 letters or more) is spoken inside the card's time; a line may instead be `{"text": "...", "at": 12.3}`. A line spoken in the card's last 0.8 s is moved earlier with a WARNING: end the card later |
| `points[].numbered` | no | `true` (default) numbers the lines 1, 2, 3: right for steps. `false` gives plain dots, for a list that is not a sequence |
| `points[].title` | no | small line above the list, at most 28 characters |
| `nameplate.at`, `.to`, `.name` | no; all three when given | a card that builds the name of the thing the person offers, very large on the accent colour. `name`: at most 28 characters on at most 2 lines (`\n` sets the break); at least 2 s. Put it where they say the name |
| `nameplate.kicker` | no | small line above the name, at most 28 characters ("A skill for Claude") |
| `nameplate.tags` | no | up to 2 tags of at most 16 characters, arriving after the name (`["Free", "Comment SKILL"]`); the tag holding the ask keyword is highlighted |
| `nameplate.accent` | no | the one word of the name drawn in the dark colour; default the shortest word |
| `face_only_ok` | no | `true` lifts the 12 s face-only ERROR; only when the person wants the face there |
| `ask.at`, `.keyword` | no (warning if absent) | keyword: one word, at most 14 letters, shown in capitals; the ask lasts at least 2.5 s |
| `ask.to` | no | default the end of the voice |
| `ask.prompt`, `ask.promise` | no | prompt default `Comment`; promise = what they get, one short line |
| `end.line` | **yes** | the one thing to do, a few words |
| `end.sub`, `end.hold` | no | sub default `brand.host`, else the site host; hold default 3.5 s (under 3 fails the review check) |
| `fix` | no | `{"as heard": "right spelling"}`; captions only; several words allowed. Matches whole words, ignoring case and punctuation (`"fall"` does not touch "fallback"); check the result in `cards/captions.txt` |
| `accent_words` | no | caption words drawn in the accent colour |
| `brand.accent` | no | `#RRGGBB`, replaces the site's colour; a grey colour falls back to yellow `#FFC400` |
| `brand.name` | no | the business name: title kicker, and the end card when there is no logo; default the site name |
| `brand.host` | no | the line under the end-card text; default the site host. (A tall screenshot or a PDF page shows its file name in the browser bar unless the beat sets `url_label`) |
| `brand.logo` | no | path to a logo image file the person gave, absolute or relative to `<work>`; replaces the site's logo on the end card. Use it whenever `material/logo.png` is not the logo their site shows today (see `logo source:` in `catalog.md`) |
| `brand.logo_bg` | no | colour of the chip behind `brand.logo`; default `#FFFFFF` (a white logo needs a dark one) |
| `mood` | no | the built-in bed's mood: `calm` (default), `warm`, `upbeat`. Ignored when the person's own track is used |
| `music` | no | `true` (default); `false` = voice and effects only, the same as `build.py --no-music`. The person's own track is not a plan field: a file named `music.wav`, `music.mp3` or `music.m4a` in `<work>` replaces the built-in bed (first found, in that order). It plays from its start, is not looped, and fades out over the last 2 s. No music service is used |
| `music_level` | no | `quiet`, `normal` (default) or `loud`: the music (built-in or their own) sits about 17, 12 or 9 dB under the voice and rises about 5 dB in the gaps. The mix is always -14 LUFS |
| `look` | no | the speaker's colour: `as-shot` (default), `clean` (mild: less orange and red) or `natural` (stronger; only when the person picks it from the look stills). Speaker only, never the screens. Changing it means rerunning `cut.py`, then `build.py` |

A points card whose lines show the things (preferred), a words-only one (the last resort, for
things no shot shows; short summaries, not the sentences word for word), and a name plate:

```json
"points": [{"at": 8.1, "to": 17.2, "title": "Three days", "numbered": false,
            "lines": [{"text": "The starter", "shot": "p1i01"}, {"text": "Cold overnight", "shot": "f02"}, {"text": "The bake", "shot": "f01"}]}],
"points": [{"at": 8.1, "to": 17.2, "title": "Three days", "lines": ["Feed the starter", "Cold overnight", "Bake"]}],
"nameplate": {"at": 39.3, "to": 42.1, "kicker": "This week", "name": "Fennel\n& Raisin", "tags": ["$11", "Comment BREAD"]}
```

Every word on a name plate is the person's own claim: the name they say, tags they say. Words
not found in the transcript get a WARNING.

Times are numbers, not text: `12.3`, not `"12.3"`. Every label needs `at`, a statement needs
`at` and `to`, the ask needs `at`; a missing one is an ERROR that names the field.

## No site, or a blocked one

With files only, or when every page is blocked, the catalog has no name, address, logo or colour:
the kicker and the end card come out empty and the accent is yellow. Ask the person for the
business name and a logo file, then set them by hand:

```json
"brand": {"name": "Fennel Street Bakery", "host": "@fennelstreet", "logo": "/path/to/logo.png", "accent": "#C8553D"}
```

Take the accent from the logo. With no logo file, the end card shows `brand.name` in type: say so
at delivery. A wrong path stops `check_plan.py` with `brand.logo: no file at ...`.

## How items share the panel

- The title, every beat, every statement, every points card, the name plate and the ask take the top panel (STACK layout). Between
  them the speaker has the full frame.
- When one starts before the previous one ends, the later one wins and the earlier one is cut
  short. If they start less than 1.2 s apart, that is an ERROR.
- A gap of under 1.0 s between two panel items is filled by holding the earlier one, and the
  next slides in from the side. A gap of 1.0 s or more returns to the face; the next slides in
  from the top.
- A label sitting over the face is cut short when a screen arrives more than 0.6 s after it.
  Put labels where a screen is already showing, or start the screen with the label.
- The end card starts when the voice ends and holds `end.hold` seconds.
- The ask types the keyword when it is spoken (after the word "comment" if present). If Whisper
  heard the keyword differently, add it to `fix` (`{"bred": "BREAD"}`) so the typing lands on it.
  If the keyword is never spoken, put the ask over the closing sentence, at least 2.5 s; the
  typing then starts about half a second after `ask.at`.
- No keyword at all (the person wants a call, a visit, an order): no `ask`. `end.line` is then the
  only ask: the action, verb first ("Book a call"), and `end.sub` where to do it. The `no ask`
  WARNING stays and is answered with that reason. Never invent a keyword.

## Shot kinds

| Kind | Id | Shown as |
|---|---|---|
| `top` | `p1t` | first screen of page 1 in a browser frame with its address |
| `section` | `p1s03` | one section of page 1, in a browser frame |
| `image` | `p2i01` | one image from page 2; fills the panel and drifts sideways |
| `file` | `f04` | a photo or screenshot the person gave. A JPG (or any non-PNG) fills the panel and drifts; a PNG is taken to be a screenshot and is shown whole and still, edges kept (`fit` reverses either). Taller than 1.6 times its width (a phone screenshot): shown as a page in a browser frame |
| `text` | `f09` | an excerpt of a `.md` or `.txt` file the person gave, drawn readable on a dark page; shown whole and still. The catalog heading gives the file and the lines |
| `pdf` | `f05` | a PDF page, in a browser frame |
| `video` | `f06` | a clip the person gave; fills the panel (a clip much taller than the panel, such as a phone recording, sits whole in a thin frame), plays without its sound and loops if the beat is longer than the clip. Making-of clips (`mcut`, `mcaptions`, `mtakes`, `mpoint`, `mscreens`, `mlayout`, from `makingof.py`) are clips too: 8 s each, only for a video about how it was made. The clip is read from where it was when `gather.py` ran: do not move it |

- Page shots scroll by themselves after 0.8 s, at up to 320 px a second; the panel shows about
  850 px of the 1000 px wide page at once. In a short beat only the top of a long section is
  seen: pick a section whose top shows the thing.
- Empty bands above and below a page capture are trimmed; a short capture is centred. A strip under about 480 px tall sits small in a dark panel (`check_plan.py` warns): prefer a taller section.
- Very wide or very tall photos are shown whole over a blurred copy of themselves.

## Choosing the shots

1. Read `cut/words.txt` and list what is said that could be shown: products, prices, steps,
   places, offers, the site itself ("on our website").
2. For each, find the same words in `catalog.md` (heading and text columns), then LOOK at the shot
   on its contact sheet: the thing must be visible and readable in the top part of the shot.
3. Order of preference: a section whose heading names the thing, then a photo of the thing, then
   the page top. Headings, hero sections and pictures read on a phone; a section that is mostly
   paragraph text does not, least of all held 8 s: take its heading, hold it 3 to 4 s, or use a
   picture from the same page. A page shot scrolls while it is up: on the stills, check where the
   scroll ends, and end the beat sooner when a video player or an embed slides in. Use the page top when the site or that page is what is being named.
4. `at` = the first word of the phrase that names it. `to` = where the talk moves on.
5. One shot per thing, never twice. If a list goes by fast (three items in 3 s), show the section
   that holds the whole list rather than three flashes under 1.2 s.
6. Leave the face for personal lines, jokes and the build-up to the statement.
7. A list of things the material does show: a `points` card whose lines carry the shots. Things
   named that no shot shows (the steps of a process, other companies' tools, a list of
   reasons): a words-only `points` card, the last resort, in the speaker's own short words, over the stretch where they are
   listed; never the sentences word for word, which the captions already show. Never fetch another company's page or logo for it. If such stretches add up to more
   than about 15 s, ask the person once for their own screenshots or screen clips first; if they
   have none, the points cards stand, and the delivery note says real screens would score higher.
8. Check the rhythm on the last line of the `check_plan.py` printout (panel share, real-screen
   share, longest face-only stretch): no shot over 9 s, no face-only stretch over
   about 8 s (over 12 s is an ERROR), something in the panel inside the first 10 s, the top panel (title, screens, statement, ask) up for 30 to 88% of the voice.
9. Statement: their strongest line, shortened so it is not the caption again, in their words. Title: the hook, in their words; a
   number they said may be written as a digit.

## ERRORS (fix every one)

| Message starts with | Do |
|---|---|
| `title.text is missing` / `is too long` | write or shorten the title (8 words, 48 characters) |
| `title.until is under 1.2 s` | raise `until` |
| `title.until must be a number of seconds` | write it as a number |
| `beats[n]: shot 'x' is not in material/catalog.json` | a typo, or an id from an earlier gather run: check `catalog.md` |
| `beats[n]: needs numeric 'at' and 'to'` | give both as numbers |
| `beats[n] (x): ... too short to read` | at least 1.2 s, or drop the beat |
| `statement.text is empty` / `is N characters` | write it, at most 60 characters |
| `statement: needs numeric 'at' and 'to'` | give both as numbers |
| `points[n]: ...` | 1 to 5 lines of at most 26 characters, numeric `at` and `to`, about a second a line plus one; a line's `shot` must be in the catalog |
| `nameplate...` | `name` present, at most 28 characters on 2 lines; kicker at most 28; at most 2 tags of 16; numeric `at` and `to`, at least 2 s |
| `beats[n]: fit must be "fill" or "whole"` | one of the two, or leave it out |
| `music_level must be one of quiet, normal, loud` | one of the three, or leave it out |
| `look must be one of as-shot, clean, natural` | one of the three, or leave it out |
| `A to B s is N s of face only. Show what is said there` | over 12 s: add a shot or a points card; if the things named are not in the material, ask the person for screenshots. `face_only_ok` only on their say |
| `ask.keyword must be one word` | one word, at most 14 letters |
| `ask: needs numeric 'at'` | the second the asking starts, as a number |
| `ask: ... too short to type and post` | start earlier or end later: at least 2.5 s |
| `... starts ... after the ...: they overlap` | two panel items start under 1.2 s apart: move or drop one |
| `labels[n]: text must be 1 to 24 characters` | shorten |
| `labels[n]: needs numeric 'at'` | give it as a number |
| `brand.logo: no file at ...` | fix the path (absolute, or relative to `<work>`), or drop `brand.logo` |
| `end.line is missing` | write the one thing to do |

## WARNINGS (judge each in one line)

| Message | Usually |
|---|---|
| `no ask: nothing on screen tells the viewer what to do before the end card` | with an agreed keyword, add the ask over the closing sentence; with none, `end.line` is the action, verb first, and the delivery note says there is no comment ask |
| `points[n]: a words-only card held N s reads as an empty panel` | give lines a `shot`, end it by 7 s with a real screen or the face, or ask the person for screenshots |
| `N words-only points cards of over 5 s` | keep one at most; ask for screenshots or clips of the things named before building |
| `shot X holds N s: split it or add another shot` | split at a change of subject, or end it sooner |
| `A to B s is N s of face only: what is being said there that could be shown?` | find a shot; keep it only for a personal stretch, and say why |
| `screens cover only N%` | more beats: the format exists to show what is said |
| `screens cover N%: let the speaker have the full frame sometimes` | give the face back for personal lines |
| `shot X is used N times` | choose another shot for the second mention |
| `shot X is a thin strip` | pick a taller section, or accept a small picture |
| `points[n]: "..." is spoken as the card leaves` | end the card later, or merge the line into the one before |
| `nothing but the face after the title for the first 12 s` | bring the first screen or card inside 10 s |
| `N statement cards` | keep the strongest; more than 3 and none stands out |
| `statement repeats the sentence being spoken word for word` | shorten it to the point of the sentence, or drop the card |
| `points[n] only repeats the words being spoken` | give lines a `shot`, reword them as short summaries, or drop the card |
| `points[n]: the picture on line N shows for X s` | end the card later, or give the line an earlier `at` |
| `nameplate: 'X' not found among the spoken words` | keep only words the person says (a price or name they state); otherwise remove them |

## Worked example: a bakery

A fictional bakery, Fennel Street Bakery, at example.com. The owner, Siobhan, recorded 40 s on her
phone and gave her site and two photos.

`cut/words.txt` (Whisper heard her name as "Shivaun" and wrote "sour dough"):

```
# Kept words on the new timeline: seconds, then the words that start there.
# total 40.20 s, 132 words, 5 pieces. JOIN = a cut between two pieces.
  0.10  Our sour dough takes three days,
  1.62  and that's on purpose.
  2.95  I'm Shivaun,
  3.60  I run Fennel Street Bakery,
  5.10  and people always ask why we can't just
  6.70  bake more on a Friday.
  8.12  -- JOIN --
  8.12  Day one,
  8.80  we feed the starter.
  9.90  It's been going since 2014.
 11.45  Day two,
 12.10  the dough sits in the cold overnight.
 14.00  That's where the flavour comes from.
 15.90  Day three,
 16.50  we bake.
 17.30  -- JOIN --
 17.30  This week it's the country loaf,
 19.00  the seeded rye,
 20.10  and the fennel and raisin,
 21.60  which sells out first every single week.
 23.70  -- JOIN --
 23.70  We could rush it.
 24.90  A lot of bakeries do.
 26.30  But you can taste the difference,
 28.10  so we don't.
 29.20  Slow is the recipe.
 31.00  -- JOIN --
 31.00  If you want a loaf for the weekend,
 33.00  order by Thursday on the website and pick
 35.66  it up Saturday morning.
 37.10  Comment bread and I'll send you this week's
 39.78  menu.
 40.20  -- END OF VOICE --
```

`material/catalog.md`:

```
# Shots: Fennel Street Bakery

site: Fennel Street Bakery (https://example.com/)
about: Naturally leavened bread, baked in small batches.
accent #C8553D (ink #FFFFFF), background #FBF7F0, text #2B2118
logo: logo.png 640x220 on chip #FFFFFF

id | kind | size | heading | text
--- | --- | --- | --- | ---
p1t | top | 1080x1920 | Bread that takes its time | Order by Thursday for Saturday pickup. Order now
p1s01 | section | 1080x1240 | Our starter | Fed twice a day since 2014. Flour, water, time.
p1s02 | section | 1080x980 | Three days, start to finish | Day 1 feed. Day 2 cold proof. Day 3 bake.
p1i01 | image | 1080x1350 | Our starter | alt: jar of bubbling sourdough starter
p2t | top | 1080x1920 | Menu | This week's bread. Order by Thursday.
p2s01 | section | 1080x1600 | This week's bread | Country loaf $9 / Seeded rye $10 / Fennel & raisin $11
p2i01 | image | 1080x1080 | Seeded rye | alt: seeded rye loaf on a board
p2i02 | image | 1080x1080 | Fennel & raisin | alt: fennel and raisin loaf, sliced
p3s01 | section | 1080x900 | Order for pickup | Order by Thursday. Pick up Saturday 8 to 12.
f01 | file | 2160x1620 | oven loading | 
f02 | file | 1440x2160 | baskets fridge | 
```

`plan.json`:

```json
{
  "name": "fennel-street-sourdough",
  "title": {"text": "Why our sourdough takes 3 days", "accent": "3 days", "until": 2.9},
  "beats": [
    {"at": 3.60, "to": 5.10, "shot": "p1t", "say": "I run Fennel Street Bakery"},
    {"at": 8.12, "to": 11.45, "shot": "p1s01", "say": "Day one, we feed the starter ... since 2014"},
    {"at": 12.10, "to": 15.90, "shot": "f02", "say": "the dough sits in the cold overnight"},
    {"at": 15.90, "to": 17.30, "shot": "f01", "say": "we bake"},
    {"at": 17.30, "to": 20.10, "shot": "p2s01", "say": "the country loaf, the seeded rye"},
    {"at": 20.10, "to": 23.70, "shot": "p2i02", "say": "the fennel and raisin, which sells out first"},
    {"at": 33.00, "to": 37.10, "shot": "p3s01", "say": "order by Thursday on the website"}
  ],
  "labels": [
    {"at": 8.12, "text": "Day 1"},
    {"at": 11.45, "text": "Day 2"},
    {"at": 15.90, "text": "Day 3"}
  ],
  "statement": {"at": 29.20, "to": 31.00, "text": "Slow, on purpose.", "accent": "Slow"},
  "ask": {"at": 37.10, "keyword": "BREAD", "promise": "and I'll send you this week's menu"},
  "end": {"line": "Order by Thursday", "hold": 3.5},
  "accent_words": ["sourdough", "Thursday"],
  "fix": {"sour dough": "sourdough", "Shivaun": "Siobhan"},
  "mood": "warm"
}
```

What `check_plan.py` printed (exit 0, no warnings):

```
voice 40.20 s + end card = 43.70 s   accent #C8553D
    0.00 -   3.50  TITLE  "Why our sourdough takes 3 days"
    3.50 -   5.33  SCREEN p1t (top, 1080x1920)
    8.03 -  12.00  SCREEN p1s01 (section, 1080x1240)
   12.00 -  15.80  SCREEN f02 (file, 1440x2160)
   15.80 -  17.20  SCREEN f01 (file, 2160x1620)
   17.20 -  20.00  SCREEN p2s01 (section, 1080x1600)
   20.00 -  23.60  SCREEN p2i02 (image, 1080x1080)
   29.10 -  30.87  CARD   "Slow, on purpose."
   32.90 -  37.00  SCREEN p3s01 (section, 1080x900)
   37.00 -  40.10  ASK    comment BREAD (typed at 37.4)
    8.03 -  10.43  label  "Day 1"
   11.33 -  13.73  label  "Day 2"
   15.80 -  18.20  label  "Day 3"
   40.20 -  43.70  END    "Order by Thursday"
  panel up 74% of the voice (real screens 53%); longest face-only stretch 5.5 s (23.6 to 29.1)
ok -> <work>/timeline.json
```

Read it: the title, set to end at 2.9 (snapped to the end of "purpose."), was held to 3.5 s
because the gap to the first screen was under 1 s. Screens cover 74% of the voice; the longest face-only stretch is 5.5 s (23.6 to 29.1, her
"we could rush it" lines, kept personal on purpose). In a first draft the starter beat began at
8.80; the "Day 1" label over the face was then cut to 0.7 s by the arriving screen, so the beat
now starts with the label at 8.12.

The statement is not her sentence word for word (the captions already show "Slow is the recipe"):
it is the point of it, in words she used ("that's on purpose"). Her two photos are JPGs, so they
fill the panel and drift; had they been PNG screenshots they would sit whole and still.

Choices worth noting: `p2i01` (the rye photo) is not used because "the seeded rye" lasts 1.1 s,
under the 1.2 s minimum, so the menu section covering both loaves takes 17.3 to 20.0. `p1s02`
(the three-day section) would repeat what the Day labels say; it stays in reserve if the
reviewer asks for more screen time. Her two photos have no browser bar, so no `url_label` is
needed.

### The screen list shown at the checkpoint

| Time | What is said | Screen (source) |
|---|---|---|
| 0.0 to 3.5 | "Our sourdough takes three days, and that's on purpose." | Title: WHY OUR SOURDOUGH TAKES 3 DAYS |
| 3.5 to 5.3 | "I run Fennel Street Bakery" | Home page, top (example.com) |
| 5.3 to 8.0 | "people always ask why we can't just bake more on a Friday" | Face |
| 8.0 to 12.0 | "Day one, we feed the starter. It's been going since 2014." | "Our starter" section (example.com), label DAY 1 |
| 12.0 to 15.8 | "the dough sits in the cold overnight" | Her photo baskets_fridge.jpg, label DAY 2 |
| 15.8 to 17.2 | "Day three, we bake." | Her photo oven_loading.jpg, label DAY 3 |
| 17.2 to 20.0 | "the country loaf, the seeded rye" | "This week's bread" section (example.com/menu) |
| 20.0 to 23.6 | "the fennel and raisin, which sells out first" | Fennel and raisin photo (example.com/menu) |
| 23.6 to 29.1 | "We could rush it ... so we don't." | Face |
| 29.1 to 30.9 | "Slow is the recipe." | Statement card: SLOW, ON PURPOSE. |
| 30.9 to 32.9 | "If you want a loaf for the weekend," | Face |
| 32.9 to 37.0 | "order by Thursday on the website" | "Order for pickup" section (example.com/order) |
| 37.0 to 40.1 | "Comment bread and I'll send you this week's menu." | Comment box types BREAD |
| 40.2 to 43.7 | | End card: logo, ORDER BY THURSDAY, example.com, COMMENT BREAD |

Cut note for the same message: "Dropped two false starts of the opening line, a fumbled first try
at the three days, and a 6 s aside about the oven repair."
