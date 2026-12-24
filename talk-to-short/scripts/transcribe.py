#!/usr/bin/env python3
"""Step 1. Word timings for every recording, with a local Whisper.

    transcribe.py <work> <recording> [<recording> ...] [--model small] [--language en]
    transcribe.py <work> <recording> --words existing_words.json   (skip Whisper)

Writes <work>/project.json, <work>/transcript/words.json (every word with its
source file and times) and <work>/transcript/words.txt (the same, numbered, for
reading and for choosing what to keep).
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import die, ffmpeg, load, log_step, probe, run, save, threads, work_dir  # noqa: E402


def whisper_words(wav, out_dir, model, language):
    exe = shutil.which("whisper")
    if not exe:
        die("No `whisper` command found. Install the free local one:  pipx install openai-whisper  "
            "(or: pip install openai-whisper). Or pass --words with word timings you already have.")
    cmd = [exe, str(wav), "--model", model, "--word_timestamps", "True", "--output_format", "json",
           "--output_dir", str(out_dir), "--fp16", "False", "--threads", str(threads()),
           "--condition_on_previous_text", "False", "--verbose", "False"]
    if language:
        cmd += ["--language", language]
    run(cmd, capture=True)
    data = load(Path(out_dir) / (Path(wav).stem + ".json"))
    words = []
    for seg in data.get("segments", []):
        for w in seg.get("words", []):
            text = w.get("word", "").strip()
            if text:
                words.append({"w": text, "s": round(float(w["start"]), 3), "e": round(float(w["end"]), 3)})
    return words, data.get("language", language or "")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("recordings", nargs="+")
    ap.add_argument("--model", default="small", help="Whisper model: small (default), base (faster), medium (slower, better)")
    ap.add_argument("--language", default="", help="spoken language code, e.g. en, es (default: detect)")
    ap.add_argument("--words", default="", help="JSON with word timings to use instead of running Whisper")
    a = ap.parse_args()
    work = work_dir(a.work)
    log_step(work, "transcribe", model=a.model)

    sources = []
    for r in a.recordings:
        p = Path(r).expanduser().resolve()
        if not p.exists():
            die(f"recording not found: {p}")
        info = probe(p)
        if not info["width"] or not info["has_audio"]:
            die(f"{p.name}: needs both picture and sound (found width={info['width']}, audio={info['has_audio']})")
        sources.append({"path": str(p), **info})
        if info["hdr"]:
            print(f"WARNING: {p.name} is HDR. Colours may look flat after conversion; "
                  "if they do, export an SDR copy from your phone or editor and start again.")

    all_words, lang = [], a.language
    tdir = work / "transcript"
    for si, src in enumerate(sources):
        if a.words:
            raw = load(a.words)
            raw = raw.get("words", raw) if isinstance(raw, dict) else raw
            words = [{"w": str(w.get("w") or w.get("word")).strip(),
                      "s": float(w.get("s", w.get("start"))), "e": float(w.get("e", w.get("end")))}
                     for w in raw if int(w.get("src", 0)) == si]
        else:
            wav = work / "audio" / f"src{si}_16k.wav"
            wav.parent.mkdir(parents=True, exist_ok=True)
            ffmpeg(["-i", src["path"], "-vn", "-ac", "1", "-ar", "16000", wav])
            words, lang = whisper_words(wav, tdir / "raw", a.model, lang)
        for w in words:
            all_words.append({"i": len(all_words), "src": si, **w})
        print(f"{Path(src['path']).name}: {len(words)} words, {src['width']}x{src['height']}, {src['duration']:.1f} s")

    if not all_words:
        die("No words found. Is there speech in the recording?")
    save(work / "project.json", {"sources": sources, "language": lang, "model": a.model})
    save(tdir / "words.json", all_words)

    # readable listing: one line per phrase, word numbers at the line start, pauses marked
    lines, cur, prev = [], [], None
    for w in all_words:
        gap = (w["s"] - prev["e"]) if prev and prev["src"] == w["src"] else 0
        new_src = prev is not None and prev["src"] != w["src"]
        if cur and (new_src or gap >= 0.6 or prev["w"][-1:] in ".?!" or len(cur) >= 14):
            lines.append((cur, gap if not new_src else None, new_src))
            cur = []
        cur.append(w)
        prev = w
    lines.append((cur, None, False))
    out = ["# Words, numbered. Keep ranges go in cut.json as [first, last] word numbers.",
           f"# source 0: {Path(sources[0]['path']).name}"]
    for cur, gap, new_src in lines:
        a0, b0 = cur[0], cur[-1]
        out.append(f"[{a0['i']:>4}-{b0['i']:<4}] {a0['s']:7.2f}-{b0['e']:7.2f}  " + " ".join(w["w"] for w in cur))
        if gap is not None and gap >= 0.6:
            out.append(f"            ... pause {gap:.1f} s")
        if new_src:
            nxt = cur[-1]["src"] + 1
            if nxt < len(sources):
                out.append(f"# source {nxt}: {Path(sources[nxt]['path']).name}")
    (tdir / "words.txt").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"{len(all_words)} words -> {tdir / 'words.txt'}")


if __name__ == "__main__":
    main()
