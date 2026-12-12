"""Everything a frame needs to draw, built once per frame by App.view_model()."""
from dataclasses import dataclass, field
from typing import Optional

from .animstate import Anim
from .freshness import Freshness
from .scope import Scope
from .snapshot import PwnState, RagnarState

VIEWS = ("split", "ragnar", "pwn", "loot")


@dataclass
class ViewModel:
    view: str
    ragnar: Optional[RagnarState]
    ragnar_fresh: Freshness
    ragnar_error: Optional[str]
    ragnar_age: Optional[float]
    pwn: Optional[PwnState]
    pwn_fresh: Freshness
    pwn_error: Optional[str]
    pwn_age: Optional[float]
    anim: Anim
    battery: Optional[int]
    controller: bool
    stopped: bool
    stop_report: list = field(default_factory=list)
    toasts: list = field(default_factory=list)
    hold: float = 0.0
    menu_open: bool = False
    menu_items: list = field(default_factory=list)
    menu_index: int = 0
    clock_text: str = ""
    scope: Optional[Scope] = None
    stop_since: Optional[str] = None
    menu_disabled: list = field(default_factory=list)
    host_reset: bool = False  # check-host.sh found the /etc setup gone: services can't start
