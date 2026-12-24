#!/usr/bin/env python3
"""Shared helpers for the talk-to-short scripts. Standard library only."""
import atexit
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

W, H, FPS = 1080, 1920, 30
SEAM = 1040                      # STACK layout: screen on top (0..SEAM), face below (SEAM..H)
STACK_H = H - SEAM               # 880
_T0 = time.time()

# plan.json "music_level": how loud the music sits against the voice, in LU (sound.py mix --bed-db)
MUSIC_DB = {"quiet": -12.0, "normal": -7.0, "loud": -4.0}

# plan.json "look": a colour correction for the speaker's picture only (cut.py), never for their screens.
# clean = takes a warm cast off; natural = a stronger correction for red-orange skin under warm lamps.
LOOKS = {
    "as-shot": "",
    "clean": "colorbalance=rs=-0.07:rm=-0.05:bs=0.04:bm=0.03,huesaturation=colors=r+y:saturation=-0.28,eq=gamma=1.06",
    "natural": ("colorbalance=rs=-0.09:rm=-0.08:bs=0.05:bm=0.05,huesaturation=colors=r:hue=7:saturation=-0.42,"
                "huesaturation=colors=y:saturation=-0.25,eq=gamma=1.16:contrast=1.06"),
}


def die(msg, code=1):
    print(f"ERROR: {msg}", file=sys.stderr)
    sys.exit(code)


def need(binary):
    path = shutil.which(binary)
    if not path:
        die(f"`{binary}` is not installed or not on PATH. Run doctor.py for the fix.")
    return path


def threads():
    """Worker threads for ffmpeg and Whisper. TALK_TO_SHORT_THREADS overrides."""
    env = os.environ.get("TALK_TO_SHORT_THREADS")
    if env and env.isdigit():
        return max(1, int(env))
    return max(2, min(8, (os.cpu_count() or 4) // 2))


def run(cmd, check=True, capture=False):
    """Run a command quietly. Returns CompletedProcess."""
    cmd = [str(c) for c in cmd]
    res = subprocess.run(cmd, stdout=subprocess.PIPE if capture else None,
                         stderr=subprocess.PIPE, text=True)
    if check and res.returncode != 0:
        tail = "\n".join((res.stderr or "").strip().splitlines()[-12:])
        die(f"command failed ({res.returncode}): {' '.join(cmd[:6])} ...\n{tail}")
    return res


def ffmpeg(args, **kw):
    return run([need("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin", "-y", *args], **kw)


_PASS = None


def passthrough():
    """The option that keeps frames exactly as the filter gives them: -fps_mode on ffmpeg 5.1 and later, -vsync before."""
    global _PASS
    if _PASS is None:
        res = subprocess.run([need("ffmpeg"), "-hide_banner", "-h", "long"], capture_output=True, text=True)
        _PASS = ["-fps_mode", "passthrough"] if "-fps_mode" in (res.stdout or "") else ["-vsync", "0"]
    return list(_PASS)


def probe(path):
    """Video facts with rotation applied: width, height, fps, duration, has_audio, hdr."""
    res = run([need("ffprobe"), "-v", "error", "-print_format", "json", "-show_format",
               "-show_streams", str(path)], capture=True)
    data = json.loads(res.stdout or "{}")
    out = {"duration": float(data.get("format", {}).get("duration", 0) or 0),
           "has_audio": False, "width": 0, "height": 0, "fps": 0.0, "hdr": False}
    for s in data.get("streams", []):
        if s.get("codec_type") == "audio":
            out["has_audio"] = True
        if s.get("codec_type") == "video" and not out["width"]:
            w, h = int(s.get("width", 0)), int(s.get("height", 0))
            rot = 0
            for sd in s.get("side_data_list", []) or []:
                if "rotation" in sd:
                    rot = int(float(sd["rotation"]))
            rot = int(s.get("tags", {}).get("rotate", rot) or rot)
            if abs(rot) % 180 == 90:
                w, h = h, w
            num, _, den = (s.get("avg_frame_rate") or s.get("r_frame_rate") or "30/1").partition("/")
            out.update(width=w, height=h, fps=float(num) / float(den or 1) if float(den or 1) else 30.0)
            out["hdr"] = s.get("color_transfer") in ("arib-std-b67", "smpte2084")
            if not out["duration"]:
                out["duration"] = float(s.get("duration", 0) or 0)
    return out


def load(path, default=None):
    p = Path(path)
    if not p.exists():
        if default is not None:
            return default
        die(f"missing file: {p}")
    return json.loads(p.read_text(encoding="utf-8"))


def save(path, obj):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
    return p


def work_dir(arg):
    p = Path(arg).expanduser().resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


def peak_child_mb():
    """Largest resident size of any finished child process, in MB (0 where unsupported)."""
    try:
        import resource
        v = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        return round(v / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)
    except Exception:
        return 0.0


def peak_self_mb():
    try:
        import resource
        v = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(v / (1024 * 1024 if sys.platform == "darwin" else 1024), 1)
    except Exception:
        return 0.0


def log_step(work, step, **extra):
    """Append wall time and peak memory of this step to <work>/log/steps.jsonl at exit."""
    def _write():
        rec = {"step": step, "seconds": round(time.time() - _T0, 1),
               "peak_child_mb": peak_child_mb(), "peak_self_mb": peak_self_mb(),
               "threads": threads(), "at": time.strftime("%Y-%m-%d %H:%M:%S"), **extra}
        try:
            p = Path(work) / "log" / "steps.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            print(f"[{step}] {rec['seconds']} s, peak memory {max(rec['peak_child_mb'], rec['peak_self_mb'])} MB")
        except Exception:
            pass
    atexit.register(_write)


def hex_rgb(h):
    h = h.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def luminance(h):
    def lin(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in hex_rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)
