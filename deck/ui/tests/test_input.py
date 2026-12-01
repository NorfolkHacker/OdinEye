import pygame
import pytest

from runar_ui.input import Button, InputMapper, event_to_button
from runar_ui.intents import Intent


@pytest.mark.parametrize("button,intent", [
    (Button.A, Intent.TOGGLE_RAGNAR), (Button.B, Intent.TOGGLE_PWN),
    (Button.X, Intent.NEXT_VIEW), (Button.R1, Intent.NEXT_VIEW), (Button.L1, Intent.PREV_VIEW),
    (Button.Y, Intent.SCAN), (Button.START, Intent.MENU),
    (Button.UP, Intent.UP), (Button.DOWN, Intent.DOWN), (Button.QUIT, Intent.QUIT),
])
def test_press_maps(button, intent):
    m = InputMapper()
    assert m.feed("down", button, 0.0) == [intent]
    assert m.feed("up", button, 0.1) == []


def test_select_hold_fires_once_after_3s():
    m = InputMapper(hold_seconds=3.0)
    assert m.feed("down", Button.SELECT, 10.0) == []
    assert m.tick(12.9) == []
    assert m.hold_progress(11.5) == pytest.approx(0.5)
    assert m.tick(13.0) == [Intent.EMERGENCY_STOP]
    assert m.tick(14.0) == []          # only once per hold
    assert m.hold_progress(14.0) == 0.0  # ring hides after firing
    m.feed("up", Button.SELECT, 14.5)
    m.feed("down", Button.SELECT, 20.0)
    assert m.tick(23.0) == [Intent.EMERGENCY_STOP]  # new hold fires again


def test_early_release_cancels():
    m = InputMapper(hold_seconds=3.0)
    m.feed("down", Button.SELECT, 0.0)
    m.feed("up", Button.SELECT, 2.0)
    assert m.tick(5.0) == [] and m.hold_progress(5.0) == 0.0


def test_events_controller_and_keyboard():
    down = pygame.event.Event(pygame.CONTROLLERBUTTONDOWN, button=pygame.CONTROLLER_BUTTON_A)
    up = pygame.event.Event(pygame.CONTROLLERBUTTONUP, button=pygame.CONTROLLER_BUTTON_BACK)
    assert event_to_button(down) == ("down", Button.A)
    assert event_to_button(up) == ("up", Button.SELECT)
    k = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN)
    assert event_to_button(k) == ("down", Button.A)
    assert event_to_button(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_s)) == ("down", Button.SELECT)
    assert event_to_button(pygame.event.Event(pygame.QUIT)) == ("down", Button.QUIT)
    assert event_to_button(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_F12)) is None
    m = InputMapper()
    assert m.feed_event(down, 0.0) == [Intent.TOGGLE_RAGNAR]


def test_reset_cancels_select_hold():
    m = InputMapper(hold_seconds=3.0)
    m.feed("down", Button.SELECT, 0.0)
    assert m.hold_progress(1.5) == pytest.approx(0.5)
    m.reset()  # pad unplugged / window lost focus: the "up" will never come
    assert m.hold_progress(1.5) == 0.0
    assert m.tick(10.0) == []
    m.feed("down", Button.SELECT, 20.0)  # a fresh hold still works
    assert m.tick(23.0) == [Intent.EMERGENCY_STOP]
