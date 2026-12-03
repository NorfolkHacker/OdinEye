#!/usr/bin/env python3
"""Runar-Deck theme for Ragnar's web dashboard: black, purple and green, like
the Game Mode UI, with the cyborg in place of the Viking icon.

Run by ragnar-entry.sh on every container start, against the container's own
copy of /opt/ragnar/web (the image is untouched, so upstream updates still
apply). Colours are swapped by value in the CSS, the pages and their scripts:
Tailwind slate/gray become the UI's purple-blacks, sky/blue/cyan (Ragnar's own
accent) become purple, green/emerald become the UI's neon green. Amber and red
stay as they are: they mean warning and danger, as in the Game Mode UI.

Usage: ragnar-theme.py WEB_DIR ICON_PNG
"""
import re
import shutil
import sys
from pathlib import Path

# Target scales, 50..950, built around deck/ui/runar_ui/config.py PALETTE.
DARK = [(245, 243, 255), (235, 232, 255), (226, 223, 250), (205, 200, 240), (169, 163, 214),
        (104, 96, 170), (66, 58, 128), (46, 40, 98), (20, 17, 48), (12, 10, 29), (6, 5, 16)]
PURPLE = [(250, 240, 255), (243, 224, 255), (230, 190, 255), (214, 150, 255), (196, 100, 255),
          (176, 38, 255), (150, 25, 225), (120, 18, 185), (92, 14, 145), (66, 10, 105), (40, 6, 66)]
GREEN = [(242, 255, 238), (225, 255, 215), (190, 255, 170), (140, 255, 110), (90, 255, 60),
         (57, 255, 20), (45, 210, 16), (34, 160, 12), (24, 115, 9), (16, 80, 6), (9, 46, 3)]

# Tailwind v3 source scales, 50..950.
TAILWIND = {
    "slate": "f8fafc f1f5f9 e2e8f0 cbd5e1 94a3b8 64748b 475569 334155 1e293b 0f172a 020617",
    "gray": "f9fafb f3f4f6 e5e7eb d1d5db 9ca3af 6b7280 4b5563 374151 1f2937 111827 030712",
    "sky": "f0f9ff e0f2fe bae6fd 7dd3fc 38bdf8 0ea5e9 0284c7 0369a1 075985 0c4a6e 082f49",
    "blue": "eff6ff dbeafe bfdbfe 93c5fd 60a5fa 3b82f6 2563eb 1d4ed8 1e40af 1e3a8a 172554",
    "cyan": "ecfeff cffafe a5f3fc 67e8f9 22d3ee 06b6d4 0891b2 0e7490 155e75 164e63 083344",
    "green": "f0fdf4 dcfce7 bbf7d0 86efac 4ade80 22c55e 16a34a 15803d 166534 14532d 052e16",
    "emerald": "ecfdf5 d1fae5 a7f3d0 6ee7b7 34d399 10b981 059669 047857 065f46 064e3b 022c22",
}
TARGET = {"slate": DARK, "gray": DARK, "sky": PURPLE, "blue": PURPLE, "cyan": PURPLE,
          "green": GREEN, "emerald": GREEN}

# Ragnar's older stylesheet: Viking orange, greys and greens.
LEGACY = {"e99f00": PURPLE[5], "ee9025": PURPLE[5], "90dda7": GREEN[4], "2a2a2a": DARK[8],
          "444444": DARK[7], "0a0909": DARK[9], "136d00": GREEN[7], "7c3aed": PURPLE[6]}


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


COLOURS = {}
for name, scale in TAILWIND.items():
    for src, dst in zip(scale.split(), TARGET[name]):
        COLOURS[_rgb(src)] = dst
for src, dst in LEGACY.items():
    COLOURS[_rgb(src)] = dst
# Every target must be left alone by a second pass.
assert not set(COLOURS) & set(COLOURS.values()), "a target colour is also a source"

RGB_RE = re.compile(r"(rgba?\(\s*)(\d{1,3})(\s*,\s*|\s+)(\d{1,3})(\s*,\s*|\s+)(\d{1,3})")
HEX_RE = re.compile(r"#([0-9a-fA-F]{6})(?![0-9a-zA-Z])")


def recolour(text):
    def rgb(m):
        new = COLOURS.get((int(m[2]), int(m[4]), int(m[6])))
        if new is None:
            return m[0]
        return f"{m[1]}{new[0]}{m[3]}{new[1]}{m[5]}{new[2]}"

    def hexc(m):
        new = COLOURS.get(_rgb(m[1].lower()))
        return m[0] if new is None else "#%02x%02x%02x" % new

    return HEX_RE.sub(hexc, RGB_RE.sub(rgb, text))


def main(web, icon):
    web, icon = Path(web), Path(icon)
    files = [*web.glob("*.html"), *web.glob("css/*.css"), *web.glob("scripts/*.js")]
    changed = 0
    for f in files:
        s = f.read_text(encoding="utf-8", errors="surrogateescape")
        t = recolour(s)
        if t != s:
            f.write_text(t, encoding="utf-8", errors="surrogateescape")
            changed += 1
    for name in ("ragnar.ico", "ragnar_female.png", "favicon.ico"):
        shutil.copyfile(icon, web / "images" / name)
    print(f"[deck] theme: recoloured {changed} of {len(files)} web files, cyborg icon in place")


if __name__ == "__main__":
    main(*sys.argv[1:3])
