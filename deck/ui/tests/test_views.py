import io
import os
from dataclasses import replace

import pygame
import pytest

from runar_ui.animstate import Anim
from runar_ui.config import PALETTE
from runar_ui.dev import samples
from runar_ui.freshness import Freshness
from runar_ui.model import VIEWS, ViewModel
from runar_ui.ragnar import parse_status
from runar_ui.snapshot import ActionResult, PwnState
from runar_ui.sprites import SpriteBank
from runar_ui.views import Assets, draw_frame, fmt_age, scope_label

OUT = os.path.join(os.path.dirname(__file__), "out")


def face_png():
    s = pygame.Surface((250, 122))
    s.fill((255, 255, 255))
    pygame.draw.circle(s, (0, 0, 0), (125, 61), 30, 4)
    buf = io.BytesIO()
    pygame.image.save(s, buf, "f.png")
    return buf.getvalue()


def base_vm(**kw):
    ragnar = replace(parse_status(samples.RAGNAR_STATUS), screen_png=face_png())
    pwn = PwnState(face_png=face_png(), ap_count=23, recon_running=True, handshake_count=4,
                   latest_handshake="Lab_aabbcc000005.pcap", latest_handshake_age=125.0,
                   handshakes=samples.HANDSHAKES, allowlist=())
    vm = ViewModel(view="split", ragnar=ragnar, ragnar_fresh=Freshness.LIVE, ragnar_error=None, ragnar_age=0.4,
                   pwn=pwn, pwn_fresh=Freshness.LIVE, pwn_error=None, pwn_age=0.7, anim=Anim.SCAN,
                   battery=78, controller=True, stopped=False, stop_report=[], toasts=[], hold=0.0,
                   menu_open=False, menu_items=[], menu_index=0, clock_text="14:32")
    return replace(vm, **kw)


@pytest.fixture(scope="module")
def assets():
    return Assets(SpriteBank())


def render(vm, assets, name):
    surf = pygame.Surface((1280, 800))
    draw_frame(surf, vm, assets, now=1.25)
    os.makedirs(OUT, exist_ok=True)
    pygame.image.save(surf, os.path.join(OUT, f"{name}.png"))
    return surf


@pytest.mark.parametrize("view", VIEWS)
def test_every_view_renders(view, assets):
    s = render(base_vm(view=view), assets, f"view_{view}")
    assert s.get_size() == (1280, 800)
    assert tuple(s.get_at((2, 400)))[:3] == PALETTE["bg"]


def test_offline_and_errors_render(assets):
    vm = base_vm(ragnar=None, ragnar_fresh=Freshness.OFFLINE, ragnar_error="Ragnar unreachable (:8000)",
                 ragnar_age=None, pwn=None, pwn_fresh=Freshness.OFFLINE,
                 pwn_error="No USB Wi-Fi adapter: plug in the AC1L", pwn_age=None, anim=Anim.OFFLINE,
                 battery=None, controller=False)
    for view in VIEWS:
        render(replace(vm, view=view), assets, f"offline_{view}")


def test_overlays_render(assets):
    report = [("Ragnar orchestrator stop", ActionResult(True, "Ragnar pause: done")),
              ("bettercap wifi.recon off", ActionResult(False, "Pwn recon off: bettercap unreachable")),
              ("stop pwnagotchi.service", ActionResult(True, "pwnagotchi.service: stop done"))]
    render(base_vm(stopped=True, stop_report=report, menu_open=True,
                   menu_items=["Resume all", "Open Ragnar dashboard", "Restart pwnagotchi", "Quit"], menu_index=1,
                   toasts=[("Ragnar pause: done", True), ("Pwn recon off: HTTP 500", False)]), assets, "overlays")
    render(base_vm(hold=0.6, ragnar_fresh=Freshness.STALE, ragnar_age=7.0), assets, "hold_stale")


def test_scope_label_and_age():
    p = PwnState(None, None, None, None, None, None, (), ())
    assert scope_label(p) == ("PWN PASSIVE", PALETTE["green"])
    assert scope_label(replace(p, allowlist=("A", "B"))) == ("PWN SCOPED: 2 targets", PALETTE["purple"])
    assert scope_label(None) == ("PWN ?", PALETTE["muted"])
    assert fmt_age(None) == "" and fmt_age(5) == "5s ago" and fmt_age(125) == "2m ago" and fmt_age(7300) == "2h ago"
