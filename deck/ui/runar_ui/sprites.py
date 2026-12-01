"""Sprite helpers: recolour 1-bit e-paper PNGs, nearest-neighbour fit, neon glow,
and the cyborg sprite bank. pygame.transform.scale is nearest-neighbour."""
import io
import os

import pygame

DEFAULT_ART_DIR = os.path.join(os.path.dirname(__file__), "art", "out")
ANIM_FPS = {"idle": 4, "scan": 8, "attack": 12, "loot": 8, "paused": 2, "offline": 12}


def recolor_1bit(png: bytes, ink, paper):
    try:
        img = pygame.image.load(io.BytesIO(png))
    except (pygame.error, ValueError):
        return None
    w, h = img.get_size()
    rgb = pygame.Surface((w, h), 0, 24)
    rgb.blit(img, (0, 0))
    data = pygame.image.tobytes(rgb, "RGB")
    out = bytearray(len(data))
    ink_b, paper_b = bytes(ink), bytes(paper)
    for i in range(0, len(data), 3):
        lum = data[i] * 3 + data[i + 1] * 6 + data[i + 2]  # 0..2550
        out[i:i + 3] = ink_b if lum < 1275 else paper_b
    return pygame.image.frombytes(bytes(out), (w, h), "RGB")


def fit_nearest(surf, max_w: int, max_h: int):
    w, h = surf.get_size()
    if w <= max_w and h <= max_h:
        k = max(1, min(max_w // w, max_h // h))
        return pygame.transform.scale(surf, (w * k, h * k))
    r = min(max_w / w, max_h / h)
    return pygame.transform.scale(surf, (max(1, int(w * r)), max(1, int(h * r))))


def glow(surf, color, radius: int = 8, alpha: int = 110):
    w, h = surf.get_size()
    pad = radius * 2
    sil = pygame.mask.from_surface(surf).to_surface(setcolor=(*color, 255), unsetcolor=(0, 0, 0, 0))
    big = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    big.blit(sil, (pad, pad))
    small = pygame.transform.smoothscale(big, (max(1, big.get_width() // radius), max(1, big.get_height() // radius)))
    out = pygame.transform.smoothscale(small, big.get_size())
    out.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
    return out


class SpriteBank:
    def __init__(self, art_dir: str = DEFAULT_ART_DIR, frame: int = 64):
        self.frames = {}
        for name in ANIM_FPS:
            sheet = pygame.image.load(os.path.join(art_dir, f"cyborg_{name}.png"))
            n = sheet.get_width() // frame
            self.frames[name] = [sheet.subsurface(pygame.Rect(i * frame, 0, frame, frame)).copy() for i in range(n)]

    def frame(self, anim: str, now: float):
        frames = self.frames.get(anim) or self.frames["idle"]
        return frames[int(now * ANIM_FPS.get(anim, 6)) % len(frames)]
