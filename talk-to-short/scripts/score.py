#!/usr/bin/env python3
"""Read a filled SCORES.md and say whether the cut passes its gates.

    score.py <review folder or SCORES.md>

Exit 0 = pass, 1 = fail (fix and render again), 2 = the sheet is not filled in yet.
Gates: weighted average 7.0, every category 6.0, hook 7.5, weakest beat 7.0,
end card 8.0, and every measured check in checks.json.
"""
import json
import re
import sys
from pathlib import Path

GATES = {"weighted": 7.0, "hook": 7.5, "beat": 7.0, "end_card": 8.0}
ROW = re.compile(r"^\|\s*([A-Za-z ]+?)\s*\|\s*(\d+)%\s*\|\s*(\d+)\s*\|\s*([0-9]+(?:\.[0-9]+)?)\s*\|", re.M)
LINE = {"hook": re.compile(r"Hook \(0-10 s\) score:\s*([0-9]+(?:\.[0-9]+)?)"),
        "beat": re.compile(r"Weakest beat score:\s*([0-9]+(?:\.[0-9]+)?)"),
        "end_card": re.compile(r"End card score:\s*([0-9]+(?:\.[0-9]+)?)")}


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    p = Path(sys.argv[1]).expanduser()
    sheet = p / "SCORES.md" if p.is_dir() else p
    text = sheet.read_text(encoding="utf-8")
    rows = ROW.findall(text)
    if len(rows) < 8:
        print(f"not filled in: {len(rows)} of 8 categories have a score")
        return 2
    ok = True
    weighted = sum(int(w) * float(s) for _, w, _, s in rows) / sum(int(w) for _, w, _, _ in rows)
    for cat, w, mn, s in rows:
        low = float(s) < float(mn)
        ok &= not low
        print(f"{cat:24} {w + '%':>5} {float(s):5.1f}{'   below the minimum of ' + mn if low else ''}")
    res = weighted >= GATES["weighted"]
    ok &= res
    print(f"\nweighted average {weighted:.2f} (gate {GATES['weighted']}) {'PASS' if res else 'FAIL'}")
    for key, rx in LINE.items():
        m = rx.search(text)
        if not m:
            print(f"{key}: not filled in")
            return 2
        v = float(m.group(1))
        res = v >= GATES[key]
        ok &= res
        print(f"{key:9} {v:.1f} (gate {GATES[key]}) {'PASS' if res else 'FAIL'}")
    checks = sheet.parent / "checks.json"
    if checks.exists():
        for name, good in json.loads(checks.read_text(encoding="utf-8")).get("pass", {}).items():
            ok &= bool(good)
            print(f"{'PASS' if good else 'FAIL'}: {name}")
    print("\nVERDICT:", "PASS: show it to the owner" if ok else "FAIL: work through the fix list, render the next version, review again")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
