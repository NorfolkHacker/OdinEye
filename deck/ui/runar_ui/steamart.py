"""Copy Runar-Deck's library art into Steam's grid folder for the non-Steam shortcut.

Steam names grid files after the shortcut's 32-bit appid, which lives in the
binary VDF file userdata/<user>/config/shortcuts.vdf.

    python -m runar_ui.steamart --steam-root ~/.local/share/Steam --name Runar-Deck
"""
import argparse
import os
import shutil
import sys
from pathlib import Path

DEFAULT_ART_DIR = os.path.join(os.path.dirname(__file__), "art", "out")
ART = {"capsule.png": "{id}p.png", "header.png": "{id}.png", "hero.png": "{id}_hero.png", "logo.png": "{id}_logo.png"}


def parse_binary_vdf(data: bytes) -> dict:
    pos = 0

    def cstr():
        nonlocal pos
        end = data.index(b"\x00", pos)
        s = data[pos:end].decode("utf-8", "replace")
        pos = end + 1
        return s

    def read_map():
        nonlocal pos
        out = {}
        while True:
            t = data[pos]
            pos += 1
            if t == 0x08:
                return out
            key = cstr()
            if t == 0x00:
                out[key] = read_map()
            elif t == 0x01:
                out[key] = cstr()
            elif t == 0x02:
                out[key] = int.from_bytes(data[pos:pos + 4], "little", signed=True)
                pos += 4
            elif t == 0x07:
                out[key] = int.from_bytes(data[pos:pos + 8], "little")
                pos += 8
            else:
                raise ValueError(f"unknown VDF type {t:#x} at {pos - 1}")

    return read_map()


def find_shortcut_appid(vdf: dict, name: str):
    for entry in (vdf.get("shortcuts") or {}).values():
        if not isinstance(entry, dict):
            continue
        lower = {k.lower(): v for k, v in entry.items()}
        if lower.get("appname") == name and isinstance(lower.get("appid"), int):
            return lower["appid"] & 0xFFFFFFFF
    return None


def _shortcut_grid_dirs(steam_root, name):
    """Yield (grid_dir, appid) for each userdata/<user> whose shortcuts.vdf has the shortcut."""
    for vdf_path in sorted(Path(steam_root, "userdata").glob("*/config/shortcuts.vdf")):
        try:
            appid = find_shortcut_appid(parse_binary_vdf(vdf_path.read_bytes()), name)
        except (OSError, ValueError, IndexError, RecursionError):
            continue
        if appid is None:
            continue
        yield vdf_path.parent / "grid", appid


def install_art(steam_root, name, art_dir=DEFAULT_ART_DIR):
    written = []
    for grid, appid in _shortcut_grid_dirs(steam_root, name):
        grid.mkdir(exist_ok=True)
        for src, pattern in ART.items():
            dst = grid / pattern.format(id=appid)
            shutil.copyfile(Path(art_dir) / src, dst)
            written.append(dst)
    return written


def remove_art(steam_root, name) -> list:
    removed = []
    for grid, appid in _shortcut_grid_dirs(steam_root, name):
        for pattern in ART.values():
            dst = grid / pattern.format(id=appid)
            if dst.exists():
                dst.unlink()
                removed.append(dst)
    return removed


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Install Runar-Deck Steam library art")
    ap.add_argument("--steam-root", default=os.path.expanduser("~/.local/share/Steam"))
    ap.add_argument("--name", default="Runar-Deck")
    ap.add_argument("--art-dir", default=DEFAULT_ART_DIR)
    ap.add_argument("--remove", action="store_true", help="delete the grid art instead of installing it")
    a = ap.parse_args(argv)
    if a.remove:
        for p in remove_art(a.steam_root, a.name):
            print(p)
        return 0
    written = install_art(a.steam_root, a.name, a.art_dir)
    for p in written:
        print(p)
    if not written:
        print(f"No Steam shortcut named {a.name!r} found under {a.steam_root}/userdata", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
