from dataclasses import replace

import pygame
from test_views import assets, base_vm, has_color, render  # noqa: F401 (assets is a fixture)

from runar_ui.config import PALETTE
from runar_ui.scope import Scope
from runar_ui.snapshot import ActionResult
from runar_ui.views import BAR_Y, ragnar_scope_hint, ragnar_scope_label, since_text, stopped_title

IN = Scope(True, "HomeLab", ("192.168.1.50",), "HomeLab", "in scope: HomeLab")
OUT = Scope(False, "CoffeeShop", ("10.0.0.5",), None, "CoffeeShop not in scope list")
MISSING = Scope(False, "HomeLab", (), None, "scope file missing: ~/runar-deck/scope.json", "missing")
BROKEN = Scope(False, "HomeLab", (), None, "scope file broken: x", "broken")
NOWIFI = Scope(False, None, (), None, "no Wi-Fi")


def test_labels():
    assert ragnar_scope_label(IN) == ("RAGNAR IN SCOPE: HomeLab", PALETTE["green"])
    assert ragnar_scope_label(OUT) == ("RAGNAR OUT OF SCOPE (CoffeeShop)", PALETTE["red"])
    assert ragnar_scope_label(NOWIFI) == ("RAGNAR OUT OF SCOPE (no Wi-Fi)", PALETTE["red"])
    assert ragnar_scope_label(MISSING) == ("SCOPE FILE MISSING", PALETTE["red"])
    assert ragnar_scope_label(BROKEN) == ("SCOPE FILE BROKEN", PALETTE["red"])
    assert ragnar_scope_label(None) == ("RAGNAR OUT OF SCOPE (no check)", PALETTE["red"])


def test_hints():
    assert ragnar_scope_hint(IN) is None and ragnar_scope_hint(None) is None
    assert ragnar_scope_hint(OUT) == "scope: CoffeeShop not in scope list"
    assert ragnar_scope_hint(MISSING) == "edit ~/runar-deck/scope.json (Desktop Mode)"
    assert ragnar_scope_hint(BROKEN) == "edit ~/runar-deck/scope.json (Desktop Mode)"
    long = replace(OUT, reason="1.2.3.4 not in " + ", ".join(f"10.{i}.0.0/16" for i in range(10)))
    h = ragnar_scope_hint(long)
    assert len(h) == 48 and h.endswith("...")


def test_stopped_title_and_since():
    assert stopped_title(base_vm(stopped=True, stop_report=[], stop_since="2026-12-01T21:00:00+00:00")) == \
        "EMERGENCY STOP: STILL ACTIVE"
    rep = [("Ragnar orchestrator stop", ActionResult(True, "done"))]
    assert stopped_title(base_vm(stopped=True, stop_report=rep)) == "EMERGENCY STOP: ALL STOPPED"
    assert stopped_title(base_vm(stopped=True, stop_report=[])) == "EMERGENCY STOP: ALL STOPPED"
    assert since_text("2026-12-01T21:00:00+00:00") == "since 2026-12-01 21:00"


def test_bar_colour_follows_scope(assets):  # noqa: F811
    region = (16, BAR_Y + 50, 420, BAR_Y + 70)
    out = render(base_vm(scope=OUT), assets, "scope_out")
    assert has_color(out, region, PALETTE["red"])
    inn = render(base_vm(scope=IN), assets, "scope_in")
    assert has_color(inn, region, PALETTE["green"]) and not has_color(inn, region, PALETTE["red"])


def test_disabled_menu_item_is_muted(assets):  # noqa: F811
    items = ["Resume all", "Open Ragnar dashboard", "Restart pwnagotchi", "Quit"]
    surf = render(base_vm(stopped=True, menu_open=True, menu_items=items, menu_index=1,
                          menu_disabled=["Resume all"]), assets, "menu_disabled")
    assert has_color(surf, (420, 290, 760, 322), PALETTE["muted"])


def test_still_active_banner_renders(assets):  # noqa: F811
    surf = render(base_vm(stopped=True, stop_report=[], stop_since="2026-12-01T21:00:00+00:00", scope=MISSING),
                  assets, "still_active")
    assert has_color(surf, (0, 52, 1280, 280), PALETTE["red"])
    region = pygame.Rect(0, 52, 1280, 228)
    other = render(base_vm(stopped=True, stop_report=[], stop_since="2026-12-02T08:30:00+00:00", scope=MISSING),
                   assets, "still_active2")
    assert pygame.image.tobytes(surf.subsurface(region), "RGB") != pygame.image.tobytes(other.subsurface(region), "RGB")
    rep = [("Ragnar orchestrator stop", ActionResult(True, "done"))]
    done = render(base_vm(stopped=True, stop_report=rep, stop_since="2026-12-01T21:00:00+00:00", scope=MISSING),
                  assets, "all_stopped")
    title = pygame.Rect(300, 60, 680, 50)
    assert pygame.image.tobytes(surf.subsurface(title), "RGB") != pygame.image.tobytes(done.subsurface(title), "RGB")


def test_hint_stays_inside_split_panel(assets):  # noqa: F811
    long = replace(OUT, reason="1.2.3.4 not in " + ", ".join(f"10.{i}.0.0/16" for i in range(10)))
    surf = render(base_vm(scope=long), assets, "scope_long")
    r = (634, 560, 646, 620)
    assert not has_color(surf, r, PALETTE["text"]) and not has_color(surf, r, PALETTE["muted"])


def test_control_chars_stripped():
    bad = Scope(False, "Bad\x00Net", (), None, "Bad\x00Net not in scope list")
    assert ragnar_scope_label(bad)[0] == "RAGNAR OUT OF SCOPE (BadNet)"
    assert "\x00" not in ragnar_scope_hint(bad)


def test_control_chars_never_reach_font_render(assets):
    vm = base_vm(toasts=[("a\x00b", False), ("ok\x07", True)])
    vm = replace(vm, ragnar=replace(vm.ragnar, says="\x00x", current_ssid="\x00", status="\x00scan"),
                 clock_text="1\x004:32")
    for view in ("split", "ragnar", "loot"):
        render(replace(vm, view=view), assets, f"ctrl_chars_{view}")  # no ValueError


def test_text_helper_strips_control_chars(assets):
    from runar_ui.views import text
    surf = pygame.Surface((200, 40))
    assert text(surf, assets, "a\x00b\x1b", (0, 0)).width == text(surf, assets, "ab", (0, 0)).width
