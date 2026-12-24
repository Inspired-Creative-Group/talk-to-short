#!/usr/bin/env python3
"""Optional, after Step 5. Making-of visuals: short clips that show how THIS video was made.

    makingof.py <work>

Only for a video in which the person talks about how the video itself was made (the
cut, the captions, the screens). Every number and picture comes from this working
folder: nothing is invented. Writes clips (1080x1040, 30 fps, the person's colours)
into <work>/material/makingof/ and adds them to the catalog as clips (kind `video`,
marked `made: making-of`):

    mcut       recording length -> kept length, the kept part marked on the recording, closing to the cut
    mcaptions  one caption with the real start time of each word, and how many words were timed
    mtakes     the last starts of the opening line, the dropped ones struck, the kept one marked
               (only when that line was started 3 times or more)
    mpoint     the sound around the first kept word, with the place the cut comes in
    mscreens   the video's own screens, fanned out            (needs <work>/out/stills: a first --stills-only build)
    mlayout    the speaker alone, an arrow, the speaker under a screen   (needs the stills too)

Use one as a beat, or as the picture of a points line ("shot": "mcut"). Run it again
after gather.py (which starts the catalog over) and after the first stills build.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cards import Stage, caption_chunks, caption_tokens, esc  # noqa: E402
from check_plan import brand_of  # noqa: E402
from common import FPS, SEAM, W, die, ffmpeg, load, log_step, need, save, work_dir  # noqa: E402

BUILD, HOLD = 2.0, 8.0          # seconds of movement, then the last frame holds (a clip loops if its beat is longer)

CSS = """<style>
.mk{position:absolute;inset:0;font-family:Display,sans-serif;font-weight:700;color:#fff}
.mk .abs{position:absolute}.mk .m{color:var(--muted)}.mk .r{color:var(--accent-text)}
.mk .s{font:600 34px Body;letter-spacing:.06em;color:var(--muted);text-transform:uppercase;white-space:nowrap}
.mk .row{left:60px;width:960px;height:100px;border-radius:14px;display:flex;align-items:center;padding:0 30px;gap:28px;font-size:40px;box-sizing:border-box}
.mk .row .n{width:230px;white-space:nowrap}.mk .row .t{font:600 30px Body;width:110px}
.mk .row .l{font-weight:500;white-space:nowrap;font-size:36px;position:relative;overflow:hidden;text-overflow:ellipsis;max-width:420px}
.mk img.card{border-radius:18px;border:3px solid #fff;box-shadow:0 18px 40px rgba(0,0,0,.6)}
</style>"""

# window.at(t): every element with data-in arrives at that second, the way its data-fx says
AT_JS = """window.at = (t) => {
  const ease = x => 1 - Math.pow(1 - Math.min(1, Math.max(0, x)), 3);
  document.querySelectorAll('[data-in]').forEach(e => {
    const d = +(e.dataset.d || 0.22), p = ease((t - (+e.dataset.in)) / d), fx = e.dataset.fx || 'up', base = e.dataset.tf || '';
    if (fx == 'up') { e.style.opacity = p; e.style.transform = base + ` translateY(${(1 - p) * 40}px)`; }
    else if (fx == 'pop') { e.style.opacity = Math.min(1, p * 2); e.style.transform = base + ` scale(${0.6 + 0.4 * p + 0.12 * Math.sin(p * Math.PI)})`; }
    else if (fx == 'fade') { e.style.opacity = p; }
    else if (fx == 'grow') { e.style.transform = `scaleX(${p})`; e.style.transformOrigin = e.dataset.o || 'left'; }
    else if (fx == 'rise') { e.style.transform = `scaleY(${p})`; e.style.transformOrigin = 'top'; }
    else if (fx == 'fly') { e.style.opacity = Math.min(1, p * 3); e.style.transform = `translate(${(1 - p) * 500}px,${(1 - p) * 120}px) ` + base; }
  });
  return new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));
}"""


def mmss(s):
    s = int(round(s))
    return "%d:%02d" % (s // 60, s % 60)


def low(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def facts(work):
    """Everything the visuals show, measured from the working folder."""
    project = load(work / "project.json")
    words = load(work / "transcript" / "words.json")
    cutw = load(work / "cut" / "words.json")
    pieces = load(work / "cut" / "pieces.json")
    keeps = load(work / "cut.json")["keeps"]
    durs = [s["duration"] for s in project["sources"]]
    offs = [sum(durs[:k]) for k in range(len(durs))]
    by_i = {w["i"]: w for w in words}
    first = by_i[keeps[0][0]]
    # the opening line: the first words of the first kept range; a "start" is every time the recording says them
    opening = [by_i[i] for i in range(keeps[0][0], min(keeps[0][1], keeps[0][0] + 4) + 1) if i in by_i]
    seq = [low(w["w"]) for w in opening]
    lows = [low(w["w"]) for w in words]
    starts = [words[k] for k in range(len(words) - len(seq) + 1)
              if len(seq) >= 3 and lows[k:k + len(seq)] == seq and len({w["src"] for w in words[k:k + len(seq)]}) == 1]
    return {"sources": project["sources"], "recorded": sum(durs), "offs": offs, "kept": sum(p["dur"] for p in pieces),
            "pieces": pieces, "first": first, "starts": starts, "line": " ".join(w["w"] for w in opening).strip(" ,.;:"),
            "cut_words": cutw, "n_words": len(cutw)}


# ---------------------------------------------------------------- the six visuals (content sits between y 120 and 840)
def v_cut(f):
    total, bar = f["recorded"], 960
    pos = lambda p: (f["offs"][p["src"]] + p["s"]) / total * bar  # noqa: E731
    spans = [(pos(p), max(4.0, (p["e"] - p["s"]) / total * bar)) for p in f["pieces"]]
    lo, hi = min(x for x, _ in spans), max(x + w for x, w in spans)
    n = len(f["starts"])
    ticks = "".join(f'<div class="abs" data-in="{0.02 + k * 0.011:.3f}" data-fx="fade" data-d="0.06" style="left:{(f["offs"][s["src"]] + s["s"]) / total * bar:.1f}px;'
                    f'top:-14px;width:3px;height:14px;background:#8a8e99"></div>' for k, s in enumerate(f["starts"])) if n >= 3 else ""
    kept = "".join(f'<div class="abs" data-in="0.36" data-fx="pop" data-d="0.18" style="left:{x:.1f}px;width:{w:.1f}px;height:74px;background:var(--accent);border-radius:6px"></div>'
                   for x, w in spans)
    note = (f"<div class='abs s' data-in='0.2' data-fx='fade' style='left:60px;top:420px'>{n} starts of the opening line &nbsp;·&nbsp; 1 kept</div>" if n >= 3 else
            f"<div class='abs s' data-in='0.2' data-fx='fade' style='left:60px;top:420px'>{len(f['pieces'])} piece{'s' if len(f['pieces']) != 1 else ''} kept</div>")
    return f"""<div class='abs' data-in='0' style='left:60px;top:130px;font-size:158px;line-height:1;letter-spacing:-.02em;white-space:nowrap'><span class='m'>{mmss(total)}</span> <span class='r' data-in='0.38' data-fx='fade' style='font-size:100px'>→</span> <span data-in='0.45' data-fx='pop' style='display:inline-block'>{mmss(f['kept'])}</span></div>
