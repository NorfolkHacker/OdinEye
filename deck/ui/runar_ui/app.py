"""OdinEye main loop: pollers -> view model -> draw; controller -> intents -> actions.
Actions run on a one-thread executor so a slow backend never freezes the UI.
The emergency stop latches on the UI thread at once and runs its steps on a
separate stop executor, so it never waits behind a slow action."""
import atexit
import os
import signal
import subprocess
import time
from concurrent.futures import wait

from .actions import STOP_RUNNING_MSG, Actions
from .animstate import anim_for
from .battery import read_battery
from .freshness import Freshness, freshness
from .intents import Intent
from .model import VIEWS, ViewModel
from .scope import Scope
from .snapshot import ActionResult

MENU_RESUME = "Resume all"
MENU_DASHBOARD = "Open Ragnar dashboard"
MENU_RESTART_PWN = "Restart pwnagotchi"
MENU_QUIT = "Quit"
STOP_GRACE_SECONDS = 5.0
DRAIN_SECONDS = 3.0
SCOPE_NOT_RUNNING = "scope check not running"
SCOPE_REPAUSE_SECONDS = 15.0


def open_url_default(url: str) -> bool:
    try:
        subprocess.Popen(["xdg-open", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except OSError:
        return False


def shutdown_workers(executor, stop_executor, stop_futures, grace=STOP_GRACE_SECONDS):
    """On quit: drop queued actions at once, give a running emergency stop up to
    `grace` seconds to finish, then leave (both workers are daemon threads).
    The action executor may already be shut down (drain_actions): shutdown() on a
    closed executor is a no-op."""
    executor.shutdown(wait=False, cancel_futures=True)
    if stop_futures:
        wait(stop_futures, timeout=grace)
    stop_executor.shutdown(wait=False)


def drain_actions(app, timeout=DRAIN_SECONDS):
    """On quit, before the quit pause: drop queued actions, then give the one in
    flight (maybe a resume) up to `timeout` seconds, so the pause lands after it."""
    app.executor.shutdown(wait=False, cancel_futures=True)
    if app._pending:
        wait(app._pending, timeout=timeout)


def quit_pause(app):
    """On quit Ragnar never keeps running unattended: one quick pause (worst case
    about 5 s: connect 2 + read 3) if Ragnar may be running, i.e. it was seen running
    or a resume was sent this session. Returns its result, or None if skipped."""
    if not app.ragnar_maybe_running:
        return None
    try:
        return app.ragnar.pause_quick()
    except Exception as e:  # noqa: BLE001 - quitting must not crash
        return ActionResult(False, f"{type(e).__name__}: {e}")


def install_signal_handlers(app):
    """SIGTERM (systemd, kill) and SIGHUP (the Desktop Mode terminal closed) end the
    loop, so main()'s finally still drains actions and pauses Ragnar."""
    def stop(*_):
        app.running = False
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, stop)


class App:
    def __init__(self, cfg, ragnar, ragnar_poller, pwn_poller, actions, inhibitor, executor,
                 stop_executor, open_url=open_url_default, battery_fn=read_battery, scope_poller=None,
                 host_reset_fn=None):
        self.cfg = cfg
        self.ragnar = ragnar
        self.ragnar_poller = ragnar_poller
        self.pwn_poller = pwn_poller
        self.actions = actions
        self.inhibitor = inhibitor
        self.executor = executor
        self.stop_executor = stop_executor
        self.stop_futures = []
        self.open_url = open_url
        self.battery_fn = battery_fn
        self.host_reset_fn = host_reset_fn or (lambda: os.path.exists(cfg.host_reset_flag))
        self._host_reset = False
        self.running = True
        self.view_index = 0
        self.menu_open = False
        self.menu_index = 0
        self._menu_items = []  # snapshot taken when the menu opens: items never shift under the cursor
        self._menu_stopped = False
        self.toasts = []  # (message, ok, expires_at)
        self.controller_count = 0
        self.hold = 0.0
        self._pending = []
        self._battery = None
        self._battery_at = None
        self.scope_poller = scope_poller
        self.ragnar_maybe_running = False  # seen running, or a resume was sent: quit pauses it
        self._scope_paused_at = None  # monotonic time of the last out-of-scope pause; None = armed

    @property
    def view(self) -> str:
        return VIEWS[self.view_index]

    def menu_items(self):
        items = [MENU_RESUME] if self.actions.stopped else []
        return items + [MENU_DASHBOARD, MENU_RESTART_PWN, MENU_QUIT]

    def _open_menu(self):
        self._menu_stopped = self.actions.stopped
        self._menu_items = self.menu_items()
        self.menu_open, self.menu_index = True, 0

    def _check_menu(self):
        """The latch flipped while the menu was open: its items are stale, close it."""
        if self.menu_open and self.actions.stopped != self._menu_stopped:
            self.menu_open = False

    def _submit(self, fn, *args):
        self._pending.append(self.executor.submit(fn, *args))

    def _toast(self, message, ok, now):
        self.toasts.append((message, ok, now + self.cfg.toast_seconds))

    def _fresh(self, snap, now):
        return freshness(snap, now, self.cfg.stale_after, self.cfg.offline_after)

    def scope(self, now) -> Scope:
        """The latest scope check; missing or stale (offline) counts as out of scope."""
        if self.scope_poller is None:
            return Scope(False, None, (), None, SCOPE_NOT_RUNNING)
        snap = self.scope_poller.latest()
        if snap.data is None or self._fresh(snap, now) is Freshness.OFFLINE:
            return Scope(False, None, (), None, SCOPE_NOT_RUNNING)
        return snap.data

    def stop_running(self) -> bool:
        return any(not f.done() for f in self.stop_futures) or self.actions.stops_running > 0

    def reapply_stop(self, epoch):
        """A stop restored at start-up: run its steps again (Ragnar or pwnagotchi may
        have been started meanwhile). Results stay off the banner; "Resume all" is
        refused until they finish."""
        self.stop_futures.append(self.stop_executor.submit(self.actions.run_stop_steps, epoch, False))

    def _scope_guard(self, now, r_running):
        """Pause Ragnar whenever it is seen running out of scope (left the network, or
        started from Ragnar's own dashboard), or at all while the emergency stop is
        latched. Re-arms once Ragnar is seen paused (or, not stopped, the Deck is back in
        scope); retries every SCOPE_REPAUSE_SECONDS while it still runs."""
        stopped = self.actions.stopped
        if not r_running or (not stopped and self.scope(now).in_scope):
            self._scope_paused_at = None
            return
        if self._scope_paused_at is None or now - self._scope_paused_at >= SCOPE_REPAUSE_SECONDS:
            self._scope_paused_at = now
            if stopped:  # the stop banner tells the story: results discarded, no toast
                self.executor.submit(self.actions.scope_pause)
            else:
                self._submit(self.actions.scope_pause)

    # ---- input --------------------------------------------------------
    def handle(self, intent, now):
        if intent is Intent.QUIT:
            self.running = False
            return
        if intent is Intent.EMERGENCY_STOP:
            epoch = self.actions.latch()  # synchronous: STOPPED shows this frame
            self.menu_open = False
            # Results go to the banner (stop_report), not to toasts.
            self.stop_futures.append(self.stop_executor.submit(self.actions.run_stop_steps, epoch))
            self.executor.submit(self.actions.sweep, epoch)  # results discarded
            return
        self._check_menu()
        if self.menu_open:
            self._handle_menu(intent, now)
            return
        if intent is Intent.MENU:
            self._open_menu()
        elif intent is Intent.NEXT_VIEW:
            self.view_index = (self.view_index + 1) % len(VIEWS)
        elif intent is Intent.PREV_VIEW:
            self.view_index = (self.view_index - 1) % len(VIEWS)
        elif intent is Intent.TOGGLE_RAGNAR:
            d = self.ragnar_poller.latest().data
            running = bool(d and d.automation_enabled)
            if not running and not self.actions.stopped:
                sc = self.scope(now)
                if not sc.in_scope:
                    self._toast(f"Out of scope: {sc.reason}", False, now)
                    return
            if not running:
                self.ragnar_maybe_running = True
            self._submit(self.actions.toggle_ragnar, running)
        elif intent is Intent.TOGGLE_PWN:
            d = self.pwn_poller.latest().data
            self._submit(self.actions.toggle_pwn, d.recon_running if d else None)
        elif intent is Intent.SCAN:
            self._submit(self.actions.scan)

    def _handle_menu(self, intent, now):
        items = self._menu_items
        if intent is Intent.UP:
            self.menu_index = (self.menu_index - 1) % len(items)
        elif intent is Intent.DOWN:
            self.menu_index = (self.menu_index + 1) % len(items)
        elif intent in (Intent.TOGGLE_PWN, Intent.MENU):
            self.menu_open = False
        elif intent is Intent.TOGGLE_RAGNAR:
            choice = items[self.menu_index]
            self.menu_open = False
            if choice == MENU_RESUME:
                if self.stop_running():
                    self._toast(STOP_RUNNING_MSG, False, now)
                elif self.actions.stopped:  # re-check: never resume something that is not stopped
                    sc = self.scope(now)
                    if sc.in_scope:
                        self.ragnar_maybe_running = True
                    self._submit(self.actions.resume_all, sc.in_scope, sc.reason)
            elif choice == MENU_DASHBOARD:
                ok = self.open_url(self.cfg.dashboard_url)
                self._toast("Opening Ragnar dashboard" if ok else "Could not open a browser", ok, now)
            elif choice == MENU_RESTART_PWN:
                self._submit(self.actions.restart_pwn)
            elif choice == MENU_QUIT:
                self.running = False

    # ---- per frame ----------------------------------------------------
    def update(self, now):
        still = []
        for f in self._pending:
            if not f.done():
                still.append(f)
                continue
            try:
                results = f.result()
            except Exception as e:  # noqa: BLE001
                results = [ActionResult(False, f"{type(e).__name__}: {e}")]
            for r in results or []:
                self._toast(r.message, r.ok, now)
        self._pending = still
        self.stop_futures = [f for f in self.stop_futures if not f.done()]
        self.toasts = [t for t in self.toasts if t[2] > now]
        self._check_menu()

        rs, ps = self.ragnar_poller.latest(), self.pwn_poller.latest()
        r_alive = self._fresh(rs, now) is not Freshness.OFFLINE
        p_alive = self._fresh(ps, now) is not Freshness.OFFLINE
        r_running = bool(r_alive and rs.data is not None and rs.data.automation_enabled)
        if r_running:
            self.ragnar_maybe_running = True
        self._scope_guard(now, r_running)
        active = r_running or (p_alive and ps.data is not None and bool(ps.data.recon_running))
        self.inhibitor.set(active)

        if self._battery_at is None or now - self._battery_at > 5.0:
            self._battery = self.battery_fn()
            self._host_reset = bool(self.host_reset_fn())
            self._battery_at = now

    def view_model(self, now, clock_text: str = "") -> ViewModel:
        rs, ps = self.ragnar_poller.latest(), self.pwn_poller.latest()
        rf, pf = self._fresh(rs, now), self._fresh(ps, now)
        r = rs.data
        return ViewModel(
            view=self.view,
            ragnar=r, ragnar_fresh=rf, ragnar_error=None if rs.ok else rs.error,
            ragnar_age=None if rs.fetched_at is None else now - rs.fetched_at,
            pwn=ps.data, pwn_fresh=pf, pwn_error=None if ps.ok else ps.error,
            pwn_age=None if ps.fetched_at is None else now - ps.fetched_at,
            anim=anim_for(r.status if r else "", bool(r and r.automation_enabled), rf),
            battery=self._battery,
            controller=self.controller_count > 0,
            stopped=self.actions.stopped,
            stop_report=self.actions.report(),
            toasts=[(m, ok) for m, ok, _ in self.toasts],
            hold=self.hold,
            menu_open=self.menu_open,
            menu_items=list(self._menu_items),
            menu_index=self.menu_index,
            clock_text=clock_text,
            scope=self.scope(now),
            stop_since=self.actions.since,
            menu_disabled=[MENU_RESUME] if self.menu_open and self.stop_running() else [],
            host_reset=self._host_reset,
        )


def main():
    import pygame

    from .config import load
    from .estop import EstopFlag
    from .inhibit import Inhibitor
    from .input import InputMapper
    from .poller import Poller
    from .pwn import PwnClient
    from .ragnar import RagnarClient
    from .scope import ScopeClient
    from .sprites import SpriteBank
    from .worker import DaemonExecutor
    from .views import Assets, draw_frame

    try:
        from pygame._sdl2 import controller as sdl_controller
    except ImportError:  # very old pygame: keyboard only
        sdl_controller = None

    cfg = load()
    windowed = bool(os.environ.get("RUNAR_WINDOWED"))
    pygame.init()
    if sdl_controller:
        sdl_controller.init()
    screen = pygame.display.set_mode((cfg.width, cfg.height), 0 if windowed else pygame.FULLSCREEN)
    pygame.display.set_caption("OdinEye")
    pygame.mouse.set_visible(windowed)

    ragnar = RagnarClient(cfg)
    pwn = PwnClient(cfg)
    rpoll = Poller(ragnar.fetch, cfg.poll_interval, name="ragnar-poll")
    ppoll = Poller(pwn.fetch, cfg.poll_interval, name="pwn-poll")
    inhibitor = Inhibitor()
    executor = DaemonExecutor("runar-action")
    stop_executor = DaemonExecutor("runar-stop")
    actions = Actions(ragnar, pwn, EstopFlag(cfg.estop_flag))
    restored = actions.restore()  # a stop survives a UI restart or reboot
    spoll = Poller(ScopeClient(cfg).fetch, cfg.scope_interval, name="scope-poll")
    app = App(cfg, ragnar, rpoll, ppoll, actions, inhibitor, executor, stop_executor, scope_poller=spoll)
    if restored is not None:
        app.reapply_stop(restored)
    mapper = InputMapper(cfg.hold_seconds)
    assets = Assets(SpriteBank())

    atexit.register(inhibitor.close)
    install_signal_handlers(app)

    pads = []

    def refresh_pads():
        pads.clear()
        if sdl_controller:
            for i in range(sdl_controller.get_count()):
                if sdl_controller.is_controller(i):
                    pads.append(sdl_controller.Controller(i))
        app.controller_count = len(pads)

    refresh_pads()
    rpoll.start()
    ppoll.start()
    spoll.start()
    clock = pygame.time.Clock()
    try:
        while app.running:
            now = time.monotonic()
            for ev in pygame.event.get():
                if ev.type in (pygame.CONTROLLERDEVICEREMOVED, pygame.WINDOWFOCUSLOST):
                    mapper.reset()  # the Select release may never arrive
                if ev.type in (pygame.CONTROLLERDEVICEADDED, pygame.CONTROLLERDEVICEREMOVED):
                    refresh_pads()
                    continue
                for intent in mapper.feed_event(ev, now):
                    app.handle(intent, now)
            for intent in mapper.tick(now):
                app.handle(intent, now)
            app.hold = mapper.hold_progress(now)
            app.update(now)
            draw_frame(screen, app.view_model(now, time.strftime("%H:%M")), assets, now)
            pygame.display.flip()
            clock.tick(cfg.fps)
    finally:
        pygame.quit()  # close the window first; the rest may take a few seconds
        drain_actions(app)  # an in-flight resume lands before the quit pause
        quit_pause(app)
        rpoll.stop()
        ppoll.stop()
        spoll.stop()
        inhibitor.close()
        shutdown_workers(executor, stop_executor, app.stop_futures)


if __name__ == "__main__":
    main()
