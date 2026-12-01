import io

import pygame

from runar_ui.sprites import ANIM_FPS, SpriteBank, fit_nearest, glow, recolor_1bit

INK, PAPER = (57, 255, 20), (20, 17, 48)


def png_bytes(w=10, h=6):
    s = pygame.Surface((w, h))
    s.fill((255, 255, 255))
    s.fill((0, 0, 0), pygame.Rect(0, 0, 2, 2))
    buf = io.BytesIO()
    pygame.image.save(s, buf, "x.png")
    return buf.getvalue()


def test_recolor_maps_dark_to_ink_light_to_paper():
    out = recolor_1bit(png_bytes(), INK, PAPER)
    assert out.get_size() == (10, 6)
    assert tuple(out.get_at((0, 0)))[:3] == INK
    assert tuple(out.get_at((5, 5)))[:3] == PAPER


def test_recolor_bad_png():
    assert recolor_1bit(b"not a png", INK, PAPER) is None


def test_fit_nearest_integer_upscale_and_downscale():
    s = pygame.Surface((250, 122))
    assert fit_nearest(s, 568, 300).get_size() == (500, 244)
    big = pygame.Surface((1000, 500))
    assert fit_nearest(big, 500, 500).get_size() == (500, 250)


def test_glow_is_larger_and_translucent():
    s = pygame.Surface((20, 20), pygame.SRCALPHA)
    s.fill((255, 255, 255, 255), pygame.Rect(5, 5, 10, 10))
    g = glow(s, (176, 38, 255), radius=4)
    assert g.get_width() > 20 and g.get_height() > 20
    c = g.get_at((g.get_width() // 2, g.get_height() // 2))
    assert 0 < c.a < 255


def test_sprite_bank_loads_committed_sheets():
    bank = SpriteBank()
    assert set(bank.frames) == set(ANIM_FPS)
    assert len(bank.frames["idle"]) == 8
    f = bank.frame("idle", 0.0)
    assert f.get_size() == (64, 64)
    assert bank.frame("idle", 0.0) is not bank.frame("idle", 1.0 / ANIM_FPS["idle"])
    assert bank.frame("nonsense", 0.0).get_size() == (64, 64)  # falls back to idle