<div class='abs s' data-in='0.05' style='left:60px;top:306px'>recorded</div><div class='abs s' data-in='0.5' style='left:650px;top:306px;color:#fff'>kept</div>{note}
<div class='abs' data-in='0' data-fx='grow' data-d='0.3' style='left:60px;top:500px;width:960px;height:74px;background:#2a2c34;border-radius:10px'></div>
<div class='abs' style='left:60px;top:500px;width:960px;height:74px'>{ticks}{kept}</div>
<svg class='abs' data-in='0.46' data-fx='fade' style='left:60px;top:574px' width='960' height='110'><polygon points='{lo:.1f},0 {hi:.1f},0 960,110 0,110' fill='var(--accent)' opacity='.22'/></svg>
<div class='abs' data-in='0.48' data-fx='grow' data-o='right' data-d='0.3' style='left:60px;top:684px;width:960px;height:96px;background:var(--accent);color:var(--ink-on-accent);border-radius:10px'></div>
<div class='abs' data-in='0.62' data-fx='fade' style='left:88px;top:684px;font-size:44px;line-height:96px;color:var(--ink-on-accent)'>THE CUT &nbsp;{mmss(f['kept'])}</div>""", \
        f"{mmss(total)} recorded, {mmss(f['kept'])} kept" + (f", {n} starts of the opening line" if n >= 3 else "")


def v_captions(f, fix):
    chunks = caption_chunks(caption_tokens(f["cut_words"], fix))
    said = [c for c in chunks if any(re.match(r"CAPTION|SUBTITLE", x["d"]) for x in c)]
    pick = (said or [c for c in chunks if len(c) >= 2 and c[0]["s"] > 1.5] or chunks)[0]
    hot = next((k for k, x in enumerate(pick) if re.match(r"CAPTION|SUBTITLE", x["d"])), len(pick) - 1)
    cells = "".join(
        f"<div data-in='{k * 0.12:.2f}' data-fx='{'pop' if k == hot else 'up'}' data-d='0.2' style='text-align:center'>"
        f"<div style='font-size:1em;line-height:1.1;{'background:var(--accent);color:var(--ink-on-accent);padding:0 .2em;border-radius:.15em' if k == hot else ''}'>{esc(x['d'])}</div>"
        f"<div class='s' style='font-size:32px;margin-top:20px'>{x['s']:.2f} s</div></div>" for k, x in enumerate(pick))
    return f"""<div class='abs' style='left:60px;top:250px;width:960px;display:flex;gap:36px;align-items:flex-end;font-size:150px;white-space:nowrap' data-fit='960,400,60'>{cells}</div>
