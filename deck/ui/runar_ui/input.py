"""SDL GameController + keyboard events -> logical buttons -> intents.
Select must be held `hold_seconds` to fire EMERGENCY_STOP (once per hold)."""
from enum import Enum, auto

import pygame

from .intents import Intent


class Button(Enum):
    A = auto()
    B = auto()
    X = auto()
    Y = auto()
    L1 = auto()
    R1 = auto()
    START = auto()
    SELECT = auto()
    UP = auto()
    DOWN = auto()
    QUIT = auto()


PAD_MAP = {
    pygame.CONTROLLER_BUTTON_A: Button.A,
    pygame.CONTROLLER_BUTTON_B: Button.B,
    pygame.CONTROLLER_BUTTON_X: Button.X,
    pygame.CONTROLLER_BUTTON_Y: Button.Y,
    pygame.CONTROLLER_BUTTON_LEFTSHOULDER: Button.L1,
    pygame.CONTROLLER_BUTTON_RIGHTSHOULDER: Button.R1,
    pygame.CONTROLLER_BUTTON_START: Button.START,
    pygame.CONTROLLER_BUTTON_BACK: Button.SELECT,
    pygame.CONTROLLER_BUTTON_DPAD_UP: Button.UP,
    pygame.CONTROLLER_BUTTON_DPAD_DOWN: Button.DOWN,
}

KEY_MAP = {
    pygame.K_RETURN: Button.A,
    pygame.K_BACKSPACE: Button.B,
    pygame.K_x: Button.X,
    pygame.K_y: Button.Y,
    pygame.K_q: Button.L1,
    pygame.K_LEFT: Button.L1,
    pygame.K_e: Button.R1,
    pygame.K_RIGHT: Button.R1,
    pygame.K_ESCAPE: Button.START,
    pygame.K_s: Button.SELECT,
    pygame.K_UP: Button.UP,
    pygame.K_DOWN: Button.DOWN,
}

PRESS = {
    Button.A: Intent.TOGGLE_RAGNAR,
    Button.B: Intent.TOGGLE_PWN,
    Button.X: Intent.NEXT_VIEW,
    Button.R1: Intent.NEXT_VIEW,
    Button.L1: Intent.PREV_VIEW,
    Button.Y: Intent.SCAN,
    Button.START: Intent.MENU,
    Button.UP: Intent.UP,
    Button.DOWN: Intent.DOWN,
    Button.QUIT: Intent.QUIT,
}


def event_to_button(ev):
    if ev.type == pygame.QUIT:
        return ("down", Button.QUIT)
    if ev.type in (pygame.CONTROLLERBUTTONDOWN, pygame.CONTROLLERBUTTONUP):
        b = PAD_MAP.get(ev.button)
        kind = "down" if ev.type == pygame.CONTROLLERBUTTONDOWN else "up"
    elif ev.type in (pygame.KEYDOWN, pygame.KEYUP):
        b = KEY_MAP.get(ev.key)
        kind = "down" if ev.type == pygame.KEYDOWN else "up"
    else:
        return None
    return (kind, b) if b is not None else None


class InputMapper:
    def __init__(self, hold_seconds: float = 3.0):
        self.hold_seconds = hold_seconds
        self._select_since = None
        self._fired = False

    def reset(self) -> None:
        """Forget a Select hold whose release we may never see (pad removed,
        window lost focus), so a stale hold cannot fire EMERGENCY_STOP later
        and the ring does not stay stuck."""
        self._select_since = None
        self._fired = False

    def feed(self, kind: str, button: Button, now: float):
        if button is Button.SELECT:
            if kind == "down" and self._select_since is None:
                self._select_since = now
                self._fired = False
            elif kind == "up":
                self._select_since = None
                self._fired = False
            return []
        if kind == "down" and button in PRESS:
            return [PRESS[button]]
        return []

    def feed_event(self, ev, now: float):
        kb = event_to_button(ev)
        return self.feed(kb[0], kb[1], now) if kb else []

    def tick(self, now: float):
        if self._select_since is not None and not self._fired and now - self._select_since >= self.hold_seconds:
            self._fired = True
            return [Intent.EMERGENCY_STOP]
        return []

    def hold_progress(self, now: float) -> float:
        if self._select_since is None or self._fired:
            return 0.0
        return max(0.0, min(1.0, (now - self._select_since) / self.hold_seconds))
