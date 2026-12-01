"""Pure drawing: (surface, ViewModel, Assets, now) -> pixels. No I/O, no state
changes. Layout is fixed for 1280x800 (spec section 5)."""
import math

import pygame

from . import sprites
from .config import PALETTE as P
from .freshness import Freshness

W, H = 1280, 800
TITLE_H = 48
BAR_Y = 712
VIEW_TITLES = {"split": "SPLIT", "ragnar": "RAGNAR", "pwn": "PWNAGOTCHI", "loot": "LOOT", "raw": "RAW SCREEN"}
FRESH_COLOR = {Freshness.LIVE: P["green"], Freshness.STALE: P["amber"], Freshness.OFFLINE: P["red"]}


class Assets:
    def __init__(self, bank):
        self.bank = bank
        self._fonts = {}
        self._recolor = {}
        self._glow = {}
        self._font_path = pygame.font.match_font("dejavusansmono")

    def font(self, size):
        f = self._fonts.get(size)
        if f is None:
            f = pygame.font.Font(self._font_path, size)
            self._fonts[size] = f
        return f

    def recolored(self, png, ink, paper):
        key = (hash(png), ink, paper)
        if key not in self._recolor:
            if len(self._recolor) > 8:
                self._recolor.clear()
            self._recolor[key] = sprites.recolor_1bit(png, ink, paper)
        return self._recolor[key]

    def glow_for(self, key, surf, color):
        k = (key, color)
        if k not in self._glow:
            if len(self._glow) > 64:
                self._glow.clear()
            self._glow[k] = sprites.glow(surf, color)
        return self._glow[k]


# ---- small helpers ------------------------------------------------------

def _clean(s):
    """Drop NUL and other control characters: font.render raises on NUL, and
    backend strings (says, SSIDs, toasts) are not ours to trust."""
    return "".join(ch for ch in s if ch.isprintable())


def text(surf, assets, s, pos, size=20, color=None, anchor="topleft"):
    img = assets.font(size).render(_clean(s), True, color or P["text"])
    r = img.get_rect(**{anchor: pos})
    surf.blit(img, r)
    return r


def wrap(assets, s, size, width):
    font = assets.font(size)
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if font.size(trial)[0] <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def panel(surf, assets, rect, title, color):
    pygame.draw.rect(surf, P["panel"], rect, border_radius=10)
    pygame.draw.rect(surf, color, rect, 2, border_radius=10)
    text(surf, assets, title, (rect.x + 16, rect.y + 12), 22, color)


def fmt_age(seconds):
    if seconds is None:
        return ""
    s = int(seconds)
    if s < 60:
        return f"{s}s ago"
    if s < 3600:
        return f"{s // 60}m ago"
    return f"{s // 3600}h ago"


def scope_label(pwn):
    if pwn is None:
        return "PWN ?", P["muted"]
    if not pwn.allowlist:
        return "PWN PASSIVE", P["green"]
    return f"PWN SCOPED: {len(pwn.allowlist)} targets", P["purple"]


HINT_MAX = 48


def ragnar_scope_label(scope):
    if scope is None:
        return "RAGNAR OUT OF SCOPE (no check)", P["red"]
    if scope.file_state == "missing":
        return "SCOPE FILE MISSING", P["red"]
    if scope.file_state == "broken":
        return "SCOPE FILE BROKEN", P["red"]
    if scope.in_scope:
        return f"RAGNAR IN SCOPE: {_clean(str(scope.matched))}", P["green"]
    return f"RAGNAR OUT OF SCOPE ({_clean(scope.ssid or '') or 'no Wi-Fi'})", P["red"]


def ragnar_scope_hint(scope):
    if scope is None or scope.in_scope:
        return None
    if scope.file_state in ("missing", "broken"):
        return "edit ~/runar-deck/scope.json (Desktop Mode)"
    hint = f"scope: {_clean(scope.reason)}"
    return hint if len(hint) <= HINT_MAX else hint[:HINT_MAX - 3] + "..."


def since_text(since):
    return "since " + since[:16].replace("T", " ")


def stopped_title(vm):
    if vm.stop_since and not vm.stop_report:
        return "EMERGENCY STOP: STILL ACTIVE"
    return "EMERGENCY STOP: ALL STOPPED"


