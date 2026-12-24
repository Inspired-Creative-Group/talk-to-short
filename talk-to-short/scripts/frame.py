#!/usr/bin/env python3
"""Step 3. Find the speaker's face and set the two crops (full frame, and under a screen).

    frame.py <work>                         detect the face with the browser
    frame.py <work> --face 0.52,0.40,0.14   give it by hand: centre x, centre y, face width
                                            (fractions of the frame; use framing_grid.png)
    frame.py <work> --full-zoom 1.1 --stack-zoom 0.9 --shift-y -0.03   nudge the result

Writes <work>/framing.json and <work>/framing_check.png (both crops side by side:
LOOK at it before cutting). When the face cannot be found it writes
<work>/framing_grid.png, a still with a numbered grid, and exits with code 3:
read the grid, then run again with --face.
"""
import argparse
import functools
import http.server
import json
import sys
import threading
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import H, STACK_H, W, die, ffmpeg, load, log_step, save, work_dir  # noqa: E402

FULL_FACE = 0.27     # face width as a share of the 1080 frame, full layout (a wide seat, not a tight crop)
STACK_FACE = 0.24    # same, in the 1080x880 panel under a screen
FULL_EYE = 0.36      # where the face centre sits, from the top, full layout
STACK_EYE = 0.50


def stills(work, project, cut):
    """One still per recording, taken inside the first kept range when there is one."""
    words = load(work / "transcript" / "words.json")
    out = {}
    for si, src in enumerate(project["sources"]):
        t = min(src["duration"] / 2, 3.0)
        for a, b in (cut or {}).get("keeps", []):
            ws = [w for w in words if a <= w["i"] <= b and w["src"] == si]
            if ws:
                t = (ws[0]["s"] + ws[min(len(ws) - 1, 8)]["e"]) / 2
                break
        png = work / "framing" / f"still_src{si}.png"
        png.parent.mkdir(parents=True, exist_ok=True)
        ffmpeg(["-ss", f"{t:.2f}", "-i", src["path"], "-frames:v", "1", "-vf", "scale='min(1920,iw)':-2", png])
        out[si] = png
    return out


def detect(folder, names):
    """Faces via the browser's built-in detector. {name: (cx, cy, w) fractions} or {} when unsupported."""
    try:
        from cdp import Browser
    except Exception:
        return {}
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass
    handler = functools.partial(Quiet, directory=str(folder))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    found = {}
    try:
        with Browser(800, 600, 1, extra_args=("--enable-experimental-web-platform-features",)) as b:
            b.goto(f"http://127.0.0.1:{srv.server_port}/{names[0]}")
            for name in names:
                js = """(async () => {
                  if (typeof FaceDetector === 'undefined') return null;
                  const img = new Image(); img.src = '/%s'; await img.decode();
                  const faces = await new FaceDetector({fastMode: false, maxDetectedFaces: 5}).detect(img);
                  return faces.map(f => [(f.boundingBox.x + f.boundingBox.width / 2) / img.naturalWidth,
                                         (f.boundingBox.y + f.boundingBox.height / 2) / img.naturalHeight,
                                         f.boundingBox.width / img.naturalWidth]);
                })()""" % name
                try:
                    faces = b.eval(js, timeout=30)
                except Exception:
                    faces = None
                if faces:
                    found[name] = max(faces, key=lambda f: f[2])   # the biggest face is the speaker
    except Exception:
        pass
    finally:
        srv.shutdown()
    return found


def grid(still, out):
    """The still with a 10x10 grid numbered 0.0 to 1.0, drawn by the browser."""
    from cdp import Browser
    html = Path(out).with_suffix(".html")
    lines = "".join(
        f"<div style='position:absolute;left:{i * 10}%;top:0;bottom:0;border-left:2px solid #0ff8'></div>"
        f"<div style='position:absolute;top:{i * 10}%;left:0;right:0;border-top:2px solid #0ff8'></div>"
        f"<b style='position:absolute;left:{i * 10 + .3}%;top:2px'>{i / 10:.1f}</b>"
        f"<b style='position:absolute;top:{i * 10 + .3}%;left:2px'>{i / 10:.1f}</b>" for i in range(1, 10))
    html.write_text(f"<body style='margin:0;font:700 22px sans-serif;color:#0ff;text-shadow:0 0 4px #000'>"
                    f"<div style='position:relative;display:inline-block'><img src='{Path(still).name}' "
                    f"style='display:block;width:1280px'>{lines}</div></body>", encoding="utf-8")
    with Browser(1280, 720, 1) as b:
        b.goto_file(html)
        h = b.eval("document.querySelector('img').getBoundingClientRect().height")
        b.screenshot(out, clip=(0, 0, 1280, h))
    html.unlink()


