#!/usr/bin/env python3
"""Step 7 (inside build.py). Put it all together in one ffmpeg pass.

    render.py <work> [--version v01] [--crf 18] [--preset veryfast] [--stills 0,2.5,10]

Reads <work>/cards/build.json, <work>/cut/face_full.mp4, face_stack.mp4 and
<work>/audio/mix.wav (falls back to the bare voice). Writes
<work>/out/<name>_<version>_1080x1920.mp4 and prints its loudness.
--stills renders only those moments as PNGs into <work>/out/stills/ (seconds,
quick: use it to look before a full render).
"""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import FPS, H, SEAM, W, die, ffmpeg, load, log_step, need, passthrough, run, threads, work_dir  # noqa: E402

SLIDE = 0.24


def between(spans):
    return "+".join(f"between(t,{a:.4f},{b:.4f})" for a, b in spans) or "0"


def build(work, tl, total, audio):
    g = tl["geometry"]
    brand = tl["brand"]
    dark = "0x" + brand["dark"].lstrip("#")
    accent = "0x" + brand["accent"].lstrip("#")
    inputs = ["-i", work / "cut" / "face_full.mp4", "-i", work / "cut" / "face_stack.mp4", "-i", audio,
              "-f", "concat", "-safe", "0", "-i", tl["captions"]]
    n_in = 4
    stack = tl["stack"]
    st = between(stack)
    hold = max(0.0, total - tl["voice_end"]) + 0.5
    fg = [f"[0:v]fps={FPS},setsar=1,tpad=stop_mode=clone:stop_duration={hold:.3f}[base]",
          f"[1:v]fps={FPS},setsar=1[fs]",
          f"[base]drawbox=x=0:y=0:w={W}:h={SEAM}:color={dark}:t=fill:enable='{st}'[bx]",
          f"[bx][fs]overlay=x=0:y={SEAM}:enable='{st}':eof_action=pass[v0]"]
    cur, k = "v0", 0

    def add_image(path):
        nonlocal n_in
        inputs.extend(["-i", path])
        n_in += 1
        return n_in - 1

    def over(src_label, x, y, a, b):
        nonlocal cur, k
        k += 1
        fg.append(f"[{cur}][{src_label}]overlay=x='{x}':y='{y}':enable='between(t,{a:.4f},{b:.4f})':eof_action=pass[v{k}]")
        cur = f"v{k}"

    def clip_chain(i, bw, bh, whole, d, start, top=0, bottom=0):
        """A clip fitted to a bw x bh box: filling it, or (a tall clip) whole like a phone screen on the dark panel."""
        if whole:
            room = bh - top - bottom
            fit = (f"scale=w={bw - 96}:h={room - 16}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                   f"pad=iw+16:ih+16:8:8:color=0x2A2D36,pad={bw}:{bh}:(ow-iw)/2:{top}+({room}-ih)/2:color={dark}")
        else:
            fit = f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh}"
        return (f"[{i}:v]fps={FPS},{fit},setsar=1,format=yuv420p,trim=duration={d:.3f},"
                f"setpts=PTS-STARTPTS+{start:.4f}/TB[p{i}]")

    def slide(enter, at, rest, axis):
        """Position expression: comes in from the top or the side, lands on `rest`."""
        if enter == "top" and axis == "y":
            return f"{rest}-{SEAM}*pow(max(0,1-(t-{at:.4f})/{SLIDE}),3)"
        if enter == "side" and axis == "x":
            return f"{rest}+{W}*pow(max(0,1-(t-{at:.4f})/{SLIDE}),3)"
        return str(rest)

    for it in tl["items"]:
        at, to = it["at"], it.get("vis_to", it["to"])
        dur = to - at + 0.2
        enter = it.get("enter", "top")
        if it["kind"] in ("title", "statement"):
            i = add_image(it["file"])
            fg.append(f"[{i}:v]format=yuv420p,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={dur:.3f},setpts=PTS+{at:.4f}/TB[p{i}]")
            over(f"p{i}", slide(enter, at, 0, "x"), slide(enter, at, 0, "y"), at, to)
        elif it["kind"] in ("ask", "points", "nameplate"):
            states = it["states"]
            for n, s in enumerate(states):
                s_to = states[n + 1]["at"] if n + 1 < len(states) else to
                i = add_image(s["file"])
                d = s_to - s["at"] + 0.2
                fg.append(f"[{i}:v]format=yuv420p,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={d:.3f},setpts=PTS+{s['at']:.4f}/TB[p{i}]")
                over(f"p{i}", slide(enter, at, 0, "x"), slide(enter, at, 0, "y"), s["at"], s_to)
                pic = s.get("pic")
                if pic and pic["mode"] == "video":          # a points line that shows the thing: a clip in the card's body
                    inputs.extend(["-stream_loop", "-1", "-t", f"{d:.3f}", "-i", pic["file"]])
                    j = n_in
                    n_in += 1
                    fg.append(clip_chain(j, pic["w"], pic["h"], pic.get("whole"), d, s["at"], 10, 90))
                    over(f"p{j}", slide(enter, at, pic["x"], "x"), slide(enter, at, pic["y"], "y"), s["at"], s_to)
                elif pic:
                    j = add_image(pic["file"])
                    fg.append(f"[{j}:v]format=yuv420p,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={d:.3f},setpts=PTS+{s['at']:.4f}/TB[p{j}]")
                    over(f"p{j}", slide(enter, at, pic["x"], "x"), slide(enter, at, pic["y"], "y"), s["at"], s_to)
                if s.get("pill"):
                    j = add_image(s["pill"])
                    fg.append(f"[{j}:v]format=rgba,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={d:.3f},setpts=PTS+{s['at']:.4f}/TB[p{j}]")
                    over(f"p{j}", slide(enter, at, 60, "x"), slide(enter, at, g.get("pill_y", SEAM - 150), "y"), s["at"], s_to)
        elif it["kind"] == "shot" and it["mode"] == "page":
            vh, sh = it["view_h"], it["h"]
            travel = sh - vh
            if travel > 8:
                room = max(0.5, (it["to"] - it["at"]) - 1.3)
                speed = min(320.0, travel / room)
                yexpr = f"min({travel},max(0,(t-0.8)*{speed:.2f}))"
            else:
                yexpr = "0"
            i = add_image(it["file"])
            fg.append(f"[{i}:v]format=yuv420p,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={dur:.3f},"
                      f"crop={it['w']}:{vh}:0:'{yexpr}',setpts=PTS+{at:.4f}/TB[p{i}]")
            j = add_image(it["bar"])
            fg.append(f"[{j}:v]format=rgba,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={dur:.3f},setpts=PTS+{at:.4f}/TB[p{j}]")
            dy = max(0, (g.get("view_h", vh) - vh) // 2)      # a short capture sits in the middle of the panel
            over(f"p{i}", slide(enter, at, g["win_x"], "x"), slide(enter, at, g["view_y"] + dy, "y"), at, to)
            over(f"p{j}", slide(enter, at, g["win_x"], "x"), slide(enter, at, g["win_y"] + dy, "y"), at, to)
        elif it["kind"] == "shot" and it["mode"] == "photo":
            drift = it["w"] - W
            i = add_image(it["file"])
            span = max(0.5, it["to"] - it["at"])
            fg.append(f"[{i}:v]format=yuv420p,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={dur:.3f},"
                      f"crop={W}:{SEAM}:'min({drift},t*{drift / span:.2f})':{(it['h'] - SEAM) // 2},setpts=PTS+{at:.4f}/TB[p{i}]")
            over(f"p{i}", slide(enter, at, 0, "x"), slide(enter, at, 0, "y"), at, to)
        elif it["kind"] == "shot" and it["mode"] == "video":
            inputs.extend(["-stream_loop", "-1", "-t", f"{dur:.3f}", "-i", it["file"]])
            i = n_in
            n_in += 1
            fg.append(clip_chain(i, W, SEAM, it.get("whole"), dur, at, 112, 100))
            over(f"p{i}", slide(enter, at, 0, "x"), slide(enter, at, 0, "y"), at, to)

    # the seam: one accent line between screen and speaker
    k += 1
    fg.append(f"[{cur}]drawbox=x=0:y={SEAM - 4}:w={W}:h=8:color={accent}:t=fill:enable='{st}'[v{k}]")
    cur = f"v{k}"

    for lab in tl["labels"]:
        in_stack = any(a - 0.01 <= lab["at"] < b for a, b in stack)
        y = SEAM - 150 if in_stack else 200
        i = add_image(lab["file"])
        d = lab["to"] - lab["at"] + 0.2
        fg.append(f"[{i}:v]format=rgba,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={d:.3f},"
                  f"fade=t=out:st={d - 0.4:.3f}:d=0.2:alpha=1,setpts=PTS+{lab['at']:.4f}/TB[p{i}]")
        over(f"p{i}", f"60-500*pow(max(0,1-(t-{lab['at']:.4f})/0.2),3)", y, lab["at"], lab["to"])

    # captions: one playlist of images, sitting lower when the speaker has the full frame
    k += 1
    fg.append(f"[3:v]fps={FPS},format=rgba[cap]")
    fg.append(f"[{cur}][cap]overlay=x=0:y='if(gt({st},0),{g['cap_y_stack']},{g['cap_y_full']})':"
              f"enable='lt(t,{tl['voice_end']:.4f})':eof_action=pass[v{k}]")
    cur = f"v{k}"

    end = tl["end"]
    i = add_image(end["file"])
    d = end["to"] - end["at"] + 0.5
    fg.append(f"[{i}:v]format=rgba,loop=loop=-1:size=1:start=0,fps={FPS},trim=duration={d:.3f},"
              f"fade=t=in:st=0:d=0.25:alpha=1,setpts=PTS+{end['at']:.4f}/TB[p{i}]")
    over(f"p{i}", 0, 0, end["at"], end["to"] + 1)
    fg.append(f"[{cur}]format=yuv420p[vout]")
    return inputs, ";".join(fg)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--version", default="v01")
    ap.add_argument("--crf", type=int, default=18)
    ap.add_argument("--preset", default="veryfast")
    ap.add_argument("--stills", default="", help="comma-separated seconds: write PNG stills instead of the video")
    a = ap.parse_args()
    work = work_dir(a.work)
    log_step(work, "render-stills" if a.stills else "render", version=a.version)
    tl = load(work / "cards" / "build.json")
    total = tl["total"]
    audio = work / "audio" / "mix.wav"
    if not audio.exists():
        audio = work / "cut" / "voice.wav"
        if not a.stills:
            print("NOTE: no audio/mix.wav yet, using the bare voice (build.py makes the music and effects)")
    inputs, graph = build(work, tl, total, audio)
    out_dir = work / "out"
    out_dir.mkdir(exist_ok=True)

    if a.stills:
        sdir = out_dir / "stills"
        sdir.mkdir(exist_ok=True)
        times = sorted({max(0.0, min(total - 0.04, float(x))) for x in a.stills.split(",") if x.strip()})
        sel = "+".join(f"eq(n,{round(t * FPS)})" for t in times)
        for old in sdir.glob("still_*.png"):
            old.unlink()
        ffmpeg([*inputs, "-filter_complex", graph + f";[vout]select='{sel}',scale=540:960[s]", "-map", "[s]", "-an",
                *passthrough(), "-frames:v", str(len(times)), "-threads", str(threads()), sdir / "still_%02d.png"])
        for n, t in enumerate(times, 1):
            src = sdir / f"still_{n:02d}.png"
            if src.exists():
                src.rename(sdir / f"still_{t:07.2f}s.png")
        print(f"{len(times)} stills -> {sdir}")
        return

    out = out_dir / f"{tl['name']}_{a.version}_1080x1920.mp4"
    ffmpeg([*inputs, "-filter_complex", graph, "-map", "[vout]", "-map", "2:a",
            "-c:v", "libx264", "-preset", a.preset, "-crf", str(a.crf), "-pix_fmt", "yuv420p", "-r", str(FPS),
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-af", f"apad,atrim=0:{total:.3f}",
            "-t", f"{total:.3f}", "-movflags", "+faststart", "-threads", str(threads()), out])
    res = run([need("ffmpeg"), "-hide_banner", "-nostdin", "-i", out, "-map", "0:a", "-af", "ebur128=peak=true",
               "-f", "null", "-"], capture=True, check=False)
    tail = res.stderr[-900:]
    lufs = re.search(r"I:\s+(-?[\d.]+) LUFS", tail)
    peak = re.search(r"Peak:\s+(-?[\d.]+) dBFS", tail)
    print(json.dumps({"file": str(out), "seconds": total, "lufs": float(lufs.group(1)) if lufs else None,
                      "true_peak_db": float(peak.group(1)) if peak else None,
                      "size_mb": round(out.stat().st_size / 1e6, 1)}))


if __name__ == "__main__":
    main()
