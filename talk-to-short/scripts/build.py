#!/usr/bin/env python3
"""Step 7 in one command: check the plan, draw, make the sound, render, prepare the review.

    build.py <work> [--version v01] [--no-music] [--stills-only]

Stops at the first step that fails and prints that step's message. --stills-only
stops before the sound and the full render and writes a few stills to look at.
"""
import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import MUSIC_DB, load, peak_child_mb, threads, work_dir  # noqa: E402


WORK = None


def step(name, *args):
    print(f"\n== {name}", flush=True)
    t0 = time.time()
    res = subprocess.run([sys.executable, str(HERE / args[0]), *[str(a) for a in args[1:]]])
    if args[0] == "sound.py" and WORK:           # the other scripts log themselves
        with (WORK / "log" / "steps.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"step": f"sound-{args[1]}", "seconds": round(time.time() - t0, 1),
                                "peak_child_mb": peak_child_mb(), "peak_self_mb": 0, "threads": threads(),
                                "at": time.strftime("%Y-%m-%d %H:%M:%S")}) + "\n")
    if res.returncode != 0:
        print(f"\nSTOPPED at {name} (exit {res.returncode}). Fix what it says above, then run build.py again.")
        sys.exit(res.returncode)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--version", default="v01")
    ap.add_argument("--no-music", action="store_true")
    ap.add_argument("--stills-only", action="store_true")
    a = ap.parse_args()
    global WORK
    work = WORK = work_dir(a.work)
    (work / "log").mkdir(exist_ok=True)

    step("check the plan", "check_plan.py", work)
    # the speaker's look is baked into the cut: a plan that asks for another one needs cut.py first
    want = load(work / "timeline.json").get("look", "as-shot")
    made = load(work / "cut" / "settings.json", default={"look": "as-shot"})
    if want != made.get("look", "as-shot"):
        flags = (f" --max-gap {made['max_gap']}" if made.get("max_gap") not in (None, 0.45) else "") + (" --no-grade" if made.get("no_grade") else "")
        print(f"\nSTOPPED: plan.json asks for the look \"{want}\" but the speaker videos were cut with \"{made.get('look', 'as-shot')}\".\n"
              f"Run this first, then build.py again (with any --max-gap or --no-grade used the first time):\n"
              f"  python3 \"{HERE / 'cut.py'}\" \"{work}\"{flags}")
        sys.exit(1)
    # the cards only change when the plan, the cut or the material did: do not draw them twice for stills and build
    import hashlib
    sig = hashlib.sha1()
    for p in (work / "timeline.json", work / "cut" / "words.json", work / "material" / "catalog.json", HERE / "cards.py"):
        sig.update(p.read_bytes() if p.exists() else b"-")
    stamp = work / "cards" / ".drawn"
    if (work / "cards" / "build.json").exists() and stamp.exists() and stamp.read_text() == sig.hexdigest():
        print("\n== cards and captions unchanged since the last run: reusing them", flush=True)
    else:
        stamp.unlink(missing_ok=True)
        step("draw the cards and captions", "cards.py", work)
        stamp.write_text(sig.hexdigest())
    tl = load(work / "cards" / "build.json")
    if a.stills_only:
        times = [0.0] + [round(i["at"] + min(1.2, (i["to"] - i["at"]) / 2), 2) for i in tl["items"]] + \
                [round(tl["end"]["at"] + 1.0, 2)]
        times += [round(i["to"] - 0.4, 2) for i in tl["items"] if i["kind"] in ("points", "nameplate")]      # the full list, the whole plate
        times += [round(s["at"] + 0.6, 2) for i in tl["items"] if i["kind"] == "points" for s in i["states"] if s.get("pic")]   # each line's picture
        times += [round(i["to"] - 0.3, 2) for i in tl["items"]                               # where a scrolling page ends up
                  if i["kind"] == "shot" and i.get("mode") == "page" and i["to"] - i["at"] > 2.5 and i.get("h", 0) > 900]
        times += [round(l["at"] + 0.8, 2) for l in tl["labels"]]                              # each label
        gaps, t = [], 0.0                                                                    # the speaker alone, full frame
        for s0, s1 in tl["stack"] + [[tl["voice_end"], tl["voice_end"]]]:
            if s0 - t > 1.5:
                gaps.append((s0 - t, round(t + min(2.0, (s0 - t) / 2), 2)))
            t = s1
        times += [at for _, at in sorted(gaps, reverse=True)[:3]]
        step("stills", "render.py", work, "--version", a.version, "--stills", ",".join(str(t) for t in sorted(set(times))))
        step("check the speaker's colour", "look.py", work)
        return

    audio = work / "audio"
    audio.mkdir(exist_ok=True)
    sfx = audio / "sfx"
    if not (sfx / "whoosh.wav").exists():
        step("make the sound effects", "sound.py", "sfx", "--out", sfx)
    mix = ["sound.py", "mix", "--voice", work / "cut" / "voice.wav", "--out", audio / "mix.wav",
           "--events", work / "cards" / "events.json", "--sfx-dir", sfx,
           "--tail", f"{tl['total'] - tl['voice_end']:.2f}",
           "--bed-db", MUSIC_DB.get(tl.get("music_level", "normal"), MUSIC_DB["normal"])]
    own = next((p for p in (work / "music.wav", work / "music.mp3", work / "music.m4a") if p.exists()), None)
    if a.no_music or not tl.get("music", True):
        print("\n(no music: mixing voice and effects only)", flush=True)
    elif own:
        print(f"\n(using your own music: {own.name})")
        mix += ["--bed", own]
    else:
        seed = sum(ord(c) for c in tl["name"]) % 997
        step("make the music bed", "sound.py", "bed", "--seconds", f"{tl['total']:.2f}", "--out", audio / "bed.wav",
             "--mood", tl.get("mood", "calm"), "--seed", seed)
        mix += ["--bed", audio / "bed.wav"]
    step("mix", *mix)
    step("render", "render.py", work, "--version", a.version)
    step("prepare the review", "review.py", work, "--version", a.version)


if __name__ == "__main__":
    main()
