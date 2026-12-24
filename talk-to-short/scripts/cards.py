#!/usr/bin/env python3
"""Step 7 (inside build.py). Draw everything the video shows that is not the speaker.

    cards.py <work>

Reads <work>/timeline.json (from check_plan.py). The installed browser draws the
title panel, labels, statement card, name plate, points cards, comment box, end card, browser bars and one
caption image per spoken word; ffmpeg fits each shot to its panel. Writes
<work>/cards/ and <work>/cards/build.json (the recipe render.py follows) and
<work>/cards/events.json (where each sound goes, for sound.py).
"""
import html as H_
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cdp import Browser  # noqa: E402
from common import FPS, H, SEAM, W, die, ffmpeg, load, log_step, probe, save, work_dir  # noqa: E402

FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
WIN_X, WIN_Y, WIN_W, BAR_H = 40, 110, 1000, 80          # the browser window inside the top panel
VIEW_Y = WIN_Y + BAR_H                                   # 190
VIEW_H = SEAM - VIEW_Y                                   # 850
PHOTO_W, PHOTO_H = 1166, 1124                            # photo panel with room for a slow drift
CAP_H = 220
PIC_Y = 220                                              # a points line's picture starts here, under the card's small title
PILL_Y = SEAM - 150                                      # where a picture line's words sit (same seat as a label)
TYPE_START, TYPE_STEP = 0.55, 0.09


def q(t):
    return round(round(t * FPS) / FPS, 4)


def esc(s):
    return H_.escape(str(s), quote=True)


def mark(text, accent):
    """Escape text and wrap the accent phrase in <em>."""
    text = str(text)
    if accent:
        m = re.search(re.escape(accent), text, flags=re.I)
        if m:
            return esc(text[:m.start()]) + "<em>" + esc(m.group(0)) + "</em>" + esc(text[m.end():])
    return esc(text)


def short_url(label, room=54):
    """An address that fits the bar: host, then the last part of the path."""
    label = str(label)
    if len(label) <= room or "/" not in label:
        return label
    host, _, path = label.partition("/")
    tail = [p for p in path.split("/") if p][-1:] or [""]
    out = f"{host}/…/{tail[0]}" if "/" in path.strip("/") else f"{host}/{tail[0]}"
    return out if len(out) <= room else out[:room - 1] + "…"


def stage_html(b):
    f = lambda name: (FONTS / name).resolve().as_uri()
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@font-face{{font-family:Display;font-weight:700;src:url('{f('space-grotesk-latin-700-normal.woff2')}')}}
@font-face{{font-family:Display;font-weight:500;src:url('{f('space-grotesk-latin-500-normal.woff2')}')}}
@font-face{{font-family:Body;font-weight:500;src:url('{f('inter-latin-500-normal.woff2')}')}}
@font-face{{font-family:Body;font-weight:600;src:url('{f('inter-latin-600-normal.woff2')}')}}
@font-face{{font-family:Body;font-weight:700;src:url('{f('inter-latin-700-normal.woff2')}')}}
:root{{--accent:{b['accent']};--ink-on-accent:{b['accent_ink']};--accent-text:{b['accent_text']};
      --state-em:{'#0E0F13' if b['accent_ink'].upper() == '#FFFFFF' else '#FFFFFF'};
      --dark:{b['dark']};--ink:{b['ink']};--muted:{b['muted']}}}
html,body{{margin:0;background:transparent}}
#s{{position:absolute;left:0;top:0;overflow:hidden;font-family:Body,system-ui,sans-serif;color:var(--ink)}}
.panel{{position:absolute;inset:0;background:radial-gradient(120% 90% at 20% 0%,color-mix(in srgb,var(--accent) 22%,var(--dark)) 0%,var(--dark) 62%)}}
.kicker{{position:absolute;left:70px;top:150px;font:700 34px Body;letter-spacing:.16em;text-transform:uppercase;color:var(--muted);
        display:flex;align-items:center;gap:20px}}
