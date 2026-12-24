#!/usr/bin/env python3
"""Step 4. Apply the cut and the framing: two face videos and the voice.

    cut.py <work> [--max-gap 0.45] [--no-grade]

When <work>/plan.json sets "look" (clean, natural), that colour correction is applied
to both speaker videos here. Change "look", then run this again with the same flags.

Reads <work>/cut.json     {"keeps": [[first_word, last_word], ...]}  in playing order
      <work>/framing.json (from frame.py)
Writes <work>/cut/face_full.mp4   1080x1920, the speaker full frame
       <work>/cut/face_stack.mp4  1080x880, the speaker for under a screen
       <work>/cut/voice.wav       48 kHz stereo
       <work>/cut/words.json and words.txt   every kept word on the new timeline

Inside each keep range, pauses longer than --max-gap are shortened to it.
Each piece is cut by its own small ffmpeg run, so memory stays flat whatever
the length or resolution of the recording.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import FPS, H, LOOKS, STACK_H, W, die, ffmpeg, load, log_step, need, save, threads, work_dir  # noqa: E402

PAD_IN, PAD_OUT = 0.10, 0.16     # air kept before the first and after the last word of a piece


def build_pieces(words, keeps, max_gap):
    """Split keep ranges at long pauses. Returns [{src, s, e, words:[...]}] in playing order."""
    by_i = {w["i"]: w for w in words}
    pieces = []
    for k, (a, b) in enumerate(keeps):
        if a not in by_i or b not in by_i or b < a:
            die(f"cut.json keep {k}: [{a}, {b}] is not a valid word range (0..{len(words) - 1})")
        rng = [by_i[i] for i in range(a, b + 1)]
        if len({w["src"] for w in rng}) > 1:
            die(f"cut.json keep {k}: [{a}, {b}] crosses two recordings; split it into one range per recording")
        cur = [rng[0]]
        for w in rng[1:]:
            if w["s"] - cur[-1]["e"] > max_gap + PAD_IN + PAD_OUT:
                pieces.append(cur)
                cur = []
            cur.append(w)
        pieces.append(cur)
    out = []
    for ws in pieces:
        out.append({"src": ws[0]["src"], "s": max(0.0, ws[0]["s"] - PAD_IN), "e": ws[-1]["e"] + PAD_OUT, "words": ws})
    # never let a piece run into the next word that was cut away, or into the next piece
    for p in out:
        later = [w["s"] for w in words if w["src"] == p["src"] and w["s"] >= p["words"][-1]["e"] - 0.01
                 and w["i"] > p["words"][-1]["i"]]
        if later:
            p["e"] = min(p["e"], max(p["words"][-1]["e"] + 0.02, min(later) - 0.02))
        earlier = [w["e"] for w in words if w["src"] == p["src"] and w["i"] < p["words"][0]["i"]]
        if earlier:
            p["s"] = max(p["s"], min(p["words"][0]["s"], max(earlier) + 0.02))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--max-gap", type=float, default=0.45, help="longest pause kept inside a range, seconds")
    ap.add_argument("--no-grade", action="store_true", help="skip the light contrast and colour lift")
    a = ap.parse_args()
    work = work_dir(a.work)
    log_step(work, "cut")
    project = load(work / "project.json")
    words = load(work / "transcript" / "words.json")
    cut = load(work / "cut.json")
    framing = load(work / "framing.json")
    keeps = cut.get("keeps") or die("cut.json has no keeps")
    pieces = build_pieces(words, keeps, a.max_gap)

    cdir = work / "cut"
    pdir = cdir / "pieces"
    pdir.mkdir(parents=True, exist_ok=True)
    for old in pdir.glob("*"):
        old.unlink()
    grade = "" if a.no_grade else ",eq=contrast=1.04:saturation=1.07"
    # the look the person chose for their own picture (plan.json "look"); their screens are never touched
    look = "as-shot"
    if (work / "plan.json").exists():
        look = load(work / "plan.json").get("look", "as-shot")
    if look not in LOOKS:
        die(f"plan.json: look must be one of {', '.join(LOOKS)} (got {look!r})")
    if LOOKS[look]:
        import subprocess
        have = subprocess.run([need("ffmpeg"), "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        lacking = [f for f in ("colorbalance", "huesaturation") if f" {f} " not in have]
        if lacking:
            die(f"look \"{look}\" needs the ffmpeg filter(s) {', '.join(lacking)} (ffmpeg 5.1 or newer). "
                f"Update ffmpeg, or set \"look\": \"as-shot\" in plan.json")
        grade += "," + LOOKS[look]
    t, new_words, lists = 0.0, [], {"full": [], "stack": [], "wav": []}
    for n, p in enumerate(pieces):
        src = project["sources"][p["src"]]
        fr = framing["sources"][str(p["src"])] if "sources" in framing else framing
        frames = max(2, round((p["e"] - p["s"]) * FPS))
        dur = frames / FPS
        f, s = fr["full"], fr["stack"]
        vf = (f"[0:v]fps={FPS},split=2[a][b];"
              f"[a]crop={f['w']}:{f['h']}:{f['x']}:{f['y']},scale={W}:{H}:flags=lanczos,setsar=1{grade},format=yuv420p[full];"
              f"[b]crop={s['w']}:{s['h']}:{s['x']}:{s['y']},scale={W}:{STACK_H}:flags=lanczos,setsar=1{grade},format=yuv420p[stack];"
              f"[0:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{dur:.4f},"
              f"afade=t=in:d=0.012,afade=t=out:st={max(0, dur - 0.02):.4f}:d=0.02[au]")
        enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "15", "-g", str(FPS), "-threads", str(threads()),
               "-frames:v", str(frames)]
        full, stack, wav = pdir / f"full_{n:03d}.mp4", pdir / f"stack_{n:03d}.mp4", pdir / f"voice_{n:03d}.wav"
        ffmpeg(["-ss", f"{p['s']:.3f}", "-t", f"{dur + 0.5:.3f}", "-i", src["path"], "-filter_complex", vf,
                "-map", "[full]", *enc, full, "-map", "[stack]", *enc, stack,
                "-map", "[au]", "-c:a", "pcm_s24le", wav])
        for key, path in (("full", full), ("stack", stack), ("wav", wav)):
            lists[key].append(f"file '{path.name}'")
        for w in p["words"]:
            new_words.append({"k": len(new_words), "w": w["w"],
                              "s": round(max(0.0, t + w["s"] - p["s"]), 3),
                              "e": round(min(t + dur, t + w["e"] - p["s"]), 3), "piece": n, "i": w["i"]})
        p["at"], p["dur"] = round(t, 4), round(dur, 4)
        t += dur
        print(f"piece {n + 1}/{len(pieces)}: {dur:5.2f} s  \"{' '.join(w['w'] for w in p['words'][:6])} ...\"")

    for key, name in (("full", "face_full.mp4"), ("stack", "face_stack.mp4"), ("wav", "voice.wav")):
        lst = pdir / f"{key}.txt"
        lst.write_text("\n".join(lists[key]) + "\n", encoding="utf-8")
        ffmpeg(["-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", cdir / name])
    for old in pdir.glob("*"):
        old.unlink()
    pdir.rmdir()

    old_words = load(cdir / "words.json", default=None) if (cdir / "words.json").exists() else None
    save(cdir / "words.json", new_words)
    save(cdir / "settings.json", {"look": look, "max_gap": a.max_gap, "no_grade": a.no_grade})
    if old_words:          # a second cut: say where every kept word moved, so plan.json times can be moved with it
        new_at = {w["i"]: w for w in new_words}
        rows = ["# After changing cut.json: old time -> new time of each word. Move every time in plan.json the same way.",
                "# 'cut' = that word is no longer in the video."]
        moved = False
        for w in old_words:
            nw = new_at.get(w["i"])
            moved = moved or nw is None or abs(nw["s"] - w["s"]) > 0.02
            rows.append(f"{w['s']:8.2f} -> {('%8.2f' % nw['s']) if nw else '     cut'}  {w['w']}")
        if moved:
            (cdir / "retime.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
            print(f"times moved: {cdir / 'retime.txt'} lists old -> new for every word; move the plan.json times with it")
    save(cdir / "pieces.json", [{k: v for k, v in p.items() if k != "words"} |
                                 {"first": p["words"][0]["i"], "last": p["words"][-1]["i"]} for p in pieces])
    lines = ["# Kept words on the new timeline: seconds, then the words that start there.",
             f"# total {t:.2f} s, {len(new_words)} words, {len(pieces)} pieces. JOIN = a cut between two pieces."]
    cur, last_piece = [], 0
    for w in new_words:
        if cur and (w["piece"] != last_piece or len(cur) >= 8 or cur[-1]["w"][-1:] in ".?!,"):
            lines.append(f"{cur[0]['s']:6.2f}  " + " ".join(f"{x['w']}" for x in cur))
            if w["piece"] != last_piece:
                lines.append(f"{w['s']:6.2f}  -- JOIN --")
            cur = []
        cur.append(w)
        last_piece = w["piece"]
    if cur:
        lines.append(f"{cur[0]['s']:6.2f}  " + " ".join(x["w"] for x in cur))
    lines.append(f"{t:6.2f}  -- END OF VOICE --")
    (cdir / "words.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    src_total = sum(s["duration"] for s in project["sources"])
    print(f"cut: {src_total:.1f} s of recording -> {t:.2f} s in {len(pieces)} pieces. Timeline: {cdir / 'words.txt'}"
          + (f"  (speaker look: {look})" if look != "as-shot" else ""))


if __name__ == "__main__":
    main()
