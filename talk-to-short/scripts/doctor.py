#!/usr/bin/env python3
"""Step 0. Is this machine ready? Checks the free tools the skill needs and says how to get a missing one.

    doctor.py            human-readable; exit 0 = ready, 1 = something required is missing
    doctor.py --json
"""
import json
import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

FILTERS = ["overlay", "drawbox", "loop", "tpad", "crop", "scale", "fps", "fade", "trim", "setpts", "eq", "boxblur",
           "tile", "loudnorm", "ebur128", "blackdetect", "freezedetect", "amix", "adelay", "sidechaincompress", "pad"]
FIX = {
    "ffmpeg": {"Darwin": "brew install ffmpeg", "Linux": "sudo apt install ffmpeg   (or your distro's package)",
               "Windows": "winget install Gyan.FFmpeg"},
    "whisper": {"*": "pipx install openai-whisper     (or: python3 -m pip install --user openai-whisper)"},
    "browser": {"*": "install Chrome, Edge, Brave or Chromium (any one, all free), or set TALK_TO_SHORT_BROWSER"},
    "python": {"*": "install Python 3.9 or newer from python.org"},
}


def memory_gb():
    try:
        if sys.platform == "darwin":
            return int(subprocess.check_output(["sysctl", "-n", "hw.memsize"]).strip()) / 2 ** 30
        if sys.platform.startswith("linux"):
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal"):
                    return int(line.split()[1]) / 2 ** 20
        if sys.platform == "win32":
            import ctypes

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong)] + \
                           [(n, ctypes.c_ulonglong) for n in ("ullTotalPhys", "ullAvailPhys", "ullTotalPageFile",
                                                               "ullAvailPageFile", "ullTotalVirtual", "ullAvailVirtual", "x")]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return m.ullTotalPhys / 2 ** 30
    except Exception:
        pass
    return 0.0


def main():
    osname = platform.system()
    fix = lambda key: FIX[key].get(osname, FIX[key].get("*", ""))
    rows, ok = [], True

    def row(name, good, detail, how="", required=True):
        nonlocal ok
        rows.append({"check": name, "ok": bool(good), "detail": detail, "fix": "" if good else how, "required": required})
        if required and not good:
            ok = False

    row("python", sys.version_info >= (3, 9), platform.python_version(), fix("python"))
    ff, fp = shutil.which("ffmpeg"), shutil.which("ffprobe")
    row("ffmpeg + ffprobe", ff and fp, ff or "not found", fix("ffmpeg"))
    if ff:
        filters = subprocess.run([ff, "-hide_banner", "-filters"], capture_output=True, text=True).stdout
        have = {line.split()[1] for line in filters.splitlines() if len(line.split()) > 2}
        missing = [f for f in FILTERS if f not in have]
        row("ffmpeg filters", not missing, "all present" if not missing else "missing: " + ", ".join(missing),
            "install a full ffmpeg build (the command above gives one)")
        enc = subprocess.run([ff, "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
        row("H.264 + AAC encoders", "libx264" in enc and " aac " in enc, "libx264, aac" if "libx264" in enc else "libx264 missing",
            "install a full ffmpeg build (the command above gives one)")
    wh = shutil.which("whisper")
    row("local Whisper", wh, wh or "not found", fix("whisper"))
    try:
        from cdp import Browser, find_browser
        exe = find_browser()
        with Browser(400, 300, 1) as b:
            fine = b.eval("1+1") == 2
        row("browser (draws text, captures your site)", fine, exe, fix("browser"))
    except Exception as e:
        row("browser (draws text, captures your site)", False, str(e)[:160], fix("browser"))
    mem = memory_gb()
    row("memory", mem == 0 or mem >= 7.5, f"{mem:.0f} GB" if mem else "unknown",
        "8 GB or more is recommended; close other apps and use --model base in transcribe.py", required=False)
    free = shutil.disk_usage(Path.home()).free / 2 ** 30
    row("free disk", free >= 5, f"{free:.0f} GB free", "free about 5 GB (Whisper's model is 0.5 GB, work files 1 to 2 GB per video)",
        required=False)
    cores = os.cpu_count() or 0
    row("processor", cores >= 4, f"{cores} cores", "it will work, only slower", required=False)

    if "--json" in sys.argv:
        print(json.dumps({"ready": ok, "checks": rows}, indent=1))
    else:
        for r in rows:
            mark = "ok  " if r["ok"] else ("MISSING" if r["required"] else "note")
            print(f"[{mark:7}] {r['check']}: {r['detail']}")
            if r["fix"]:
                print(f"           fix: {r['fix']}")
        print("\nReady." if ok else "\nNot ready: install what is marked MISSING, then run doctor.py again.")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