<div class='abs' data-in='0.4' data-fx='grow' data-d='0.25' style='left:60px;top:560px;width:960px;height:4px;background:#3a3d47'></div>
<div class='abs s' data-in='0.46' style='left:60px;top:610px;font-size:44px'>every word timed &nbsp;·&nbsp; <span style='color:#fff'>{f['n_words']} words</span></div>""", \
        f"caption \"{' '.join(x['d'] for x in pick)}\" with its word times; {f['n_words']} words timed"


def v_takes(f):
    starts = f["starts"]
    if len(starts) < 3:
        return None
    kept_k = max((k for k, s in enumerate(starts) if s["i"] == f["first"]["i"]), default=None)
    if kept_k is None:
        return None
    shown = list(range(max(0, kept_k - 4), kept_k + 1))
    rows = ""
    for j, k in enumerate(shown):
        s, y, tin = starts[k], 150 + j * 128, j * 0.09
        clock = mmss(f["offs"][s["src"]] + s["s"])
        cells = f"<span class='n'>START {k + 1}</span><span class='t'>{clock}</span>"
        if k == kept_k:
            rows += (f"<div class='abs row' data-in='{tin}' style='top:{y}px;background:#1d1f26'></div>"
                     f"<div class='abs row' data-in='0.75' data-fx='pop' data-d='0.22' style='top:{y}px;background:var(--accent);color:var(--ink-on-accent)'>"
                     f"{cells}<span class='l'>{esc(f['line'])}</span><span style='margin-left:auto'>KEPT</span></div>")
        else:
            rows += (f"<div class='abs row' data-in='{tin}' style='top:{y}px;background:#1d1f26;color:#8a8e99'>{cells}<span class='l'>{esc(f['line'])}"
                     f"<span class='abs' data-in='{0.42 + j * 0.07:.2f}' data-fx='grow' data-d='0.14' style='left:0;right:0;top:52%;height:4px;background:#8a8e99'></span></span></div>")
    return rows, f"starts {shown[0] + 1} to {kept_k + 1} of \"{f['line']}\" ({len(starts)} in the recording), the last one kept"


def v_point(f):
    first, n = f["first"], 150
    a0, a1 = max(0.0, first["s"] - 2.5), first["s"] + 6.0
    res = subprocess.run([need("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin", "-ss", f"{a0:.3f}", "-t", f"{a1 - a0:.3f}",
                          "-i", f["sources"][first["src"]]["path"], "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True)
    raw = memoryview(res.stdout).cast("h") if res.returncode == 0 and len(res.stdout) >= 2 * n else None
    if raw is None:
        return None
    step = len(raw) // n
    pk = [max(abs(v) for v in raw[k * step:(k + 1) * step]) for k in range(n)]
    top = max(pk) or 1
    bars = ""
    for k, v in enumerate(pk):
        t, h = a0 + (k + .5) * (a1 - a0) / n, max(6, v / top * 300)
        bars += (f'<rect data-in="{k / n * 0.55:.3f}" data-fx="fade" data-d="0.05" x="{60 + k * 6.4:.1f}" y="{200 - h / 2:.1f}" width="4" height="{h:.1f}" rx="2" '
                 f'fill="{"#fff" if t >= first["s"] else "#4a4d57"}"/>')
    cx = 60 + (first["s"] - a0) / (a1 - a0) * n * 6.4
    clock = mmss(f["offs"][first["src"]] + first["s"])
    return f"""<svg class='abs' style='left:0;top:210px' width='1080' height='400'>{bars}</svg>
