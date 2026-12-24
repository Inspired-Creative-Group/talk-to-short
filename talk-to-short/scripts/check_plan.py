#!/usr/bin/env python3
"""Step 6. Check plan.json and turn it into the exact timeline the next steps build.

    check_plan.py <work>

Reads <work>/plan.json, <work>/cut/words.json, <work>/material/catalog.json.
Writes <work>/timeline.json. Prints the timeline, then ERRORS (must fix; exit 1)
and WARNINGS (judge each one). Other scripts import resolve() from here.

Times in plan.json are seconds on the cut timeline (<work>/cut/words.txt). Each
one is snapped to the nearest word, so a screen lands on the word it shows.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import FPS, LOOKS, MUSIC_DB, contrast, die, hex_rgb, load, luminance, save, work_dir  # noqa: E402

LEAD = 0.10          # a screen arrives this long before its word
OVERLAP = 0.25       # an outgoing panel stays this long under the incoming one
DEFAULT_ACCENT = "#FFC400"
DARK = "#0E0F13"


def q(t):
    """Quantise to a frame."""
    return round(round(t * FPS) / FPS, 4)


def mix(a, b, k):
    ra, rb = hex_rgb(a), hex_rgb(b)
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * k) for x, y in zip(ra, rb))


def brand_of(plan, catalog):
    b = dict(catalog.get("brand") or {})
    b.update(plan.get("brand") or {})
    accent = b.get("accent") or DEFAULT_ACCENT
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent):
        accent = DEFAULT_ACCENT
    # an accent has to be a colour: grey, near-black or near-white sites get the default
    r, g, bl = hex_rgb(accent)
    if max(r, g, bl) - min(r, g, bl) < 40:
        accent = DEFAULT_ACCENT
    ink = "#000000" if contrast(accent, "#000000") >= contrast(accent, "#FFFFFF") else "#FFFFFF"
    bright = accent
    k = 0.0
    while contrast(bright, DARK) < 5.0 and k < 0.9:      # accent as TEXT on the dark field must read
        k += 0.1
        bright = mix(accent, "#FFFFFF", k)
    return {"accent": accent.upper(), "accent_ink": ink, "accent_text": bright.upper(), "dark": DARK,
            "ink": "#FFFFFF", "muted": "#A9ADB8", "site_bg": b.get("site_bg", "#FFFFFF"),
            "name": b.get("name") or (catalog.get("site") or {}).get("name", ""),
            "host": b.get("host") or (catalog.get("site") or {}).get("host", "")}


def resolve(work):
    """(timeline, errors, warnings)."""
    work = Path(work)
    plan = load(work / "plan.json")
    words = load(work / "cut" / "words.json")
    catalog = load(work / "material" / "catalog.json", default={"shots": [], "brand": {}, "site": {}})
    shots = {s["id"]: s for s in catalog.get("shots", [])}
    errors, warnings = [], []
    voice_end = q(max(w["e"] for w in words) + 0.16)
    starts = [w["s"] for w in words]
    ends = [w["e"] for w in words]

    def snap_in(t):
        t = float(t)
        near = min(starts, key=lambda s: abs(s - t))
        return q(max(0.0, (near if abs(near - t) <= 0.35 else t) - LEAD))

    def snap_out(t):
        t = float(t)
        near = min(ends, key=lambda e: abs(e - t))
        return q(min(voice_end, (near if abs(near - t) <= 0.35 else t) + 0.06))

    brand = brand_of(plan, catalog)
    items = []          # everything that takes the top panel (STACK layout), in time order

    nrm_w = lambda x: re.sub(r"[^a-z0-9]", "", str(x).lower())
    fixmap = {nrm_w(k): nrm_w(v) for k, v in (plan.get("fix") or {}).items() if len(str(k).split()) == 1}
    spoken = {nrm_w(w["w"]) for w in words} | {nrm_w(x) for v in (plan.get("fix") or {}).values() for x in str(v).split()}

    def said_as_written(text, a, b, least=2):
        """True when `text` is, word for word, a run of the words spoken between a and b (what the captions show)."""
        want = [nrm_w(x) for x in str(text).split() if nrm_w(x)]
        heard = [nrm_w(w["w"]) for w in words if a - 0.6 <= w["s"] <= b + 0.6]
        heard = [h for h in heard if h]
        fixed = [fixmap.get(h, h) for h in heard]
        return len(want) >= least and any(seq[k:k + len(want)] == want for seq in (heard, fixed)
                                      for k in range(len(seq) - len(want) + 1))

    def shot_fields(sid):
        s = shots[sid]
        return {"shot": sid, "shot_kind": s.get("kind", "section"), "file": s.get("file"), "src": s.get("src"),
                "w": s.get("w"), "h": s.get("h"), "dur": s.get("dur")}

    music_level = plan.get("music_level", "normal")
    if music_level not in MUSIC_DB:
        errors.append(f"music_level must be one of {', '.join(MUSIC_DB)} (got {music_level!r})")
        music_level = "normal"
    look = plan.get("look", "as-shot")
    if look not in LOOKS:
        errors.append(f"look must be one of {', '.join(LOOKS)} (got {look!r})")
        look = "as-shot"

    title = plan.get("title") or {}
    ttext = (title.get("text") or "").strip()
    if not ttext:
        errors.append("title.text is missing: the title is frame one and the thumbnail")
    else:
        if len(ttext.split()) > 8 or len(ttext) > 48:
            errors.append(f"title.text is too long ({len(ttext.split())} words, {len(ttext)} characters): at most 8 words and 48 characters")
        try:
            until = snap_out(title.get("until", 2.2))
        except (TypeError, ValueError):
            errors.append("title.until must be a number of seconds")
            until = snap_out(2.2)
        if until < 1.2:
            errors.append("title.until is under 1.2 s: nobody can read it")
        items.append({"kind": "title", "at": 0.0, "to": until, "text": ttext, "accent": title.get("accent", ""),
                      "kicker": title.get("kicker", "")})

    for n, b in enumerate(plan.get("beats") or []):
        tag = f"beats[{n}]"
        sid = b.get("shot")
        if sid not in shots:
            errors.append(f"{tag}: shot '{sid}' is not in material/catalog.json")
            continue
        try:
            at, to = snap_in(b["at"]), snap_out(b["to"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"{tag}: needs numeric 'at' and 'to'")
            continue
        if to - at < 1.2:
            errors.append(f"{tag} ({sid}): {to - at:.2f} s is too short to read; give it at least 1.2 s")
        s = shots[sid]
        if s.get("kind") in ("top", "section", "pdf") and s.get("w") and s.get("h") and s["h"] * 1000 / s["w"] < 480:
            warnings.append(f"shot {sid} is a thin strip ({s['w']}x{s['h']}): it will sit small in the panel; a taller section reads better")
        fit = b.get("fit", "")
        if fit not in ("", "fill", "whole"):
            errors.append(f"{tag}: fit must be \"fill\" or \"whole\" (got {fit!r})")
            fit = ""
        items.append({"kind": "shot", "at": at, "to": to, **shot_fields(sid), "fit": fit,
                      "url_label": b.get("url_label", s.get("url_label", "")), "say": b.get("say", "")})

    sts = plan.get("statement") or []
    sts = sts if isinstance(sts, list) else [sts]
    if len(sts) > 3:
        warnings.append(f"{len(sts)} statement cards: more than 3 and none of them stands out")
    for n, st in enumerate(sts):
        tag = "statement" if len(sts) == 1 else f"statement[{n}]"
        if not (st.get("text") or "").strip():
            errors.append(f"{tag}.text is empty")
        else:
            if len(st["text"]) > 60:
                errors.append(f"{tag}.text is {len(st['text'])} characters: at most 60")
            try:
                items.append({"kind": "statement", "at": snap_in(st["at"]), "to": snap_out(st["to"]),
                              "text": st["text"].strip(), "accent": st.get("accent", "")})
            except (KeyError, TypeError, ValueError):
                errors.append(f"{tag}: needs numeric 'at' and 'to'")
                continue
            if said_as_written(st["text"], items[-1]["at"], items[-1]["to"]):
                warnings.append(f"{tag} repeats the sentence being spoken word for word while the captions show the same words: "
                                f"show the thing instead (a shot, a name plate for a name), or cut it to its few key words")

    # name plate: a designed card that presents a product or offer the person names
    plate = plan.get("nameplate")
    if plate:
        tag = "nameplate"
        raw = str(plate.get("name") or "").strip()
        rows = [r.split() for r in raw.split("\n") if r.split()]
        kicker = str(plate.get("kicker") or "").strip()
        tags = [str(t).strip() for t in (plate.get("tags") or []) if str(t).strip()]
        nwords = [w for r in rows for w in r]
        bad = None
        if not nwords:
            bad = f"{tag}.name is missing: the name the person says"
        elif len(" ".join(nwords)) > 28 or len(rows) > 2:
            bad = f"{tag}.name is too long: at most 28 characters on at most 2 lines"
        elif len(kicker) > 28:
            bad = f"{tag}.kicker is over 28 characters"
        elif len(tags) > 2 or any(len(t) > 16 for t in tags):
            bad = f"{tag}.tags: at most 2 tags of at most 16 characters each"
        if not bad:
            try:
                n_at, n_to = snap_in(plate["at"]), snap_out(plate["to"])
                if n_to - n_at < 2.0:
                    bad = f"{tag}: {n_to - n_at:.1f} s is too short for the plate to build and be read; give it at least 2 s"
            except (KeyError, TypeError, ValueError):
                bad = f"{tag}: needs numeric 'at' and 'to'"
        if bad:
            errors.append(bad)
        else:
            dark = str(plate.get("accent") or "").strip()
            if not dark and len(nwords) > 1:          # one word in the dark colour: the shortest
                dark = min(nwords, key=len)
            # parts arrive in order: kicker, the name word by word, the tags; squeezed when the card is short
            offs = [0.30 + 0.18 * k for k in range(len(nwords))]
            offs += [max(1.2, offs[-1] + 0.45) + 0.30 * k for k in range(len(tags))]
            squeeze = min(1.0, (n_to - n_at - 0.7) / offs[-1])
            steps = [{"at": n_at, "words": 0 if kicker else 1, "tags": 0}]
            for k, off in enumerate(offs):
                wn, tn = min(k + 1, len(nwords)), max(0, k + 1 - len(nwords))
                if (wn, tn) != (steps[-1]["words"], steps[-1]["tags"]):
                    steps.append({"at": q(n_at + off * squeeze), "words": wn, "tags": tn})
            items.append({"kind": "nameplate", "at": n_at, "to": n_to, "rows": rows, "kicker": kicker, "tags": tags,
                          "dark": dark, "steps": steps})
            unsaid = [x for x in nwords + kicker.split() + " ".join(tags).split()
                      if len(nrm_w(x)) >= 4 and nrm_w(x) not in spoken]
            if unsaid:
                warnings.append(f"{tag}: {', '.join(repr(x) for x in unsaid)} not found among the spoken words: every word on the "
                                f"plate must be the person's own claim (the name they say, tags they say). Keep it only if they said it")

    # points: a card that lists, in the speaker's own words, the things being named, each line arriving as it is said
    line_shots = []
    wordy = []          # words-only points cards and how long each one is up
    for n, pt in enumerate(plan.get("points") or []):
        tag = f"points[{n}]"
        lines = [(dict(l) if isinstance(l, dict) else {"text": l}) for l in (pt.get("lines") or [])]
        for l in lines:
            l["text"] = str(l.get("text") or "").strip()
        lines = [l for l in lines if l["text"] or l.get("shot")]
        missing = [l["shot"] for l in lines if l.get("shot") and l["shot"] not in shots]
        if missing:
            errors.append(f"{tag}: shot '{missing[0]}' is not in material/catalog.json")
            continue
        try:
            p_at, p_to = snap_in(pt["at"]), snap_out(pt["to"])
        except (KeyError, TypeError, ValueError):
            errors.append(f"{tag}: needs numeric 'at' and 'to'")
            continue
        if not 1 <= len(lines) <= 5:
            errors.append(f"{tag}: needs 1 to 5 lines")
            continue
        if any(len(l["text"]) > 26 for l in lines):
            errors.append(f"{tag}: a line is over 26 characters; shorten it to the few words that name the thing")
            continue
        if len(str(pt.get("title") or "")) > 28:
            errors.append(f"{tag}.title is over 28 characters")
            continue
        if p_to - p_at < 1.0 + 0.9 * len(lines):
            errors.append(f"{tag}: {p_to - p_at:.1f} s is too short for {len(lines)} lines; give it about a second a line and one to read")
            continue
        inside = [w for w in words if p_at <= w["s"] <= p_to - 0.6]
        reveals, cursor = [], p_at
        for k, l in enumerate(lines):
            when = None
            if k == 0:                     # the card never arrives empty: its first line comes with it
                when = p_at
            elif isinstance(l.get("at"), (int, float)):
                when = snap_in(l["at"]) + LEAD
            else:           # the first spoken word, after the previous line, that the line contains (4 letters or more)
                keys = {nrm_w(x) for x in str(l["text"]).split() if len(nrm_w(x)) >= 4}
                for w in inside:
                    said = nrm_w(w["w"])
                    if w["s"] >= cursor - 0.05 and (said in keys or fixmap.get(said) in keys):
                        when = w["s"]
                        break
            if when is None:   # not spoken as written: spread what is left evenly
                left = len(lines) - k
                when = cursor + max(0.0, (p_to - 1.0 - cursor)) / (left + 1)
            if when > p_to - 0.8:
                warnings.append(f"{tag}: \"{l['text']}\" is spoken as the card leaves; it was moved earlier. End the card later or drop the line")
            when = q(min(max(when, cursor), p_to - 0.8))
            reveals.append(when)
            cursor = when + 0.35
        pics = [shot_fields(l["shot"]) if l.get("shot") else None for l in lines]
        for k, pic in enumerate(pics):
            if pic:
                line_shots.append(pic["shot"])
                shown = (reveals[k + 1] if k + 1 < len(reveals) else p_to) - reveals[k]
                pic["seconds"] = round(shown, 2)
                if shown < 1.0:
                    warnings.append(f"{tag}: the picture on line {k + 1} ({pic['shot']}) shows for {shown:.1f} s; give the card more time or the line an 'at'")
        if not any(pics) and all(said_as_written(l["text"], p_at, p_to, 1) for l in lines):
            warnings.append(f"{tag} only repeats the words being spoken, which the captions already show. A points card is the last "
                            f"resort: when the person's material shows a thing named, give that line its picture (\"shot\")")
        if not any(pics):
            wordy.append(p_to - p_at)
            if p_to - p_at > 7.0:
                warnings.append(f"{tag}: a words-only card held {p_to - p_at:.1f} s reads as an empty panel (keep it under about 7 s). "
                                f"Give its lines a picture (\"shot\"), cut it short with a real screen, or ask the person for "
                                f"screenshots of the things named")
        items.append({"kind": "points", "at": p_at, "to": p_to, "title": str(pt.get("title") or "").strip(),
                      "lines": [l["text"] for l in lines], "reveals": reveals, "pics": pics,
                      "numbered": pt.get("numbered", True) is not False})

    if len([d for d in wordy if d > 5.0]) > 1:
        warnings.append(f"{len([d for d in wordy if d > 5.0])} words-only points cards of over 5 s: the review reads them as empty panels. "
                        f"Keep one at most; ask the person for screenshots or clips of the things named before building")
    ask = plan.get("ask")
    if ask:
        kw = (ask.get("keyword") or "").strip().upper()
        if not kw or len(kw) > 14 or " " in kw:
            errors.append("ask.keyword must be one word of at most 14 letters (the word people comment)")
        elif not isinstance(ask.get("at"), (int, float)):
            errors.append("ask: needs numeric 'at' (the second the speaker starts asking)")
        else:
            a_at, a_to = snap_in(ask["at"]), snap_out(ask.get("to", voice_end))
            # type the keyword as it is spoken: find it (or its fixed spelling) among the words of the ask
            fixes = {re.sub(r"[^a-z0-9]", "", k.lower()) for k, v in (plan.get("fix") or {}).items()
                     if re.sub(r"[^a-z0-9]", "", str(v).lower()) == kw.lower()} | {kw.lower()}
            nrm = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())
            inside = [w for w in words if a_at - 0.2 <= w["s"] <= a_to]
            hits = [(n, w["s"]) for n, w in enumerate(inside) for span in (1, 2, 3)
                    if nrm("".join(x["w"] for x in inside[n:n + span])) in fixes]
            after_comment = [s0 for n, s0 in hits if n and nrm(inside[n - 1]["w"]).startswith("comment")]
            type_at = after_comment[0] if after_comment else (hits[-1][1] if hits else None)
            if a_to - a_at < 2.5:
                errors.append(f"ask: {a_to - a_at:.1f} s is too short to type and post the keyword; give it at least 2.5 s")
            items.append({"kind": "ask", "at": a_at, "to": a_to, "keyword": kw, "prompt": ask.get("prompt", "Comment"),
                          "promise": ask.get("promise", ""),
                          "type_at": q(min(max(a_at + 0.4, type_at if type_at is not None else a_at + 0.55), a_to - 1.6))})
    else:
        warnings.append("no ask: nothing on screen tells the viewer what to do before the end card. With a comment keyword the "
                        "person agreed to, add the ask over the closing sentence even when it is not spoken; with none, make "
                        "end.line the one action, verb first (\"Book a call\"), and never invent a keyword")

    items.sort(key=lambda i: i["at"])
    for a, b in zip(items, items[1:]):
        if b["at"] < a["to"] - 0.001:
            if b["at"] - a["at"] < 1.2:
                errors.append(f"{b['kind']} at {b['at']:.2f} starts {b['at'] - a['at']:.2f} s after the {a['kind']} at {a['at']:.2f}: they overlap")
            a["to"] = b["at"]                      # the later one wins the panel
        elif b["at"] - a["to"] < 1.0:              # too short a return to full frame: hold the panel instead
            a["to"] = b["at"]
    for a, b in zip(items, items[1:]):
        a["vis_to"] = q(a["to"] + OVERLAP) if abs(b["at"] - a["to"]) < 0.001 else a["to"]
        b["enter"] = "side" if abs(b["at"] - a["to"]) < 0.001 else "top"
    if items:
        items[-1]["vis_to"] = items[-1]["to"]
        items[0]["enter"] = "none" if items[0]["at"] == 0 else "top"
    for i in items:
        if i["kind"] == "shot" and i["to"] - i["at"] > 9.0:
            warnings.append(f"shot {i['shot']} holds {i['to'] - i['at']:.1f} s: split it or add another shot (something should change every few seconds)")

    stack = []          # merged STACK intervals
    for i in items:
        if stack and abs(stack[-1][1] - i["at"]) < 0.001:
            stack[-1][1] = i["to"]
        else:
            stack.append([i["at"], i["to"]])
    full = []
    t = 0.0
    for a, b in stack:
        if a - t > 0.001:
            full.append([t, a])
        t = b
    if voice_end - t > 0.001:
        full.append([t, voice_end])
    for a, b in full:
        if b - a > 12.0 and not plan.get("face_only_ok"):
            errors.append(f"{a:.1f} to {b:.1f} s is {b - a:.1f} s of face only. Show what is said there: a screen, or a points card "
                          f"built from the speaker's own words; if the things named are not in the material, ask the person for "
                          f"screenshots or clips of them. Only when the person wants the face there: \"face_only_ok\": true")
        elif b - a > 8.0:
            warnings.append(f"{a:.1f} to {b:.1f} s is {b - a:.1f} s of face only: what is being said there that could be shown?")
    first = next((i for i in items if i["kind"] != "title"), None)
    if first is None or first["at"] > 12.0:
        warnings.append("nothing but the face after the title for the first 12 s: the first screen or card belongs inside the first 10 s")
    share = sum(b - a for a, b in stack) / voice_end if voice_end else 0
    if share < 0.30:
        warnings.append(f"screens cover only {share:.0%} of the video: the point of this format is showing what is said")
    if share > 0.88:
        warnings.append(f"screens cover {share:.0%}: let the speaker have the full frame sometimes")
    used = [i["shot"] for i in items if i["kind"] == "shot"] + line_shots
    for sid in sorted({s for s in used if used.count(s) > 1}):
        warnings.append(f"shot {sid} is used {used.count(sid)} times")

    labels = []
    for n, lab in enumerate(plan.get("labels") or []):
        text = (lab.get("text") or "").strip()
        if not text or len(text) > 24:
            errors.append(f"labels[{n}]: text must be 1 to 24 characters")
            continue
        if not isinstance(lab.get("at"), (int, float)):
            errors.append(f"labels[{n}]: needs numeric 'at'")
            continue
        at = snap_in(lab["at"])
        to = q(min(voice_end, at + float(lab.get("dur", 2.4))))
        nxt = [i["at"] for i in items if at + 0.6 < i["at"] < to]      # do not sit on top of a screen that arrives
        if nxt and not any(a - 0.01 <= at < b for a, b in stack):
            to = q(nxt[0])
        labels.append({"at": at, "to": to, "text": text})

    logo = catalog.get("logo")
    own_logo = (plan.get("brand") or {}).get("logo")          # a logo file the person gave, when the site gave none
    if own_logo:
        lp = Path(str(own_logo)).expanduser()
        lp = lp if lp.is_absolute() else work / lp
        if lp.is_file():
            logo = {"file": str(lp.resolve()), "chip_bg": (plan.get("brand") or {}).get("logo_bg") or "#FFFFFF"}
        else:
            errors.append(f"brand.logo: no file at {lp}")

    end = plan.get("end") or {}
    if not (end.get("line") or "").strip():
        errors.append("end.line is missing: the end card needs the offer or the next step in a few words")
    hold = float(end.get("hold", 3.5))
    total = q(voice_end + hold)
    timeline = {
        "name": re.sub(r"[^a-z0-9-]+", "-", (plan.get("name") or "short").lower()).strip("-") or "short",
        "voice_end": voice_end, "total": total, "brand": brand, "items": items, "stack": stack, "labels": labels,
        "end": {"at": voice_end, "to": total, "line": (end.get("line") or "").strip(), "sub": end.get("sub", brand["host"]),
                "keyword": (ask or {}).get("keyword", "").upper() if ask else ""},
        "fix": plan.get("fix") or {}, "accent_words": plan.get("accent_words") or [],
        "music": plan.get("music", True), "mood": plan.get("mood", "calm"), "music_level": music_level, "look": look,
        "logo": logo,
    }
    return timeline, errors, warnings


def main():
    if len(sys.argv) != 2:
        die("usage: check_plan.py <work>")
    work = work_dir(sys.argv[1])
    tl, errors, warnings = resolve(work)
    print(f"voice {tl['voice_end']:.2f} s + end card = {tl['total']:.2f} s   accent {tl['brand']['accent']}")
    for i in tl["items"]:
        what = {"title": lambda: f"TITLE  \"{i['text']}\"", "shot": lambda: f"SCREEN {i['shot']} ({i['shot_kind']}, {i['w']}x{i['h']})",
                "points": lambda: f"POINTS {i.get('title') or ''} | " + " / ".join(f"{t or '(picture)'}{' [' + p['shot'] + ']' if p else ''} @{r:.1f}" for t, r, p in zip(i['lines'], i['reveals'], i['pics'])),
                "nameplate": lambda: f"PLATE  \"{' / '.join(' '.join(r) for r in i['rows'])}\"" + (f" + {', '.join(i['tags'])}" if i['tags'] else ""),
                "statement": lambda: f"CARD   \"{i['text']}\"", "ask": lambda: f"ASK    comment {i['keyword']} (typed at {i['type_at']:.1f})"}[i["kind"]]()
        print(f"  {i['at']:6.2f} - {i['to']:6.2f}  {what}")
    for lab in tl["labels"]:
        print(f"  {lab['at']:6.2f} - {lab['to']:6.2f}  label  \"{lab['text']}\"")
    print(f"  {tl['end']['at']:6.2f} - {tl['end']['to']:6.2f}  END    \"{tl['end']['line']}\"")
    ve, t, gaps = tl["voice_end"], 0.0, []
    for a, b in tl["stack"] + [[ve, ve]]:
        gaps.append((a - t, t, a))
        t = b
    up = sum(b - a for a, b in tl["stack"])
    real = sum(i["to"] - i["at"] for i in tl["items"] if i["kind"] == "shot") + \
        sum(p["seconds"] for i in tl["items"] if i["kind"] == "points" for p in i["pics"] if p)
    lg = max(gaps) if gaps else (0, 0, 0)
    print(f"  panel up {up / ve:.0%} of the voice (real screens {real / ve:.0%}); longest face-only stretch {lg[0]:.1f} s ({lg[1]:.1f} to {lg[2]:.1f})")
    for w in warnings:
        print("WARNING:", w)
    for e in errors:
        print("ERROR:", e)
    if errors:
        sys.exit(1)
    save(work / "timeline.json", tl)
    print(f"ok -> {work / 'timeline.json'}")


if __name__ == "__main__":
    main()
