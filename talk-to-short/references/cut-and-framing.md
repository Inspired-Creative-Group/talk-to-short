# Choosing the cut and framing the speaker (Steps 2 to 4)

## Reading transcript/words.txt

```
# Words, numbered. Keep ranges go in cut.json as [first, last] word numbers.
# source 0: IMG_4410.MOV
[   0-9   ]    0.52-   4.24  Our sour dough takes three days, and that's on purpose.
            ... pause 1.2 s
[  10-13  ]    5.40-   6.75  I'm Shivaun, I run
            ... pause 0.7 s
[  14-27  ]    7.40-  12.50  um, I'm Shivaun, I run Fennel Street Bakery, and people always ask why we
[  28-34  ]   12.56-  14.99  can't just bake more on a Friday.
            ... pause 1.9 s
[  35-40  ]   16.90-  18.82  So day one, we feed the
            ... pause 1.3 s
[  41-42  ]   20.10-  20.73  no wait.
# source 1: IMG_4411.MOV
[  43-48  ]    0.40-   2.50  Day one, we feed the starter.
            ... pause 0.8 s
[  49-55  ]    3.30-   5.88  It's been going since, uh, since 2014.
```

- `[first-last]` are word numbers: the numbers `cut.json` uses. The words on a line are numbered
  in order from the first number (`um,` is 14, `I'm` is 15). `transcript/words.json` lists every
  word with its number (`i`) when counting gets long.
- The times are on that recording's own clock; each recording starts at 0. They are not used
  after this step.
- `... pause N s` marks a silence of 0.6 s or more. A line also ends at a sentence end or after
  14 words, so a range may start or end in the middle of a line.
- `# source N: file` marks where the next recording starts.

## Choosing the keeps

1. Read the whole transcript first and say the message in one sentence: what the person is
   trying to get across, from the first line to the ask.
2. For each line of that message, keep the best take. Usually that is the last complete one:
   people restart until it comes out right. A complete, fluent take beats a slightly better
   word in a broken one.
3. Drop false starts, restarts, "no wait", "sorry, again", "is it recording?", repeated lines,
   and asides that do not serve the message.
4. Drop fillers (um, uh, you know) only where they break a sentence. To skip one inside a good
   take, split the range around it. Each split makes a small jump in the picture, which is normal
   in this format; a natural "so" or "and" can stay.
5. One range never crosses a `# source` line: split it, one range per recording.
6. Ranges play in the order written. Whole sections may be moved when the story reads better
   (the offer after the explanation, not before). Do not glue half-sentences from different
   takes unless the words truly join.
7. The first kept words play under the title on frame one. Open on the hook line, not on
   "hi, so, today I want to talk about".
8. Shorter is better when nothing is lost: cut asides before content.

### Worked example

For the transcript above:

```json
{"keeps": [[0, 9], [15, 34], [43, 51], [54, 55]]}
```

- `[0, 9]`: the opening line, clean on the first try.
- 10 to 13: a false start. 14 (`um,`): a filler that breaks the restart. Both dropped.
- `[15, 34]`: the complete take of the introduction.
- 35 to 42: a fumbled try ("So day one, we feed the ... no wait."), retaken in the next recording.
- `[43, 51]` and `[54, 55]`: "Day one, we feed the starter. It's been going since 2014.", with
  "since, uh," (52 to 53) cut out of the middle.

The note for the checkpoint: "Dropped a false start of the introduction, a fumbled first try at
'day one' and a stumble on 'since 2014'."

### Pauses: `--max-gap`

`cut.py` shortens any pause inside a range that runs longer than about half a second
(`--max-gap`, default 0.45 s). Read the timeline it prints; if the speech feels rushed, rerun
with `--max-gap 0.6`, if it drags, `--max-gap 0.35`. `--no-grade` skips the light contrast and
colour lift `cut.py` applies; use it when skin already looks warm or saturated.

## Framing the speaker

`frame.py` finds the face in one still per recording (taken inside the first kept range) and
sets two crops: FULL (the speaker fills 1080x1920; face about a quarter of the frame width,
centred about a third of the way down) and STACK (1080x880 under a screen; face centred in that
panel). It writes `framing.json` and `framing_check.png`: for each recording, FULL on the left and
STACK on the right with grey above it where the screen will be.

### Checks on framing_check.png

- The whole head is in, with air above it; the chin is not cut; shoulders are visible. This is a
  wide seat, not a tight crop on the face.
- In FULL, the eyes sit near the upper third, and there is room below the chin: captions sit in
  the lower third.
- Nothing important is cut at the sides: hands, a product being held up.
- In STACK, the face is clear and roughly centred in the lower panel, not touching the seam.
- With several recordings, check every row.

### Nudges

Run `frame.py` again with the full set of flags each time (each run starts from the detected
face), then rerun `cut.py`.

| Looks | Flag |
|---|---|
| FULL too tight, head or hands cut | `--full-zoom 0.9` (or 0.8); works only while the recording has room around the crop |
| FULL too far away | `--full-zoom 1.15` (tighter always works) |
| STACK too tight or too far | `--stack-zoom 0.9` or `1.1` |
| speaker sits too low (lots of air above, chin near captions) | `--shift-y 0.04`: raises the speaker in the frame |
| top of the head too close to the edge | `--shift-y -0.04`: lowers the speaker |

`--shift-y` is a fraction of the recording's height; a positive value raises the speaker in the
picture. Trust the check image.

On a landscape recording the FULL crop already uses the whole height, so `--full-zoom` below 1 and
`--shift-y` cannot change FULL (they still change STACK), and the only sideways lever is the `cx`
in `--face`. The same holds for any recording where the speaker fills the frame. Portrait phone
recordings give the widest seat.

### When no face is found (exit 3)

The browser's face detector works in Chrome on macOS; elsewhere it often finds nothing. Then
`frame.py` writes `framing_grid.png`, the still with a 10 by 10 grid labelled 0.1 to 0.9 along the
top and left edges, and exits with code 3.

1. Read `framing_grid.png` as an image.
2. Read the face's left and right edges (ear to ear) along the top scale: for example 0.45 and
   0.59, so the width is 0.14 and the centre x is 0.52.
3. Read the centre y at the nose on the left scale: for example 0.40.
4. Rerun: `frame.py "<work>" --face 0.52,0.40,0.14`, plus any nudges.

`--face` sets the same position for every recording. If the takes were framed differently, check
each row of `framing_check.png` and accept the best compromise, or ask the person which takes to
use.

### Sharpness

`frame.py` prints a NOTE when the FULL crop has to be enlarged more than 1.6 times. A 1080p
landscape recording is enlarged about 1.8 times (slightly soft); a 720p landscape one about 2.7
times (visibly soft). 4K landscape and portrait phone recordings stay sharp. A zoom above 1
enlarges more. Tell the person when it will look soft; the real fix is a portrait or 4K recording
next time.
