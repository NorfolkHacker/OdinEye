"""What the user asked for, independent of which button produced it."""
from enum import Enum, auto


class Intent(Enum):
    TOGGLE_RAGNAR = auto()   # A (also "select" in the menu)
    TOGGLE_PWN = auto()      # B (also "back" in the menu)
    NEXT_VIEW = auto()       # X, R1
    PREV_VIEW = auto()       # L1
    SCAN = auto()            # Y
    MENU = auto()            # Start
    UP = auto()
    DOWN = auto()
    EMERGENCY_STOP = auto()  # Select held 3 s
    QUIT = auto()            # window close
