#!/usr/bin/env python3
"""Step 8 (prepared by build.py). Prepare a finished render for an independent review.

    review.py <work> [--version v01]
    review.py --video some.mp4 --out <folder>       (any vertical video, no work folder)

Writes into <work>/review/<version>/ :
  sheets/sheet_NN.jpg   every half second of the video, 20 frames per sheet (5 across, 4 down)
  frames/*.jpg          larger frames: the first frame, each change of screen, the end card
  checks.json           measured facts: size, length, loudness, black or frozen stretches
  SCORES.md             the score sheet the reviewer fills in; score.py reads it

The reviewer is a separate agent that did not build the cut. Give it this folder
and references/reviewer-brief.md, nothing else.
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import die, ffmpeg, load, log_step, need, passthrough, probe, run, save  # noqa: E402

RUBRIC = [("Composition", 15), ("Color Harmony", 12), ("Typography", 12), ("Illustration Quality", 18),
          ("Visual Depth", 12), ("Brand Consistency", 8), ("Emotional Impact", 10), ("Professional Benchmark", 13)]


def measure(video, total):
    res = run([need("ffmpeg"), "-hide_banner", "-nostdin", "-i", video, "-map", "0:a?", "-af", "ebur128=peak=true",
               "-f", "null", "-"], capture=True, check=False)
    tail = res.stderr[-900:]
    lufs = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    peak = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    res = run([need("ffmpeg"), "-hide_banner", "-nostdin", "-i", video, "-map", "0:v", "-vf",
               "blackdetect=d=0.07:pix_th=0.08,freezedetect=n=0.002:d=4", "-an", "-f", "null", "-"],
              capture=True, check=False)
    black = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", res.stderr)]
    fs = [float(x) for x in re.findall(r"freeze_start: ([\d.]+)", res.stderr)]
    fe = [float(x) for x in re.findall(r"freeze_end: ([\d.]+)", res.stderr)]
    frozen = [(s, fe[n] if n < len(fe) else total) for n, s in enumerate(fs)]
    return (float(lufs.group(1)) if lufs else None, float(peak.group(1)) if peak else None, black, frozen)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work", nargs="?")
    ap.add_argument("--version", default="v01")
    ap.add_argument("--video", default="")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    moments = {}
    if a.video:
        video = Path(a.video).expanduser().resolve()
        out = Path(a.out or video.with_suffix("")).expanduser().resolve()
        end_at = None
    elif a.work:
        work = Path(a.work).expanduser().resolve()
        log_step(work, "review", version=a.version)
        tl = load(work / "cards" / "build.json")
        video = work / "out" / f"{tl['name']}_{a.version}_1080x1920.mp4"
        out = work / "review" / a.version
        for it in tl["items"]:
            name = {"title": "title", "shot": f"screen-{it.get('shot', '')}", "statement": "card", "ask": "ask", "points": "points", "nameplate": "nameplate"}[it["kind"]]
            moments[round(min(it["to"] - 0.1, it["at"] + 1.0), 2)] = name
            if it["kind"] == "ask":
                moments[round(it["to"] - 0.3, 2)] = "ask-posted"
        for a0, b0 in tl["stack"]:
            if b0 < tl["voice_end"] - 1.5:
                moments[round(b0 + 0.8, 2)] = "face"
        end_at = tl["end"]["at"]
    else:
        die("give a work folder, or --video and --out")
    if not video.exists():
        die(f"no render to review: {video}")
    info = probe(video)
    total = info["duration"]
    if end_at is None:
        end_at = max(0.0, total - 3.0)
    moments[0.0] = "first-frame"
    moments[round(min(total - 0.2, end_at + 1.5), 2)] = "end-card"

    for sub in ("sheets", "frames"):
        d = out / sub
        d.mkdir(parents=True, exist_ok=True)
        for old in d.glob("*.jpg"):
            old.unlink()
    ffmpeg(["-i", video, "-vf", "fps=2,scale=270:480,tile=5x4:padding=6:margin=6:color=white",
            "-q:v", "3", *passthrough(), out / "sheets" / "sheet_%02d.jpg"])
    for t, name in sorted(moments.items()):
        ffmpeg(["-ss", f"{t:.2f}", "-i", video, "-frames:v", "1", "-vf", "scale=720:1280", "-q:v", "3",
                out / "frames" / f"{t:07.2f}s_{name}.jpg"])
    lufs, peak, black, frozen = measure(video, total)
    frozen = [(s, e) for s, e in frozen if s < end_at - 0.5]       # the end card is meant to hold
    checks = {
        "file": str(video), "width": info["width"], "height": info["height"], "fps": round(info["fps"], 2),
        "seconds": round(total, 2), "lufs": lufs, "true_peak_db": peak,
        "black_stretches": black, "frozen_stretches": frozen, "end_card_seconds": round(total - end_at, 2),
        "pass": {
            "1080x1920": info["width"] == 1080 and info["height"] == 1920,
            "loudness -14 LUFS (+/- 1.5)": lufs is not None and abs(lufs + 14) <= 1.5,
            "true peak at or under -1 dB": peak is not None and peak <= -1.0,
            "no black frames": not black,
            "no frozen picture before the end card": not frozen,
            "end card holds 3 s or more": total - end_at >= 3.0,
        },
    }
    save(out / "checks.json", checks)

    sheets = sorted((out / "sheets").glob("*.jpg"))
    lines = [f"# Review: {video.name}", "",
             f"{info['width']}x{info['height']}, {total:.1f} s. Loudness {lufs} LUFS, true peak {peak} dB.", "",
             "## Measured checks", ""]
    lines += [f"- {'PASS' if ok else 'FAIL'}: {name}" for name, ok in checks["pass"].items()]
    lines += ["", "## What to look at", "",
              "Sheets: one frame every 0.5 s, read left to right, top to bottom, 20 frames (10 s) per sheet."]
    lines += [f"- `sheets/{s.name}`: {n * 10} to {min(total, n * 10 + 10):.0f} s" for n, s in enumerate(sheets)]
    lines += ["", "Larger frames (the time is in the file name):"]
    lines += [f"- `frames/{f.name}`" for f in sorted((out / "frames").glob("*.jpg"))]
    lines += ["", "## Scores", "",
              "Score each category 0 to 10 for the whole video. Replace every `?`. Half points are fine.", "",
              "| Category | Weight | Min | Score | The one thing that would raise it |", "|---|---|---|---|---|"]
    lines += [f"| {name} | {w}% | 6 | ? | |" for name, w in RUBRIC]
    lines += ["", "Hook (0-10 s) score: ?", "Weakest beat score: ?   (which seconds, and why)",
              "End card score: ?", "",
              "## Fix list for the builder", "",
              "Most important first. Each line: the seconds, what is wrong, what to change in plan.json.", "", "1. "]
    (out / "SCORES.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps(checks["pass"], indent=1))
    print(f"review folder -> {out}")
    print("Next: hand that folder and references/reviewer-brief.md to a separate reviewer agent; then score.py.")


if __name__ == "__main__":
    main()