<div class='abs' data-in='0.3' data-fx='rise' data-d='0.12' style='left:{cx:.1f}px;top:210px;width:6px;height:400px;background:var(--accent)'></div>
<div class='abs' data-in='0.4' data-fx='pop' style='left:{cx + 22:.0f}px;top:160px;background:var(--accent);color:var(--ink-on-accent);border-radius:12px;padding:8px 22px;font-size:40px;white-space:nowrap'>CUT IN &nbsp;{clock}</div>
<div class='abs s' data-in='0.2' data-fx='fade' style='left:60px;top:650px'>cut away</div><div class='abs s' data-in='0.5' data-fx='fade' style='left:{cx + 22:.0f}px;top:650px;color:#fff'>kept</div>""", \
        f"the sound around the first kept word; the cut comes in at {clock} of the recording"


def stills_of(work, tmp):
    """(stills that show a screen over the speaker, one frame of the speaker alone): the video's own pictures."""
    sdir, tl = work / "out" / "stills", load(work / "cards" / "build.json", default={"stack": []})
    stack, full = [], None
    for p in sorted(sdir.glob("still_*.png")) if sdir.is_dir() else []:
        m = re.match(r"still_(\d+\.\d+)s", p.name)
        t = float(m.group(1)) if m else -1
        if any(a <= t < b for a, b in tl.get("stack", [])) and t < tl.get("voice_end", 1e9):
            stack.append(p)
        elif m and full is None and t < tl.get("voice_end", 1e9):
            full = p
    return stack, full