.kicker i{{display:block;width:56px;height:10px;border-radius:5px;background:var(--accent)}}
.head{{position:absolute;left:70px;right:70px;top:230px;height:700px;display:flex;align-items:center}}
.head div{{font:700 196px/0.96 Display;letter-spacing:-.02em;text-transform:uppercase;text-wrap:balance;overflow-wrap:anywhere}}
.head em{{font-style:normal;color:var(--accent-text)}}
.state{{position:absolute;inset:0;background:var(--accent);color:var(--ink-on-accent)}}
.state .head em{{color:var(--state-em)}}
.pts{{position:absolute;inset:0;padding:150px 70px 60px;box-sizing:border-box;display:flex;flex-direction:column}}
.pts .kicker{{position:static;margin-bottom:44px}}
.pts ol{{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:.42em}}
.pts .mid{{flex:1;display:flex;flex-direction:column;justify-content:center}}
.pts li{{display:flex;align-items:flex-start;gap:.3em;font:700 1em/1.02 Display;letter-spacing:-.015em;text-transform:uppercase;text-wrap:balance;overflow-wrap:anywhere}}
.pts li b{{flex:none;width:1.5em;height:1.5em;margin-top:.04em;border-radius:.34em;background:var(--accent);color:var(--ink-on-accent);
          display:flex;align-items:center;justify-content:center;font:700 .62em/1 Display}}
