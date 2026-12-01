"""Generate the Runar-Deck cyborg sprite sheets and Steam library art.

The character is the Norfolk Hacker avatar: hooded, silver robot face plate,
single purple cyclops eye, green circuit trim. Everything is drawn from code
(deterministic) so it can be tweaked and regenerated:

    python -m runar_ui.art.make_sprites
"""
import math
import os
import random

import pygame

FRAME = 64
OUT_DIR = os.path.join(os.path.dirname(__file__), "out")
FRAMES = {"idle": 8, "scan": 8, "attack": 6, "loot": 8, "paused": 4, "offline": 6}

BG = (12, 10, 29)
GREEN = (57, 255, 20)
PURPLE = (176, 38, 255)
WHITE = (255, 255, 255)
HOOD = (42, 10, 74)
SHADOW = (6, 5, 15)
PLATE = (192, 196, 208)
PLATE_DARK = (138, 143, 160)

HOOD_PTS = [(12, 63), (10, 32), (16, 14), (25, 6), (32, 4), (39, 6), (48, 14), (54, 32), (52, 63)]
PLATE_PTS = [(21, 22), (43, 22), (43, 42), (37, 52), (27, 52), (21, 42)]
TRIM = ([(15, 38), (19, 38), (19, 50), (17, 52)], [(49, 38), (45, 38), (45, 50), (47, 52)])


def _lerp(a, b, t):
    return tuple(int(round(x + (y - x) * t)) for x, y in zip(a, b))


def _new():
    return pygame.Surface((FRAME, FRAME), pygame.SRCALPHA)