def v_screens(stack):
    if len(stack) < 4:
        return None
    pick = stack[:: max(1, len(stack) // 8)][:8]
    mid = (len(pick) - 1) / 2
    cards = "".join(f"<img src='{p.resolve().as_uri()}' class='abs card' data-in='{k * 0.11:.2f}' data-fx='fly' data-d='0.3' data-tf='rotate({(k - mid) * 3.2:.1f}deg)' "
                    f"style='left:{70 + k * (660 / max(1, len(pick) - 1)):.0f}px;top:{170 + (k % 2) * 40}px;width:280px'>" for k, p in enumerate(pick))
    return cards, f"{len(pick)} of this video's own screens, fanned out"


def v_layout(stack, full):
    if not stack or not full:
        return None
    ph = lambda p, x, lab, tin: (f"<div class='abs' data-in='{tin}' data-d='0.3' style='left:{x}px;top:150px;text-align:center'>"  # noqa: E731
                                 f"<img src='{p.resolve().as_uri()}' style='width:340px;border-radius:26px;border:4px solid #fff;display:block'>"
                                 f"<div class='s' style='margin-top:18px'>{lab}</div></div>")
    return (ph(full, 110, "the speaker", 0) + "<div class='abs r' data-in='0.35' data-fx='pop' style='left:486px;top:380px;font-size:110px'>→</div>"
            + ph(stack[len(stack) // 2], 630, "what they name", 0.5)), "the two layouts of this video: the speaker alone, and under a screen"


# ---------------------------------------------------------------- drawing
def render(stage, body, mp4, poster):
    b = stage.b
    b.eval(f"put({W},{SEAM},{json.dumps(CSS + '<div class=panel></div><div class=mk>' + body + '</div>')})")
    enc = subprocess.Popen([need("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin", "-y", "-f", "image2pipe", "-framerate", str(FPS),
                            "-c:v", "png", "-i", "-", "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", "-r", str(FPS), str(mp4)],
                           stdin=subprocess.PIPE)
    import base64
    png = b""
    for k in range(int(BUILD * FPS)):
        b.eval(f"at({k / FPS:.4f})")
        png = base64.b64decode(b.call("Page.captureScreenshot", {"format": "png", "clip": {"x": 0, "y": 0, "width": W, "height": SEAM, "scale": 1}},
                                      timeout=60)["data"])
        enc.stdin.write(png)
    for _ in range(int((HOLD - BUILD) * FPS)):          # then it holds
        enc.stdin.write(png)
    enc.stdin.close()
    if enc.wait() != 0:
        die(f"could not write {mp4}")
    tmp = mp4.with_suffix(".png")
    tmp.write_bytes(png)
    ffmpeg(["-i", tmp, "-frames:v", "1", "-q:v", "2", "-pix_fmt", "yuvj420p", poster])
    tmp.unlink()


def main():
    if len(sys.argv) != 2:
        die("usage: makingof.py <work>")
    work = work_dir(sys.argv[1])
    log_step(work, "makingof")
    mat = work / "material"
    cat = load(mat / "catalog.json", default=None) if (mat / "catalog.json").exists() else None
    if cat is None:
        die("no material/catalog.json yet: run gather.py first (making-of visuals are added to its catalog)")
    for need_file in ("transcript/words.json", "cut/words.json", "cut/pieces.json", "cut.json", "project.json"):
        if not (work / need_file).exists():
            die(f"missing {need_file}: making-of visuals are drawn from the cut, so run Steps 1 to 4 first")
    plan = load(work / "plan.json", default={}) if (work / "plan.json").exists() else {}
    f = facts(work)
    out = mat / "makingof"
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("m*.*"):
        old.unlink()
    stack, full = stills_of(work, out)
    made = {"mcut": v_cut(f), "mcaptions": v_captions(f, plan.get("fix") or {}), "mtakes": v_takes(f), "mpoint": v_point(f),
            "mscreens": v_screens(stack), "mlayout": v_layout(stack, full)}
    why = {"mtakes": "the opening line was not started 3 times or more", "mpoint": "the recording's sound could not be read",
           "mscreens": "needs stills of this video: run build.py --stills-only first, then this again",
           "mlayout": "needs stills of this video: run build.py --stills-only first, then this again"}
    cat["shots"] = [s for s in cat["shots"] if not s.get("made")]
    cat["skipped"] = [s for s in cat.get("skipped", []) if not s.startswith("making-of ")]
    stage = Stage(out, brand_of(plan, cat))
    try:
        stage.b.eval(AT_JS)
        for sid, got in made.items():
            if not got:
                cat["skipped"].append(f"making-of {sid}: not made ({why[sid]})")
                continue
            body, text = got
            render(stage, body, out / f"{sid}.mp4", out / f"{sid}.jpg")
            cat["shots"].append({"id": sid, "kind": "video", "made": "making-of", "file": f"makingof/{sid}.jpg", "w": W, "h": SEAM, "page_url": "",
                                 "url_label": "", "heading": "making of this video", "text": text, "alt": "", "dur": HOLD,
                                 "src": str((out / f"{sid}.mp4").resolve()), "src_w": W, "src_h": SEAM})
            print(f"{sid}: {text}")
    finally:
        stage.close()
    try:
        from gather import write_catalog
        write_catalog(mat, cat)
    except Exception:  # noqa: BLE001
        save(mat / "catalog.json", cat)
    posters = [out / f"{s['id']}.jpg" for s in cat["shots"] if s.get("made")]
    if posters:
        ins = [x for p in posters for x in ("-i", p)]
        graph = "".join(f"[{k}:v]scale=540:520[s{k}];" for k in range(len(posters))) + "".join(f"[s{k}]" for k in range(len(posters))) + \
            (f"xstack=inputs={len(posters)}:layout=" + "|".join(f"{(k % 3) * 540}_{(k // 3) * 520}" for k in range(len(posters))) + ":fill=black"
             if len(posters) > 1 else "null")
        ffmpeg([*ins, "-filter_complex", graph, "-frames:v", "1", mat / "sheet_makingof.png"])
    print(f"making-of: {len(posters)} clips -> {out}. LOOK at material/sheet_makingof.png (in the order listed above), then use them "
          f"only where the person talks about how this video was made.")
    for s in cat["skipped"]:
        if s.startswith("making-of "):
            print("  " + s)


if __name__ == "__main__":
    main()