def fresh_note(surf, assets, rect, fresh, error, age, offline_default):
    pos = (rect.x + 24, rect.bottom - 40)
    if fresh is Freshness.STALE:
        text(surf, assets, f"stale: last update {int(age or 0)}s ago", pos, 18, P["amber"])
    elif fresh is Freshness.OFFLINE:
        text(surf, assets, error or offline_default, pos, 18, P["red"])
    elif error:
        text(surf, assets, error, pos, 18, P["amber"])


# ---- panels -------------------------------------------------------------

def draw_ragnar_panel(surf, rect, vm, assets, now, big):
    r = vm.ragnar
    ssid = r.current_ssid if r and r.current_ssid else "no Wi-Fi"
    panel(surf, assets, rect, f"RAGNAR  wlan0 · {ssid}", P["green"])
    size = 512 if big else 320
    frame = assets.bank.frame(vm.anim.value, now)
    spr = pygame.transform.scale(frame, (size, size))
    sx, sy = rect.x + 24, rect.y + 56
    g = assets.glow_for((id(frame), size), spr, P["purple"])
    surf.blit(g, g.get_rect(center=(sx + size // 2, sy + size // 2)))
    surf.blit(spr, (sx, sy))

    if big:
        tx, ty = sx + size + 40, sy
        tw = rect.right - tx - 24
    else:
        tx, ty = sx + size + 24, sy + 16
        tw = rect.right - tx - 16
    says = r.says if r else ""
    for i, line in enumerate(wrap(assets, f'"{says}"', 20, tw)[:8] if says else []):
        text(surf, assets, line, (tx, ty + i * 26), 20, P["text"])

    status_x = tx if big else sx
    status_y = ty + 8 * 26 + 24 if big else sy + size + 16
    text(surf, assets, (r.status if r and r.status else "-"), (status_x, status_y), 30, P["purple"])
    if r:
        stats = [("targets", r.target_count), ("ports", r.port_count), ("vulns", r.vulnerability_count),
                 ("creds", r.credential_count), ("loot", r.data_count), ("LVL", r.level)]
        for i, (k, v) in enumerate(stats):
            cx = status_x + (i % 3) * 180
            cy = status_y + 48 + (i // 3) * 34
            text(surf, assets, k, (cx, cy), 18, P["muted"])
            text(surf, assets, str(v), (cx + 96, cy), 18, P["green"])
    hint = ragnar_scope_hint(vm.scope)
    if hint:
        text(surf, assets, hint, (status_x, status_y + 124), 18, P["muted"])
    fresh_note(surf, assets, rect, vm.ragnar_fresh, vm.ragnar_error, vm.ragnar_age, "Ragnar unreachable (:8000)")


def draw_pwn_panel(surf, rect, vm, assets, big):
    p = vm.pwn
    panel(surf, assets, rect, "PWNAGOTCHI  mon0", P["purple"])
    area = pygame.Rect(rect.x + 24, rect.y + 56, rect.w - 48, 360 if big else 300)
    face = assets.recolored(p.face_png, P["green"], P["panel"]) if p and p.face_png else None
    if face is not None:
        img = sprites.fit_nearest(face, area.w, area.h)
        surf.blit(img, img.get_rect(center=area.center))
    else:
        text(surf, assets, "no face yet", area.center, 22, P["muted"], "center")
    x, y = rect.x + 24, area.bottom + 24
    if p:
        aps = "?" if p.ap_count is None else str(p.ap_count)
        hs = "?" if p.handshake_count is None else str(p.handshake_count)
        text(surf, assets, f"APs {aps}", (x, y), 26, P["green"])
        text(surf, assets, f"HS {hs}", (x + 200, y), 26, P["green"])
        label, color = scope_label(p)
        text(surf, assets, label, (x, y + 40), 20, color)
        recon = {True: "recon ON", False: "recon OFF", None: "recon ?"}[p.recon_running]
        text(surf, assets, recon, (x, y + 72), 20, P["muted"])
        if p.latest_handshake:
            text(surf, assets, f"last: {p.latest_handshake}  {fmt_age(p.latest_handshake_age)}", (x, y + 104), 18, P["text"])
    fresh_note(surf, assets, rect, vm.pwn_fresh, vm.pwn_error, vm.pwn_age, "Pwnagotchi not running")


def draw_loot(surf, vm, assets):
    left = pygame.Rect(16, 60, 500, 640)
    right = pygame.Rect(532, 60, 732, 640)
    panel(surf, assets, left, "RAGNAR LOOT", P["green"])
    r = vm.ragnar
    rows = [("credentials", r.credential_count), ("files/data", r.data_count),
            ("vulns", r.vulnerability_count), ("targets", r.target_count)] if r else []
    for i, (k, v) in enumerate(rows):
        y = left.y + 64 + i * 64
        text(surf, assets, k, (left.x + 24, y + 8), 24, P["muted"])
        text(surf, assets, str(v), (left.right - 24, y), 40, P["green"], "topright")
    panel(surf, assets, right, "HANDSHAKES", P["purple"])
    names = vm.pwn.handshakes[:20] if vm.pwn else ()
    if not names:
        text(surf, assets, "none yet", (right.x + 24, right.y + 56), 20, P["muted"])
    for i, n in enumerate(names):
        text(surf, assets, n, (right.x + 24, right.y + 56 + i * 28), 18, P["text"])


def draw_raw(surf, vm, assets):
    area = pygame.Rect(16, 60, 1248, 640)
    panel(surf, assets, area, "RAGNAR screen.png (raw)", P["muted"])
    png = vm.ragnar.screen_png if vm.ragnar else None
    img = assets.recolored(png, P["green"], P["panel"]) if png else None
    if img is not None:
        inner = area.inflate(-48, -96)
        fitted = sprites.fit_nearest(img, inner.w, inner.h)
        surf.blit(fitted, fitted.get_rect(center=inner.center))
    else:
        text(surf, assets, "waiting for screen.png ...", area.center, 22, P["muted"], "center")


# ---- chrome and overlays -----------------------------------------------

def draw_title(surf, vm, assets):
    t = assets.font(28).render("RUNAR-DECK", True, P["green"])
    g = assets.glow_for("title", t, P["green"])
    r = t.get_rect(topleft=(16, 8))
    surf.blit(g, g.get_rect(center=r.center))
    surf.blit(t, r)
    text(surf, assets, VIEW_TITLES.get(vm.view, vm.view.upper()), (W // 2, 24), 20, P["purple"], "center")
    text(surf, assets, vm.clock_text, (W - 16, 24), 22, P["text"], "midright")


def draw_bar(surf, vm, assets):
    pygame.draw.rect(surf, P["panel"], pygame.Rect(0, BAR_Y, W, H - BAR_Y))
    pygame.draw.line(surf, P["line"], (0, BAR_Y), (W, BAR_Y), 2)
    r_on = bool(vm.ragnar and vm.ragnar.automation_enabled)
    p_on = bool(vm.pwn and vm.pwn.recon_running)
    hints = [f"[A] Ragnar {'PAUSE' if r_on else 'RESUME'}", f"[B] Pwn {'PAUSE' if p_on else 'RESUME'}",
             "[X] View", "[Y] Scan", "[Start] Menu", "[Select] hold: STOP"]
    x = 16
    for h in hints:
        x = text(surf, assets, h, (x, BAR_Y + 12), 18, P["text"]).right + 22
    y = BAR_Y + 50
    label, color = ragnar_scope_label(vm.scope)
    x = text(surf, assets, label, (16, y), 18, color).right + 24
    label, color = scope_label(vm.pwn)
    x = text(surf, assets, label, (x, y), 18, color).right + 24
    if vm.battery is not None:
        bc = P["red"] if vm.battery < 20 else P["text"]
        x = text(surf, assets, f"BAT {vm.battery}%", (x, y), 18, bc).right + 24
    if not vm.controller:
        text(surf, assets, "no controller", (x, y), 18, P["amber"])
    for i, (lbl, fresh) in enumerate((("R", vm.ragnar_fresh), ("P", vm.pwn_fresh))):
        cx = W - 80 + i * 40
        text(surf, assets, lbl, (cx, BAR_Y + 44), 14, P["muted"], "center")
        pygame.draw.circle(surf, FRESH_COLOR[fresh], (cx, BAR_Y + 66), 10)


def draw_toasts(surf, vm, assets):
    for i, (msg, ok) in enumerate(vm.toasts[-4:]):
        img = assets.font(18).render(_clean(f"{'OK  ' if ok else 'FAIL'}  {msg}"), True, P["text"])
        r = img.get_rect(topright=(W - 28, TITLE_H + 20 + i * 40))
        box = r.inflate(24, 14)
        pygame.draw.rect(surf, P["panel"], box, border_radius=8)
        pygame.draw.rect(surf, P["green"] if ok else P["amber"], box, 2, border_radius=8)
        surf.blit(img, r)


def draw_stopped_banner(surf, vm, assets):
    rect = pygame.Rect(0, TITLE_H, W, 240)
    pygame.draw.rect(surf, (60, 8, 24), rect)
    pygame.draw.rect(surf, P["red"], rect, 4)
    text(surf, assets, stopped_title(vm), (W // 2, TITLE_H + 40), 32, P["red"], "center")
    if not vm.stop_report:
        line = since_text(vm.stop_since) if vm.stop_since else "stopping ..."
        text(surf, assets, line, (80, TITLE_H + 80), 20, P["text"])
    for i, (label, res) in enumerate(vm.stop_report):
        mark, color = ("OK  ", P["green"]) if res.ok else ("FAIL", P["red"])
        text(surf, assets, f"{mark} {label}: {res.message}", (80, TITLE_H + 80 + i * 32), 20, color)
    text(surf, assets, "Start → Resume all", (W // 2, TITLE_H + 212), 22, P["text"], "center")


def draw_hold_ring(surf, vm, assets):
    center = (W // 2, H // 2)
    pygame.draw.circle(surf, P["bg"], center, 120)
    pygame.draw.circle(surf, P["line"], center, 120, 2)
    box = pygame.Rect(0, 0, 200, 200)
    box.center = center
    if vm.hold > 0:
        pygame.draw.arc(surf, P["red"], box, math.pi / 2 - 2 * math.pi * vm.hold, math.pi / 2, 14)
    text(surf, assets, "HOLD", (center[0], center[1] - 14), 28, P["red"], "center")
    text(surf, assets, "STOP", (center[0], center[1] + 22), 20, P["red"], "center")


def draw_menu(surf, vm, assets):
    shade = pygame.Surface((W, H), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 160))
    surf.blit(shade, (0, 0))
    rect = pygame.Rect(0, 0, 520, 120 + len(vm.menu_items) * 56)
    rect.center = (W // 2, H // 2)
    panel(surf, assets, rect, "MENU", P["purple"])
    for i, item in enumerate(vm.menu_items):
        row = pygame.Rect(rect.x + 24, rect.y + 56 + i * 56, rect.w - 48, 48)
        sel = i == vm.menu_index
        if sel:
            pygame.draw.rect(surf, P["purple"], row, 2, border_radius=6)
        disabled = item in vm.menu_disabled
        label = f"{item} (stop running)" if disabled else item
        color = P["muted"] if disabled else (P["green"] if sel else P["text"])
        text(surf, assets, label, (row.x + 16, row.y + 12), 24, color)
    text(surf, assets, "[A] select   [B] back", (rect.centerx, rect.bottom - 28), 18, P["muted"], "center")


def draw_frame(surface, vm, assets, now):
    surface.fill(P["bg"])
    draw_title(surface, vm, assets)
    if vm.view == "split":
        draw_ragnar_panel(surface, pygame.Rect(16, 60, 616, 640), vm, assets, now, big=False)
        draw_pwn_panel(surface, pygame.Rect(648, 60, 616, 640), vm, assets, big=False)
    elif vm.view == "ragnar":
        draw_ragnar_panel(surface, pygame.Rect(16, 60, 1248, 640), vm, assets, now, big=True)
    elif vm.view == "pwn":
        draw_pwn_panel(surface, pygame.Rect(16, 60, 1248, 640), vm, assets, big=True)
    elif vm.view == "loot":
        draw_loot(surface, vm, assets)
    else:
        draw_raw(surface, vm, assets)
    draw_bar(surface, vm, assets)
    if vm.stopped:
        draw_stopped_banner(surface, vm, assets)
    draw_toasts(surface, vm, assets)
    if vm.hold > 0:
        draw_hold_ring(surface, vm, assets)
    if vm.menu_open:
        draw_menu(surface, vm, assets)