def draw_base(s, plate=PLATE, plate_dark=PLATE_DARK, eye=PURPLE, core=WHITE, eye_r=5, eye_dx=0, trim=GREEN):
    pygame.draw.polygon(s, HOOD, HOOD_PTS)
    pygame.draw.polygon(s, PURPLE, HOOD_PTS, 1)
    pygame.draw.ellipse(s, SHADOW, pygame.Rect(17, 14, 30, 42))
    pygame.draw.polygon(s, plate, PLATE_PTS)
    pygame.draw.polygon(s, plate_dark, PLATE_PTS, 1)
    for y in (45, 47, 49):
        pygame.draw.line(s, plate_dark, (27, y), (37, y))
    pygame.draw.line(s, plate_dark, (32, 23), (32, 26))
    for pts in TRIM:
        pygame.draw.lines(s, trim, False, pts)
        x, y = pts[-1]
        s.fill(trim, pygame.Rect(x - 1, y, 2, 2))
    cx, cy = 32 + eye_dx, 33
    pygame.draw.circle(s, SHADOW, (cx, cy), eye_r + 2)
    if eye is not None:
        pygame.draw.circle(s, eye, (cx, cy), eye_r)
    if core is not None:
        pygame.draw.circle(s, core, (cx, cy), max(1, eye_r // 2))


def frame_idle(i, n):
    t = (math.sin(2 * math.pi * i / n) + 1) / 2
    s = _new()
    draw_base(s, eye=_lerp((110, 20, 170), PURPLE, t), core=_lerp(PURPLE, WHITE, t), eye_r=4 + round(t))
    return s


def frame_scan(i, n):
    s = _new()
    draw_base(s, eye_dx=round(2 * math.sin(2 * math.pi * i / n)))
    y = 22 + (i * 30) // n
    pygame.draw.line(s, GREEN, (21, y), (43, y))
    return s


def frame_attack(i, n):
    s = _new()
    hot = i % 2 == 1
    draw_base(s, eye=WHITE if hot else PURPLE, core=PURPLE if hot else WHITE, eye_r=5 + (1 if hot else 0))
    rng = random.Random(1000 + i)
    for _ in range(3):
        y = rng.randrange(8, 58)
        h = min(rng.randrange(2, 5), FRAME - y)
        dx = rng.choice((-4, -3, -2, 2, 3, 4))
        band = s.subsurface(pygame.Rect(0, y, FRAME, h)).copy()
        s.fill((0, 0, 0, 0), pygame.Rect(0, y, FRAME, h))
        s.blit(band, (dx, y))
    return s


def frame_loot(i, n):
    s = _new()
    draw_base(s, eye=GREEN, core=WHITE)
    rng = random.Random(7)
    for _ in range(10):
        x = rng.randrange(14, 50)
        y = 36 + ((rng.randrange(0, 24) + i * 3) % 28)
        s.fill(GREEN, pygame.Rect(x, y, 1, 2))
    return s


def frame_paused(i, n):
    s = _new()
    eye = (100, 30, 150) if i == n - 1 else (74, 16, 112)
    draw_base(s, plate=(122, 127, 140), plate_dark=(80, 84, 96), eye=eye, core=None, trim=(20, 90, 8))
    return s


def frame_offline(i, n):
    s = _new()
    draw_base(s, plate=(90, 92, 100), plate_dark=(60, 62, 70), eye=None, core=None, trim=(30, 60, 30))
    rng = random.Random(500 + i)
    for _ in range(220):
        x, y = rng.randrange(FRAME), rng.randrange(FRAME)
        if s.get_at((x, y)).a:
            v = rng.randrange(40, 200)
            s.set_at((x, y), (v, v, v, 255))
    return s


FRAME_FNS = {"idle": frame_idle, "scan": frame_scan, "attack": frame_attack,
             "loot": frame_loot, "paused": frame_paused, "offline": frame_offline}


def _font(size):
    return pygame.font.Font(pygame.font.match_font("dejavusansmono", bold=True), size)


def _synthwave(w, h):
    s = pygame.Surface((w, h))
    horizon = int(h * 0.62)
    for y in range(horizon):
        s.fill(_lerp(BG, (48, 10, 80), y / max(1, horizon)), pygame.Rect(0, y, w, 1))
    s.fill(BG, pygame.Rect(0, horizon, w, h - horizon))
    grid = (90, 20, 140)
    for k in range(1, 18):
        y = horizon + int((h - horizon) * (k / 18) ** 2)
        pygame.draw.line(s, grid, (0, y), (w, y))
    for k in range(-10, 11):
        pygame.draw.line(s, grid, (w // 2, horizon), (w // 2 + k * w // 10, h))
    pygame.draw.line(s, GREEN, (0, horizon), (w, horizon), 2)
    return s


def _cyborg(px):
    return pygame.transform.scale(frame_idle(2, 8), (px, px))


def _title(text, size):
    return _font(size).render(text, True, GREEN)


def make_art(out_dir):
    written = []

    def save(surf, name):
        path = os.path.join(out_dir, name)
        pygame.image.save(surf, path)
        written.append(path)

    cap = _synthwave(600, 900)
    cap.blit(_cyborg(480), (60, 120))
    t = _title("RUNAR-DECK", 72)
    cap.blit(t, t.get_rect(center=(300, 720)))
    save(cap, "capsule.png")

    head = _synthwave(920, 430)
    head.blit(_cyborg(320), (40, 55))
    t = _title("RUNAR-DECK", 80)
    head.blit(t, t.get_rect(midleft=(390, 215)))
    save(head, "header.png")

    hero = _synthwave(1920, 620)
    hero.blit(_cyborg(500), (1300, 60))
    save(hero, "hero.png")

    logo = pygame.Surface((800, 200), pygame.SRCALPHA)
    t = _title("RUNAR-DECK", 110)
    logo.blit(t, t.get_rect(center=(400, 100)))
    save(logo, "logo.png")

    icon = pygame.Surface((256, 256), pygame.SRCALPHA)
    icon.blit(_cyborg(256), (0, 0))
    save(icon, "icon.png")
    return written


def generate(out_dir=OUT_DIR):
    pygame.font.init()
    os.makedirs(out_dir, exist_ok=True)
    written = []
    for anim, n in FRAMES.items():
        sheet = pygame.Surface((FRAME * n, FRAME), pygame.SRCALPHA)
        for i in range(n):
            sheet.blit(FRAME_FNS[anim](i, n), (i * FRAME, 0))
        path = os.path.join(out_dir, f"cyborg_{anim}.png")
        pygame.image.save(sheet, path)
        written.append(path)
    written += make_art(out_dir)
    return written


if __name__ == "__main__":
    for p in generate():
        print(p)