.pts li b.dot{{width:.5em;height:.5em;margin-top:.26em;border-radius:50%}}
.pts li.off{{visibility:hidden}} .pts li.old{{color:#C3C7D1}} .pts li.old b{{background:#3A3E4A;color:#C3C7D1}}
.plate{{position:absolute;inset:0;background:var(--accent);color:var(--ink-on-accent)}}
.plate .pk{{position:absolute;left:60px;top:150px;font:600 32px Body;letter-spacing:.2em;text-transform:uppercase;white-space:nowrap}}
.plate .col{{position:absolute;left:54px;top:226px;width:996px;display:flex;flex-direction:column;align-items:flex-start;gap:66px}}
.plate .pn{{width:996px;font:700 212px/.9 Display;letter-spacing:-.03em;text-transform:uppercase}}
.plate .pn div.row{{white-space:nowrap}} .plate .pn span{{display:inline-block}} .plate .pn span.d{{color:var(--state-em)}}
.plate .tags{{display:flex;gap:20px;margin-left:6px;font:700 54px Display;text-transform:uppercase}}
.plate .tags div{{border-radius:16px;padding:14px 34px;white-space:nowrap}}
.plate .t1{{background:var(--ink-on-accent);color:var(--accent)}}
.plate .t2{{background:var(--dark);color:#fff}} .plate .t2 em{{font-style:normal;color:var(--accent-text)}}
.plate .off{{visibility:hidden}}
.pill{{position:absolute;left:0;top:0;white-space:nowrap;font:700 46px Display;text-transform:uppercase;letter-spacing:.02em;
      background:var(--accent);color:var(--ink-on-accent);padding:14px 30px 16px;border-radius:18px;
      box-shadow:0 10px 30px #0008}}
.bar{{position:absolute;inset:0;background:#1B1D24;border-radius:24px 24px 0 0;display:flex;align-items:center;gap:22px;padding:0 26px;box-sizing:border-box}}
.bar u{{display:flex;gap:10px}} .bar u i{{width:16px;height:16px;border-radius:50%;background:#4A4E5A;display:block}}
.bar .url{{flex:1;height:48px;border-radius:24px;background:#0F1116;display:flex;align-items:center;gap:14px;padding:0 24px;
          font:500 28px Body;color:#D6D9E2;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.bar .url span{{display:inline-block}}
.bar .lock{{width:14px;height:12px;border-radius:3px;background:#8A8F9C;position:relative;flex:none}}
.bar .lock:before{{content:"";position:absolute;left:2px;top:-9px;width:6px;height:9px;border:2px solid #8A8F9C;border-bottom:0;border-radius:5px 5px 0 0}}
.ask .say{{position:absolute;left:70px;top:150px;font:700 60px Display;text-transform:uppercase;color:var(--muted);letter-spacing:.04em}}
.ask .kw{{position:absolute;left:70px;top:236px;font:700 170px/1 Display;text-transform:uppercase;letter-spacing:-.01em;
         background:var(--accent);color:var(--ink-on-accent);padding:10px 34px 18px;border-radius:28px;white-space:nowrap}}
.ask .promise{{position:absolute;left:70px;right:70px;top:470px;font:600 44px/1.2 Body;color:var(--ink)}}
.ask .box{{position:absolute;left:60px;right:60px;top:690px;background:#fff;border-radius:34px;padding:30px;color:#14161B;
          box-shadow:0 24px 60px #000a}}
.ask .row{{display:flex;align-items:center;gap:22px}}
.ask .av{{width:84px;height:84px;border-radius:50%;background:var(--accent);color:var(--ink-on-accent);flex:none;
         display:flex;align-items:center;justify-content:center;font:700 40px Display}}
.ask .av.you{{background:#D9DCE3;color:#59606E}}
.ask .in{{flex:1;height:84px;border-radius:42px;background:#EEF0F4;display:flex;align-items:center;padding:0 32px;font:600 42px Body}}
.ask .in span.ph{{color:#8A8F9C;font-weight:500}}
.ask .caret{{width:4px;height:46px;background:#14161B;margin-left:4px}}
.ask .post{{height:84px;padding:0 34px;border-radius:42px;background:#C9CDD6;color:#fff;font:700 38px Body;display:flex;align-items:center}}
.ask .post.on{{background:var(--accent);color:var(--ink-on-accent)}}
.ask .done{{margin-bottom:26px;padding-bottom:26px;border-bottom:2px solid #E4E7EC}}
.ask .done b{{font:700 44px Body}} .ask .done small{{font:500 30px Body;color:#8A8F9C;margin-left:16px}}
.ask .done .ok{{margin-left:auto;font:700 30px Body;color:#1E9E59}}
.end{{position:absolute;inset:0;background:radial-gradient(90% 60% at 50% 30%,color-mix(in srgb,var(--accent) 26%,var(--dark)) 0%,var(--dark) 70%);
     display:flex;flex-direction:column;align-items:center;justify-content:center;gap:56px;padding:300px 80px 470px;box-sizing:border-box;text-align:center}}
.end .chip{{border-radius:36px;padding:44px 56px;box-shadow:0 20px 60px #0009;display:flex;align-items:center;justify-content:center}}
.end .chip img{{display:block;max-width:560px;max-height:240px}}
.end .name{{font:700 96px/1 Display;text-transform:uppercase}}
.end .line{{font:700 92px/1.04 Display;text-wrap:balance;letter-spacing:-.01em}}
.end .sub{{font:600 46px Body;color:var(--accent-text)}}
.end .cta{{font:700 50px Display;text-transform:uppercase;background:var(--accent);color:var(--ink-on-accent);padding:20px 44px 24px;border-radius:24px}}
.cap{{position:absolute;inset:0;display:flex;align-items:center;justify-content:center}}
.cap div{{white-space:nowrap;font:700 92px/1 Display;text-transform:uppercase;letter-spacing:-.005em;display:flex;gap:.24em;align-items:center}}
.cap span{{color:#fff;-webkit-text-stroke:12px #000;paint-order:stroke fill;padding:.08em .12em .14em;border-radius:.16em;
          filter:drop-shadow(0 6px 10px #000b)}}
.cap span.k{{color:var(--accent-text)}}
.cap span.on{{background:var(--accent);color:var(--ink-on-accent);-webkit-text-stroke:0;filter:drop-shadow(0 8px 14px #0009)}}
</style></head><body><div id="s"></div><script>
window.put = async (w, h, inner) => {{
  const s = document.getElementById('s'); s.style.width = w + 'px'; s.style.height = h + 'px'; s.innerHTML = inner;
  await document.fonts.ready;
  await Promise.all([...s.querySelectorAll('img')].map(i => i.decode().catch(() => null)));
  for (const el of s.querySelectorAll('[data-fit]')) {{         // shrink text until it fits its box
    const [mw, mh, min, lines] = el.dataset.fit.split(',').map(Number);          // lines: at most this many lines of text
    let size = parseFloat(getComputedStyle(el).fontSize);
    const tall = () => lines && el.scrollHeight > (lines + 0.6) * parseFloat(getComputedStyle(el).lineHeight);
    while ((el.scrollWidth > mw || el.scrollHeight > mh || tall()) && size > min) {{ size -= 2; el.style.fontSize = size + 'px'; }}
  }}
  const r = s.querySelector('[data-measure]');
  if (r) {{ const b = r.getBoundingClientRect(); return [Math.ceil(b.width), Math.ceil(b.height)]; }}
  return [w, h];
}};
</script></body></html>"""


class Stage:
    def __init__(self, cdir, brand):
        self.cdir = cdir
        self.html = cdir / "_stage.html"
        self.html.write_text(stage_html(brand), encoding="utf-8")
        self.b = Browser(W, H, 1)
        self.b.goto_file(self.html, settle=0.3)
        self.b.transparent(True)

    def draw(self, name, w, h, inner):
        size = self.b.eval(f"put({w},{h},{json.dumps(inner)})")
        cw, ch = (size if inner.find("data-measure") >= 0 else (w, h))
        out = self.cdir / name
        self.b.screenshot(out, clip=(0, 0, cw + (40 if cw != w else 0), ch + (50 if ch != h else 0)))
        return out

    def close(self):
        self.b.close()
        self.html.unlink(missing_ok=True)


# ---------------------------------------------------------------- captions
def norm(s):
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def caption_tokens(words, fix):
    """Words -> display tokens: fixes applied, stray punctuation glued back, upper case."""
    toks = [{"t": w["w"], "s": w["s"], "e": w["e"]} for w in words]
    merged = []
    for t in toks:                                   # Whisper splits "copy -paste", "FAL .AI", "it 's"
        if merged and re.match(r"^[-'’.,:%)]", t["t"]) and len(t["t"]) > 1:
            merged[-1]["t"] += t["t"]
            merged[-1]["e"] = t["e"]
        else:
            merged.append(dict(t))
    toks = merged
    for wrong, right in sorted(fix.items(), key=lambda kv: -len(kv[0].split())):
        parts = [norm(p) for p in wrong.split() if norm(p)]
        if not parts:
            continue
        i = 0
        while i <= len(toks) - len(parts):
            if [norm(x["t"]) for x in toks[i:i + len(parts)]] == parts:
                tail = re.search(r"[.,!?;:]+$", toks[i + len(parts) - 1]["t"])
                tail = tail.group(0) if tail else ""
                rw = str(right).split()
                if len(rw) == len(parts) and len(rw) > 1:        # same word count: keep each word's own timing
                    for j, word in enumerate(rw):
                        toks[i + j]["t"] = word + (tail if j == len(rw) - 1 else "")
                    i += len(parts) - 1
                else:
                    toks[i:i + len(parts)] = [{"t": str(right) + tail, "s": toks[i]["s"],
                                               "e": toks[i + len(parts) - 1]["e"]}]
            i += 1
    for t in toks:
        t["brk"] = bool(re.search(r"[.,!?;:]$", t["t"]))
        d = t["t"].strip().strip("\"“”")
        d = re.sub(r"[.,;:]+$", "", d)
        t["d"] = d.upper()
    return [t for t in toks if t["d"]]


def caption_chunks(toks):
    chunks, cur = [], []
    for i, t in enumerate(toks):
        cur.append(t)
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        chars = sum(len(x["d"]) for x in cur) + len(cur) - 1
        if (nxt is None or t["brk"] or len(cur) >= 3 or nxt["s"] - t["e"] > 0.30
                or chars + 1 + len(nxt["d"]) > 16):
            chunks.append(cur)
            cur = []
    return chunks


def draw_captions(stage, tl, words):
    cdir = stage.cdir / "captions"
    cdir.mkdir(exist_ok=True)
    for old in cdir.glob("*.png"):
        old.unlink()
    accents = {norm(a) for a in tl.get("accent_words", [])}
    chunks = caption_chunks(caption_tokens(words, tl.get("fix", {})))
    blank = stage.draw("captions/blank.png", W, CAP_H, "")
    (stage.cdir / "captions.txt").write_text(
        "# Every caption as it will appear. Wrong word or name? Add it to \"fix\" in plan.json and build again.\n"
        + "\n".join(f"{ch[0]['s']:7.2f}  {' '.join(x['d'] for x in ch)}" for ch in chunks) + "\n", encoding="utf-8")
    states = []                                      # (start, file)
    for ci, ch in enumerate(chunks):
        for j, tok in enumerate(ch):
            spans = "".join(
                f"<span class='{'on' if k == j else ('k' if norm(x['d']) in accents else '')}'>{esc(x['d'])}</span>"
                for k, x in enumerate(ch))
            png = stage.draw(f"captions/c{ci:03d}_{j}.png", W, CAP_H,
                             f"<div class='cap'><div data-fit='1000,200,48'>{spans}</div></div>")
            states.append((q(tok["s"]), png))
        end = q(min(ch[-1]["e"] + 0.30, chunks[ci + 1][0]["s"] if ci + 1 < len(chunks) else ch[-1]["e"] + 0.30))
        states.append((end, blank))
    # frame-exact playlist for ffmpeg's concat reader
    seq = sorted([(0.0, blank)] + [(max(0.0, min(tl["total"], s)), f) for s, f in states], key=lambda x: x[0])
    seq.append((tl["total"], blank))
    out = ["ffconcat version 1.0"]
    for (s, f), (s2, _) in zip(seq, seq[1:]):
        d = round(s2 - s, 4)
        if d > 0:
            out += [f"file '{f.name}'", f"duration {d:.4f}"]
    out.append(f"file '{blank.name}'")
    (cdir / "captions.ffconcat").write_text("\n".join(out) + "\n", encoding="utf-8")
    return cdir / "captions.ffconcat", len(chunks), len(states)


# ---------------------------------------------------------------- shots
def trim_blank(src, full, pad=56, least=120):
    """Empty bands at the top and bottom of a page capture (big section padding) waste
    the seconds the shot is on screen. Returns (top, height) of the part worth showing,
    in pixels of the capture scaled to the window width."""
    import subprocess
    from common import need
    sw, sh = 250, max(2, full // 4)
    res = subprocess.run([need("ffmpeg"), "-hide_banner", "-v", "error", "-nostdin", "-i", str(src), "-frames:v", "1",
                          "-vf", f"scale={sw}:{sh}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True)
    px = res.stdout
    if res.returncode != 0 or len(px) < sw * sh:
        return 0, full
    busy = []
    for y in range(sh):
        row = px[y * sw:(y + 1) * sw]
        busy.append(sum(1 for a, b in zip(row, row[1:]) if abs(a - b) > 10) >= 2)
    if not any(busy):
        return 0, full
    first = busy.index(True) * 4
    last = (sh - 1 - busy[::-1].index(True)) * 4 + 4
    top = first - pad if first > least else 0
    end = last + pad if full - last > least else full
    top, end = top // 2 * 2, min(full, end) // 2 * 2
    if end - top < 200:
        return 0, full
    return top, end - top


def still_vf(w, h, bw, bh, whole, margin=0):
    """ffmpeg filter that fits a w x h picture to a bw x bh box: filled (a little cropped) when its shape is
    close to the box and it need not be whole, otherwise all of it over a blurred copy of itself."""
    ratio = (w / h) / (bw / bh)
    if not whole and 0.72 <= ratio <= 1.5:
        return f"scale={bw}:{bh}:force_original_aspect_ratio=increase:flags=lanczos,crop={bw}:{bh}"
    return (f"split=2[a][b];[a]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},"
            f"boxblur=40:2,eq=brightness=-0.18[bg];[b]scale={bw - margin}:{bh - margin}:force_original_aspect_ratio=decrease:flags=lanczos[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2")


def shot_source(work, item):
    """(path of the shot's picture, kind, width, height); for a clip, the clip itself."""
    src = work / "material" / item["file"]
    if not src.exists():
        die(f"shot file missing: {src}")
    kind = item["shot_kind"]
    w, h = item.get("w") or 0, item.get("h") or 0
    if not w or not h:
        p = probe(src)
        w, h = p["width"], p["height"]
    if kind == "video":
        clip = Path(item.get("src") or "")          # the catalog's file is only the poster; the clip stays where it was
        if not item.get("src") or not clip.exists():
            die(f"shot {item['shot']}: the video clip is no longer at {clip}; put it back or run gather.py again")
        src = clip
    return src, kind, w, h


def keeps_edges(item, src, kind):
    """A screen of text must not lose its edges: a text excerpt, or a screenshot or graphic the person gave
    (a PNG; photos come as JPG), is shown whole and still. beats[].fit overrides: "whole" or "fill"."""
    if item.get("fit") in ("whole", "fill"):
        return item["fit"] == "whole"
    return kind == "text" or (kind == "file" and src.suffix.lower() == ".png")


def tall_clip(item, w, h, bw, bh):
    """A clip much taller than its box (a phone recording) is shown whole, like a phone screen, not cropped to its middle."""
    if item.get("fit") in ("whole", "fill"):
        return item["fit"] == "whole"
    return (w / h) / (bw / bh) < 0.72


def fit_box(work, cdir, item, bw, bh, name, dark):
    """Fit one shot to the body of a points card (bw x bh, nothing moves). Returns the fields render.py needs."""
    src, kind, w, h = shot_source(work, item)
    if kind == "video":
        return {"mode": "video", "file": str(src), "whole": tall_clip(item, w, h, bw, bh)}
    out = cdir / name
    if kind in ("top", "section", "pdf") or (kind == "file" and h / w > 1.6):      # a page: its top, at full width
        full = int(h * bw / w) // 2 * 2
        top, sh = trim_blank(src, full)
        sh = min(sh, bh)
        ffmpeg(["-i", src, "-vf", f"scale={bw}:-2:flags=lanczos,crop={bw}:{sh}:0:{top},"
                                  f"pad={bw}:{bh}:0:(oh-ih)/2:color=0x{dark.lstrip('#')}", "-frames:v", "1", out])
    else:
        ffmpeg(["-i", src, "-filter_complex", still_vf(w, h, bw, bh, keeps_edges(item, src, kind)), "-frames:v", "1", out])
    return {"mode": "still", "file": str(out)}


def fit_shot(work, cdir, item):
    """Fit one shot to the top panel. Returns the fields render.py needs."""
    src, kind, w, h = shot_source(work, item)
    if kind == "video":
        return {"mode": "video", "file": str(src), "src_dur": item.get("dur") or probe(src)["duration"],
                "whole": tall_clip(item, w, h, W, SEAM)}
    out = cdir / f"shot_{item['shot']}.png"
    # a page capture goes in a browser window and scrolls; anything else fills the panel as a photo
    is_page = kind in ("top", "section", "pdf") or (kind in ("file",) and h / w > 1.6)
    if is_page:
        full = int(h * WIN_W / w) // 2 * 2
        top, sh = trim_blank(src, full)
        sh = min(sh, 3400)
        ffmpeg(["-i", src, "-vf", f"scale={WIN_W}:-2:flags=lanczos,crop={WIN_W}:{sh}:0:{top}", "-frames:v", "1", out])
        return {"mode": "page", "file": str(out), "w": WIN_W, "h": sh, "view_h": min(VIEW_H, sh)}
    if keeps_edges(item, src, kind):            # all of it, exactly the panel's size: nothing to drift over, no edge lost
        ffmpeg(["-i", src, "-filter_complex", still_vf(w, h, W, SEAM, True), "-frames:v", "1", out])
        return {"mode": "photo", "file": str(out), "w": W, "h": SEAM}
    # a photo fills the panel and drifts; a very wide or very tall one is shown whole over a blurred copy of itself
    ffmpeg(["-i", src, "-filter_complex", still_vf(w, h, PHOTO_W, PHOTO_H, False, 120), "-frames:v", "1", out])
    return {"mode": "photo", "file": str(out), "w": PHOTO_W, "h": PHOTO_H}


def main():
    if len(sys.argv) != 2:
        die("usage: cards.py <work>")
    work = work_dir(sys.argv[1])
    log_step(work, "cards")
    tl = load(work / "timeline.json")
    words = load(work / "cut" / "words.json")
    cdir = work / "cards"
    cdir.mkdir(exist_ok=True)
    brand = tl["brand"]
    events, bars = [], {}
    stage = Stage(cdir, brand)
    try:
        for n, it in enumerate(tl["items"]):
            if it["enter"] != "none":
                events.append({"t": it["at"], "sfx": "whoosh", "gain_db": -9 if it["enter"] == "top" else -12})
            if it["kind"] == "title":
                kicker = it.get("kicker") or brand.get("name") or ""
                it["file"] = str(stage.draw("title.png", W, SEAM,
                    f"<div class='panel'></div>{'<div class=kicker><i></i>' + esc(kicker) + '</div>' if kicker else ''}"
                    f"<div class='head'><div data-fit='940,700,64'>{mark(it['text'], it.get('accent'))}</div></div>"))
                events.append({"t": 0.0, "sfx": "thud", "gain_db": -8})
            elif it["kind"] == "statement":
                it["file"] = str(stage.draw(f"statement_{n}.png", W, SEAM,
                    f"<div class='state'><div class='head' style='top:170px'><div data-fit='940,700,60'>"
                    f"{mark(it['text'], it.get('accent'))}</div></div></div>"))
                events.append({"t": max(0.0, it["at"] - 0.7), "sfx": "rise", "gain_db": -14})
                events.append({"t": it["at"], "sfx": "thud", "gain_db": -9})
            elif it["kind"] == "nameplate":
                dark_words = {norm(x) for x in str(it.get("dark") or "").split()}
                keyword = tl["end"].get("keyword") or ""
                def plate(words_n, tags_n):
                    k, rows = 0, []
                    for r in it["rows"]:
                        spans = []
                        for wd in r:
                            cls = " ".join(c for c in ("d" if norm(wd) in dark_words else "", "off" if k >= words_n else "") if c)
                            spans.append(f"<span class='{cls}'>{esc(wd)}</span>")
                            k += 1
                        rows.append(f"<div class='{'row' if len(it['rows']) > 1 else ''}'>{' '.join(spans)}</div>")
                    tags = "".join(f"<div class='{'t1' if j == 0 else 't2'}{' off' if j >= tags_n else ''}'>{mark(t, keyword if j else '')}</div>"
                                   for j, t in enumerate(it["tags"]))
                    kick = f"<div class='pk'>{esc(it['kicker'])}</div>" if it.get("kicker") else ""
                    return (f"<div class='plate'>{kick}<div class='col'><div class='pn' data-fit='996,420,84,2'>{''.join(rows)}</div>"
                            f"{f'<div class=tags>{tags}</div>' if tags else ''}</div></div>")
                states = []
                for j, stp in enumerate(it["steps"]):
                    states.append({"at": stp["at"], "file": str(stage.draw(f"plate_{n}_{j}.png", W, SEAM, plate(stp["words"], stp["tags"])))})
                    if stp["tags"]:
                        events.append({"t": stp["at"], "sfx": "pop", "gain_db": -11})
                it["states"] = states
                events.append({"t": max(0.0, it["at"] - 0.7), "sfx": "rise", "gain_db": -14})
                events.append({"t": it["at"], "sfx": "thud", "gain_db": -9})
            elif it["kind"] == "points":
                lines, kick = it["lines"], it.get("title") or ""
                pics = it.get("pics") or [None] * len(lines)
                def pts(shown):
                    rows = "".join(
                        f"<li class='{'off' if k >= shown else ('old' if k < shown - 1 else '')}'>"
                        f"{f'<b>{k + 1}</b>' if it.get('numbered', True) else '<b class=dot></b>'}"
                        f"<span>{esc(x)}</span></li>" for k, x in enumerate(lines) if x)
                    head = f"<div class='kicker'><i></i>{esc(kick)}</div>" if kick else ""
                    return (f"<div class='panel'></div><div class='pts'>{head}"
                            f"<div class='mid'><ol style='font-size:124px' data-fit='940,{720 if kick else 800},44'>{rows}</ol></div></div>")
                states, base = [], None
                pic_y = PIC_Y if kick else 0
                for k, when in enumerate(it["reveals"]):
                    if pics[k]:          # this line shows the thing: its picture fills the card under the small title
                        if base is None:
                            base = str(stage.draw(f"points_{n}_base.png", W, SEAM, "<div class='panel'></div>"
                                                  + (f"<div class='kicker' style='top:140px'><i></i>{esc(kick)}</div>" if kick else "")))
                        st = {"at": when, "file": base, "pic": {**fit_box(work, cdir, pics[k], W, SEAM - pic_y, f"points_{n}_{k + 1}_pic.png",
                                                                          brand["dark"]), "x": 0, "y": pic_y, "w": W, "h": SEAM - pic_y}}
                        if lines[k]:
                            words_ = f"{k + 1}. {lines[k]}" if it.get("numbered", True) else lines[k]
                            st["pill"] = str(stage.draw(f"points_{n}_{k + 1}_pill.png", W, 140, f"<div class='pill' data-measure>{esc(words_)}</div>"))
                        states.append(st)
                    else:
                        states.append({"at": when, "file": str(stage.draw(f"points_{n}_{k + 1}.png", W, SEAM, pts(k + 1)))})
                    if k:
                        events.append({"t": when, "sfx": "pop", "gain_db": -12})
                it["states"] = states
            elif it["kind"] == "ask":
                kw, initial = it["keyword"], (brand.get("name") or "•")[:1].upper()
                def ask(typed, posted):
                    done = (f"<div class='row done'><div class='av you'>Y</div><b>{esc(kw)}</b><small>now</small>"
                            f"<span class='ok'>✓ Sent</span></div>") if posted else ""
                    field = (f"<span>{esc(typed)}</span><i class='caret'></i>" if typed
                             else "<span class='ph'>Add a comment…</span>")
                    return (f"<div class='panel'></div><div class='ask'><div class='say'>{esc(it['prompt'])}</div>"
                            f"<div class='kw' data-fit='940,240,80'>{esc(kw)}</div>"
                            f"<div class='promise'>{esc(it.get('promise', ''))}</div>"
                            f"<div class='box'>{done}<div class='row'><div class='av you'>Y</div><div class='in'>{field}</div>"
                            f"<div class='post {'on' if typed else ''}'>Post</div></div></div></div>")
                states = []
                type_at = it.get("type_at", it["at"] + TYPE_START)
                typing_room = max(0.5, it["to"] - type_at - 1.0)
                step = min(TYPE_STEP, typing_room / max(1, len(kw)))
                for c in range(len(kw) + 1):
                    png = stage.draw(f"ask_{n}_{c}.png", W, SEAM, ask(kw[:c], False))
                    at = it["at"] if c == 0 else q(type_at + step * (c - 1))
                    states.append({"at": at, "file": str(png)})
                    if c:      # one identical sample repeated sounds like a machine: vary level and timing a little
                        events.append({"t": round(at + (0.012 if c % 2 else 0.0), 3), "sfx": "tick",
                                       "gain_db": -8 - (c * 7 % 4)})
                post_at = q(states[-1]["at"] + 0.35)
                states.append({"at": post_at, "file": str(stage.draw(f"ask_{n}_posted.png", W, SEAM, ask("", True)))})
                events.append({"t": post_at, "sfx": "click", "gain_db": -9})
                events.append({"t": q(post_at + 0.08), "sfx": "pop", "gain_db": -11})
                it["states"] = states
            elif it["kind"] == "shot":
                it.update(fit_shot(work, cdir, it))
                if it["mode"] == "page":
                    label = it.get("url_label") or brand.get("host") or ""
                    if label not in bars:
                        bars[label] = str(stage.draw(f"bar_{len(bars)}.png", WIN_W, BAR_H,
                            f"<div class='bar'><u><i></i><i></i><i></i></u><div class='url'><i class='lock'></i><span data-fit='770,60,22'>{esc(short_url(label))}</span></div></div>"))
                    it["bar"] = bars[label]
        for n, lab in enumerate(tl["labels"]):
            png = stage.draw(f"label_{n}.png", W, 140, f"<div class='pill' data-measure>{esc(lab['text'])}</div>")
            lab["file"] = str(png)
            events.append({"t": lab["at"], "sfx": "pop", "gain_db": -11})
        end, logo = tl["end"], tl.get("logo")
        if logo and (work / "material" / logo["file"]).exists():
            uri = (work / "material" / logo["file"]).resolve().as_uri()
            top = f"<div class='chip' style='background:{esc(logo.get('chip_bg') or '#FFFFFF')}'><img src='{uri}'></div>"
        else:
            top = f"<div class='name'>{esc(brand.get('name') or '')}</div>" if brand.get("name") else ""
        cta = f"<div class='cta'>Comment {esc(end['keyword'])}</div>" if end.get("keyword") else ""
        sub = f"<div class='sub'>{esc(end['sub'])}</div>" if end.get("sub") else ""
        end["file"] = str(stage.draw("end.png", W, H,
            f"<div class='end'>{top}<div class='line' data-fit='920,420,52'>{esc(end['line'])}</div>{sub}{cta}</div>"))
        events.append({"t": end["at"], "sfx": "ding", "gain_db": -10})
        concat, n_chunks, n_states = draw_captions(stage, tl, words)
    finally:
        stage.close()
    tl["captions"] = str(concat)
    tl["geometry"] = {"win_x": WIN_X, "win_y": WIN_Y, "win_w": WIN_W, "bar_h": BAR_H, "view_y": VIEW_Y,
                      "view_h": VIEW_H, "cap_h": CAP_H, "cap_y_full": 1290, "cap_y_stack": SEAM - 80, "pill_y": PILL_Y}      # under a screen the caption rides the seam, clear of the head
    events.sort(key=lambda e: e["t"])
    save(cdir / "events.json", events)
    save(cdir / "build.json", tl)
    print(f"cards: {len(tl['items'])} panels, {len(tl['labels'])} labels, {n_chunks} caption groups "
          f"({n_states} images), {len(events)} sounds -> {cdir}")


if __name__ == "__main__":
    main()
