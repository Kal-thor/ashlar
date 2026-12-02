#!/usr/bin/env python3
"""Regression benchmark: regenerate the hand-tuned (Opus) themes from their
wallpapers and measure how close the rules get. Run after changing derive.py.

  calibrate.py            numbers only
  calibrate.py --render   also writes $TMPDIR/ktheme/calibrate.png (left: hand-tuned, right: generated)
"""
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from analyze import analyze  # noqa: E402
from colorlib import delta_e  # noqa: E402
from derive import build_entry  # noqa: E402
from ktheme import DATA, SCRATCH, build_mod  # noqa: E402
from lint import report  # noqa: E402

# the accent each hand-tuned theme chose, expressed as a ktheme --accent value
PICKS = {"mistwood": None, "eclipse": "crimson", "beast": None, "ember": "2", "hunt": "bone"}
KEYS = ["header", "view", "window", "button", "fg", "fg_inactive", "accent", "accent_fg", "hover", "link",
        "visited", "negative", "neutral", "positive", "term_bg"]


def main():
    render = "--render" in sys.argv
    data = json.loads((DATA / "themes.json").read_text())
    hand = [t for t in data["themes"] if t["id"] in PICKS]
    b = build_mod() if render else None
    SCRATCH.mkdir(parents=True, exist_ok=True)
    rows, total = [], []
    for t in hand:
        e = build_entry(analyze(os.path.expanduser(t["wallpaper"])), tid="gen-" + t["id"], name=t["name"] + " (generated)",
                        description="", wallpaper=t["wallpaper"], accent=PICKS[t["id"]])
        des = [delta_e(t[k], e[k]) for k in KEYS] + [delta_e(x, y) for x, y in zip(t["term"], e["term"])]
        mean = sum(des) / len(des)
        total.append(mean)
        _, s_hand, _ = report(t)
        ok, s_gen, _ = report(e)
        worst = sorted(zip(des, KEYS + [f"term{i}" for i in range(16)]), reverse=True)[:3]
        print(f"{t['id']:9} mean dE {mean:4.1f}  lint hand {s_hand:3} gen {s_gen:3}{'' if ok else ' FAIL'}  "
              f"worst: {', '.join(f'{k} {d:.0f}' for d, k in worst)}")
        if render:
            for tag, th in (("hand", t), ("gen", e)):
                png = SCRATCH / f"cal-{t['id']}-{tag}.png"
                b.render_preview(th, png, w=1200, h=750)
                rows.append(str(png))
    print(f"overall mean dE {sum(total) / len(total):.1f}  (OKLab x100: <2 identical, 2-5 close, >10 different)")
    if render:
        out = SCRATCH / "calibrate.png"
        subprocess.run(["magick", "montage", *rows, "-tile", "2x", "-geometry", "720x450+4+4", "-background", "#000",
                        str(out)], check=True)
        print("image:", out)


if __name__ == "__main__":
    main()