def crops(sw, sh, cx, cy, fw, a):
    """Even-numbered crop boxes inside the source for both layouts."""
    def box(aspect, share, eye, zoom):
        def fit(cw):
            ch = cw / aspect
            if ch > sh:
                ch, cw = sh, sh * aspect
            if cw > sw:
                cw, ch = sw, sw / aspect
            return cw, ch
        want = fw * sw / share
        # tighter (zoom > 1) always works: it starts from the crop that fits. Wider only while the recording has room.
        cw, ch = fit(fit(want)[0] / zoom) if zoom >= 1 else fit(want / zoom)
        x = cx * sw - cw / 2
        y = (cy + a.shift_y) * sh - eye * ch
        x = min(max(0, x), sw - cw)
        y = min(max(0, y), sh - ch)
        ev = lambda v: int(v) // 2 * 2
        return {"x": ev(x), "y": ev(y), "w": ev(cw), "h": ev(ch),
                "upscale": round(W / cw, 2)}
    return box(W / H, FULL_FACE, FULL_EYE, a.full_zoom), box(W / STACK_H, STACK_FACE, STACK_EYE, a.stack_zoom)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("work")
    ap.add_argument("--face", default="", help="cx,cy,width as fractions of the frame (all recordings)")
    ap.add_argument("--full-zoom", type=float, default=1.0, help=">1 tighter, <1 wider (full layout)")
    ap.add_argument("--stack-zoom", type=float, default=1.0, help=">1 tighter, <1 wider (under a screen)")
    ap.add_argument("--shift-y", type=float, default=0.0, help="move the speaker up (+) or down (-) in the frame, fraction of the recording height")
    a = ap.parse_args()
    work = work_dir(a.work)
    log_step(work, "frame")
    project = load(work / "project.json")
    cut = load(work / "cut.json", default={})
    st = stills(work, project, cut)
    names = [p.name for p in st.values()]

    if a.face:
        try:
            cx, cy, fw = (float(v) for v in a.face.split(","))
        except ValueError:
            die("--face wants three numbers: centre x, centre y, face width, e.g. 0.52,0.40,0.14")
        faces = {n: (cx, cy, fw) for n in names}
        how = "given by hand"
    else:
        faces = detect(st[0].parent, names)
        how = "browser face detector"
    missing = [n for n in names if n not in faces]
    if missing:
        for si, p in st.items():
            if p.name in missing:
                grid(p, work / "framing_grid.png")
                break
        print(f"Could not find a face automatically in: {', '.join(missing)}")
        print(f"Open {work / 'framing_grid.png'}, read the face's centre x, centre y and width off the grid,")
        print("then run:  frame.py <work> --face CX,CY,WIDTH    (fractions, e.g. 0.52,0.40,0.14)")
        sys.exit(3)

    framing = {"sources": {}, "method": how}
    tiles = []
    for si, src in enumerate(project["sources"]):
        cx, cy, fw = faces[st[si].name]
        full, stack = crops(src["width"], src["height"], cx, cy, fw, a)
        framing["sources"][str(si)] = {"face": {"cx": round(cx, 4), "cy": round(cy, 4), "w": round(fw, 4)},
                                       "full": full, "stack": stack}
        if a.shift_y or a.full_zoom != 1.0 or a.stack_zoom != 1.0:      # say so when a nudge had no room to act
            import types
            base = crops(src["width"], src["height"], cx, cy, fw, types.SimpleNamespace(shift_y=0.0, full_zoom=1.0, stack_zoom=1.0))
            for nm, new, old, used in (("full", full, base[0], a.full_zoom != 1.0), ("stack", stack, base[1], a.stack_zoom != 1.0)):
                same = all(abs(new[k] - old[k]) <= 4 for k in ("x", "y", "w", "h"))
                if same and (used or a.shift_y):
                    print(f"NOTE: recording {si}, {nm} crop did not change: it already touches the edge of the recording, "
                          "so there is no room for that nudge. It is the framing this recording allows.")
        elif full["h"] >= src["height"] - 2 or full["w"] >= src["width"] - 2:
            print(f"NOTE: recording {si}: the full-frame crop already uses the whole {'height' if full['h'] >= src['height'] - 2 else 'width'} "
                  "of the recording. It cannot be made wider; --full-zoom above 1 still tightens it.")
        if full["upscale"] > 1.6:
            print(f"NOTE: recording {si} is small for a full-frame crop (enlarged {full['upscale']}x): it will look soft. "
                  "A higher-resolution recording, or one shot upright, fixes that.")
        chk = work / "framing" / f"check_src{si}.png"
        k = min(1.0, 1920 / src["width"])      # the still was scaled down to at most 1920 wide
        c = lambda b: ":".join(str(int(b[key] * k)) for key in ("w", "h", "x", "y"))
        ffmpeg(["-i", st[si], "-filter_complex",
                f"[0:v]split=2[p][q];[p]crop={c(full)},scale=540:960[a];"
                f"[q]crop={c(stack)},scale=540:440,pad=540:960:0:520:color=0x202020[b];[a][b]hstack",
                "-frames:v", "1", chk])
        tiles.append(chk)
    save(work / "framing.json", framing)
    check = work / "framing_check.png"
    if len(tiles) == 1:
        check.write_bytes(tiles[0].read_bytes())
    else:
        ins = [x for t in tiles for x in ("-i", t)]
        ffmpeg([*ins, "-filter_complex", f"vstack=inputs={len(tiles)}", "-frames:v", "1", check])
    print(json.dumps(framing["sources"], indent=1))
    print(f"framing ({how}) -> {work / 'framing.json'}")
    print(f"LOOK at {check}: left = full frame, right = the crop that sits under a screen (the dark block = where the screen goes).")
    print("Head fully in frame with air above it, shoulders visible? If not: --full-zoom, --stack-zoom, --shift-y.")


if __name__ == "__main__":
    main()
