#!/usr/bin/env python3
"""Step 7 (inside build.py --stills-only). Does the speaker's picture carry a strong warm cast?

    look.py <work> [--always]

Measures the saturation of the speaker's skin on one frame of <work>/cut/face_full.mp4.
Over 0.55 (phone and webcam footage under warm lamps often is), or with --always, it
writes one still per look into <work>/out/stills/: look_as-shot.png, look_clean.png,
look_natural.png, for the person to pick from. The pick goes in plan.json as "look";
cut.py applies it. Only measures a cut made as shot: a look already applied is left alone.
"""
import colorsys
import statistics
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import H, LOOKS, W, die, ffmpeg, load, need, probe, work_dir  # noqa: E402

CAST = 0.55


def skin_saturation(video, at, box):
    """Median saturation of skin-coloured pixels inside box (x, y, w, h), or None when none are found."""
    x, y, w, h = box
    res = subprocess.run([need("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin", "-ss", f"{at:.2f}", "-i", str(video),
                          "-frames:v", "1", "-vf", f"crop={w}:{h}:{x}:{y},scale=48:48:flags=area,format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True)
    px = res.stdout
    if res.returncode != 0 or len(px) < 48 * 48 * 3:
        return None
    sats = []
    for i in range(0, 48 * 48 * 3, 3):
        hh, s, v = colorsys.rgb_to_hsv(px[i] / 255, px[i + 1] / 255, px[i + 2] / 255)
        if v > 0.2 and s > 0.1 and (hh <= 50 / 360 or hh >= 340 / 360):      # red to orange-yellow: skin under any light
            sats.append(s)
    return statistics.median(sats) if len(sats) >= 200 else None


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 1:
        die("usage: look.py <work> [--always]")
    work = work_dir(args[0])
    video = work / "cut" / "face_full.mp4"
    if not video.exists():
        die(f"missing file: {video} (run cut.py first)")
    applied = load(work / "cut" / "settings.json", default={"look": "as-shot"}).get("look", "as-shot")
    if applied != "as-shot":
        print(f"look: the speaker videos already carry the look \"{applied}\"; nothing measured")
        return
    # where the face sits in the full-frame crop, from frame.py's numbers; without them, the usual seat
    box = (W // 2 - 130, int(H * 0.30), 260, 300)
    try:
        project, framing = load(work / "project.json"), load(work / "framing.json")
        fr = framing["sources"]["0"] if "sources" in framing else framing
        src = project["sources"][0]
        face, full = fr["face"], fr["full"]
        k = W / full["w"]
        fx, fy, fw = (face["cx"] * src["width"] - full["x"]) * k, (face["cy"] * src["height"] - full["y"]) * k, face["w"] * src["width"] * k
        bw, bh = int(fw * 0.56) // 2 * 2, int(fw * 0.70) // 2 * 2
        bx, by = int(max(0, min(W - bw, fx - bw / 2))), int(max(0, min(H - bh, fy - bh * 0.55)))
        if bw >= 40 and bh >= 40:
            box = (bx, by, bw, bh)
    except (KeyError, TypeError, ValueError, SystemExit):
        pass
    dur = probe(video)["duration"]
    at = min(2.0, dur / 2)
    sat = skin_saturation(video, at, box)
    if sat is None:
        print("look: no skin found to measure; the picture stays as shot (\"look\" in plan.json can still be set)")
        if "--always" not in sys.argv:
            return
    else:
        print(f"look: skin saturation {sat:.2f} ({'a strong warm cast' if sat > CAST else 'no strong cast'}; over {CAST} is strong)")
    if (sat or 0) <= CAST and "--always" not in sys.argv:
        return
    sdir = work / "out" / "stills"
    sdir.mkdir(parents=True, exist_ok=True)
    for name, chain in LOOKS.items():
        ffmpeg(["-ss", f"{at:.2f}", "-i", video, "-frames:v", "1", "-vf", (chain + "," if chain else "") + "scale=540:960",
                sdir / f"look_{name}.png"])
    print(f"NOTE: one still per look in {sdir}: look_as-shot.png, look_clean.png, look_natural.png. Look at them, show them to "
          f"the person at the checkpoint and let them pick. Their pick goes in plan.json as \"look\"; then run cut.py again and "
          f"build. \"natural\" removes red: on a face that is not red it turns grey-green, so never set it unasked. "
          f"Blown-out highlights stay blown out under any look.")


if __name__ == "__main__":
    main()
