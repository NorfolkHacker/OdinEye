import os

import pygame

from runar_ui.art.make_sprites import FRAME, FRAMES, generate


def test_generate_writes_all_files(tmp_path):
    paths = generate(str(tmp_path))
    names = {os.path.basename(p) for p in paths}
    for anim in ("idle", "scan", "attack", "loot", "paused", "offline"):
        assert f"cyborg_{anim}.png" in names
    assert {"capsule.png", "header.png", "hero.png", "logo.png", "icon.png"} <= names


def test_sheet_sizes_and_frames_differ(tmp_path):
    generate(str(tmp_path))
    for anim, n in FRAMES.items():
        sheet = pygame.image.load(str(tmp_path / f"cyborg_{anim}.png"))
        assert sheet.get_size() == (FRAME * n, FRAME)
    idle = pygame.image.load(str(tmp_path / "cyborg_idle.png"))
    f0 = pygame.image.tobytes(idle.subsurface((0, 0, FRAME, FRAME)), "RGBA")
    f2 = pygame.image.tobytes(idle.subsurface((2 * FRAME, 0, FRAME, FRAME)), "RGBA")
    assert f0 != f2  # it actually animates


def test_art_sizes(tmp_path):
    generate(str(tmp_path))
    want = {"capsule.png": (600, 900), "header.png": (920, 430), "hero.png": (1920, 620),
            "logo.png": (800, 200), "icon.png": (256, 256)}
    for name, size in want.items():
        assert pygame.image.load(str(tmp_path / name)).get_size() == size


def test_deterministic(tmp_path):
    generate(str(tmp_path / "a"))
    generate(str(tmp_path / "b"))
    a = (tmp_path / "a" / "cyborg_attack.png").read_bytes()
    b = (tmp_path / "b" / "cyborg_attack.png").read_bytes()
    assert a == b


def test_committed_art_is_present():
    out = os.path.join(os.path.dirname(__file__), "..", "runar_ui", "art", "out")
    for anim in FRAMES:
        assert os.path.exists(os.path.join(out, f"cyborg_{anim}.png")), "run python -m runar_ui.art.make_sprites"
