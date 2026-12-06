"""Curses dashboard for the Redragon AIO LCD."""
from __future__ import annotations

import curses
import os
import time

from . import __version__, config, device, sensors, system

FIELD_INFO = {
    "cpu_temp": ("CPU temp", "temp"),
    "pump": ("Pump", "fan"),
    "cpu_fan": ("CPU fan", "fan"),
    "gpu_temp": ("GPU temp", "temp"),
    "gpu_fan": ("GPU fan", "fan"),
}
ROWS = list(config.FIELDS) + ["interval"]
STALE_AFTER = 6  # seconds without a daemon update => not connected

KEYS = [("↑↓", "move"), ("enter", "source"), ("←→", "speed"), ("s", "start/stop"),
        ("a", "autostart"), ("p", "setup"), ("l", "logs"), ("r", "rescan"), ("q", "quit")]


class C:  # colour pair ids
    TITLE, DIM, OK, WARN, ERR, ACCENT, BAR, SEL = range(1, 9)


def _init_colors():
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    curses.init_pair(C.TITLE, curses.COLOR_CYAN, bg)
    curses.init_pair(C.DIM, 8 if curses.COLORS > 8 else curses.COLOR_WHITE, bg)
    curses.init_pair(C.OK, curses.COLOR_GREEN, bg)
    curses.init_pair(C.WARN, curses.COLOR_YELLOW, bg)
    curses.init_pair(C.ERR, curses.COLOR_RED, bg)
    curses.init_pair(C.ACCENT, curses.COLOR_BLUE, bg)
    curses.init_pair(C.BAR, curses.COLOR_CYAN, bg)
    curses.init_pair(C.SEL, curses.COLOR_BLACK, curses.COLOR_CYAN)


class App:
    def __init__(self, scr):
        self.scr = scr
        self.cfg = config.load()
        self.rescan()
        self.sel = 0
        self.flash = ("", 0, 0.0)  # text, colour, expiry
        self.svc = (False, False, False)  # installed, active, enabled
        self.svc_checked = 0.0

    # ---------- helpers ----------
    def rescan(self):
        self.sensors = sensors.discover()
        self.by_id = {s.id: s for s in self.sensors}

    def say(self, text, colour=C.OK, secs=4):
        self.flash = (text, colour, time.monotonic() + secs)

    def put(self, y, x, text, attr=0):
        h, w = self.scr.getmaxyx()
        if 0 <= y < h and x < w:
            try:
                self.scr.addnstr(y, x, text, max(0, w - x - 1), attr)
            except curses.error:
                pass

    def refresh_service(self, force=False):
        if force or time.monotonic() - self.svc_checked > 2:
            if system.has_systemd():
                self.svc = (system.service_installed(), system.service_active(), system.service_enabled())
            self.svc_checked = time.monotonic()

    def run_outside(self, fn):
        """Leave curses to run something interactive (sudo prompt)."""
        curses.def_prog_mode()
        curses.endwin()
        try:
            rc = fn()
            input("\nPress Enter to return… ")
        finally:
            curses.reset_prog_mode()
            self.scr.refresh()
        return rc

    # ---------- drawing ----------
    def draw(self):
        scr = self.scr
        scr.erase()
        h, w = scr.getmaxyx()
        if h < 20 or w < 64:
            self.put(0, 0, "Terminal too small (need 64x20). q to quit.", curses.color_pair(C.WARN))
            scr.refresh()
            return
        line = "─" * (w - 2)
        self.put(0, 1, "Redragon AIO", curses.color_pair(C.TITLE) | curses.A_BOLD)
        self.put(0, 14, "· LCD controller", curses.color_pair(C.DIM))
        self.put(0, w - len(f"v{__version__}") - 2, f"v{__version__}", curses.color_pair(C.DIM))
        self.put(1, 1, line, curses.color_pair(C.DIM))

        # status block
        state = config.read_state()
        fresh = time.time() - state.get("updated", 0) < STALE_AFTER
        installed, active, enabled = self.svc
        port = device.resolve_port(self.cfg.get("port", "auto"))

        self.put(2, 2, "Screen ", curses.A_BOLD)
        if active and fresh and state.get("connected"):
            ago = time.time() - state.get("updated", 0)
            self.put(2, 10, "● connected", curses.color_pair(C.OK) | curses.A_BOLD)
            self.put(2, 23, f"{state.get('port')}  ·  updated {ago:.1f}s ago", curses.color_pair(C.DIM))
        elif active and state.get("error") and fresh:
            self.put(2, 10, "● error", curses.color_pair(C.ERR) | curses.A_BOLD)
            self.put(2, 19, state["error"], curses.color_pair(C.DIM))
        elif not port:
            self.put(2, 10, "● not found", curses.color_pair(C.ERR) | curses.A_BOLD)
            self.put(2, 23, "no CH340 (1a86:7523) USB device plugged in", curses.color_pair(C.DIM))
        else:
            self.put(2, 10, "● idle", curses.color_pair(C.WARN) | curses.A_BOLD)
            self.put(2, 18, f"{port}  ·  not being updated (press s)", curses.color_pair(C.DIM))

        self.put(3, 2, "Service", curses.A_BOLD)
        if not system.has_systemd():
            self.put(3, 10, "systemd not found: run `redragon-aio daemon` yourself", curses.color_pair(C.WARN))
        else:
            self.put(3, 10, "● running" if active else "● stopped",
                     curses.color_pair(C.OK if active else C.WARN) | curses.A_BOLD)
            self.put(3, 21, "·  starts at login" if enabled else "·  autostart off",
                     curses.color_pair(C.DIM))
        self.put(4, 1, line, curses.color_pair(C.DIM))

        # field rows
        bar_w = max(10, min(30, w - 66))
        y = 6
        self.put(5, 4, "Shown on screen", curses.color_pair(C.DIM))
        self.put(5, 30 + bar_w, "Source", curses.color_pair(C.DIM))
        for i, row in enumerate(ROWS):
            selected = i == self.sel
            marker_attr = curses.color_pair(C.TITLE) | curses.A_BOLD
            self.put(y, 2, "▸" if selected else " ", marker_attr)
            if row == "interval":
                name_attr = curses.color_pair(C.SEL) if selected else curses.A_BOLD
                self.put(y + 1, 4, " Speed    ", name_attr)
                iv = int(self.cfg.get('interval', 1))
                self.put(y + 1, 16, f"‹ {config.INTERVAL_LABELS.get(iv, '')} {iv} s ›".replace("‹  ", "‹ "),
                         curses.color_pair(C.ACCENT))
                self.put(y + 1, 30 + bar_w, "how often the screen updates", curses.color_pair(C.DIM))
                if selected:
                    self.put(y, 2, " ")
                    self.put(y + 1, 2, "▸", marker_attr)
                break
            label, kind = FIELD_INFO[row]
            name_attr = curses.color_pair(C.SEL) if selected else curses.A_BOLD
            self.put(y, 4, f" {label:<9}", name_attr)
            src = self.by_id.get(self.cfg["sources"].get(row) or "")
            val = src.read() if src else None
            if src is None:
                self.put(y, 16, "off", curses.color_pair(C.DIM))
                self.put(y, 30 + bar_w, "— sends 0 (press enter to pick)", curses.color_pair(C.DIM))
            else:
                if val is None:
                    self.put(y, 16, "n/a", curses.color_pair(C.WARN))
                else:
                    text = f"{val:5.1f} °C" if kind == "temp" else f"{val:5.0f} rpm"
                    self.put(y, 16, text, curses.A_BOLD)
                    top = 100 if kind == "temp" else max(3000, val)
                    filled = int(round(bar_w * min(1, max(0, val) / top)))
                    colour = C.BAR
                    if kind == "temp" and val >= 85:
                        colour = C.ERR
                    elif kind == "temp" and val >= 70:
                        colour = C.WARN
                    self.put(y, 27, "█" * filled, curses.color_pair(colour))
                    self.put(y, 27 + filled, "░" * (bar_w - filled), curses.color_pair(C.DIM))
                self.put(y, 30 + bar_w, src.title, curses.color_pair(C.DIM))
            y += 1

        # hints / warnings
        y = 13
        self.put(y, 1, line, curses.color_pair(C.DIM))
        y += 1
        hints = []
        if port and not system.port_accessible(port):
            hints.append((C.WARN, f"No permission for {port}. Press p to install the udev rule (sudo)."))
        if not sensors.has_superio_fans(self.sensors):
            hints.append((C.WARN, "No motherboard fan sensors: pump/CPU fan read 0. Press p to load the driver."))
        if not port:
            hints.append((C.DIM, "Plug in the AIO's USB cable (it shows up as a CH340 serial device)."))
        if not hints:
            hints.append((C.DIM, "Tip: pick a source with enter. Pumps run ~2000-3000 rpm at a steady speed."))
        for colour, text in hints[:3]:
            self.put(y, 2, text, curses.color_pair(colour))
            y += 1

        text, colour, until = self.flash
        if text and time.monotonic() < until:
            self.put(h - 3, 2, text, curses.color_pair(colour) | curses.A_BOLD)

        # key bar
        x = 1
        for key, desc in KEYS:
            if x + len(key) + len(desc) + 3 > w:
                break
            self.put(h - 1, x, f" {key} ", curses.color_pair(C.SEL))
            self.put(h - 1, x + len(key) + 2, desc, curses.color_pair(C.DIM))
            x += len(key) + len(desc) + 4
        scr.refresh()

    # ---------- dialogs ----------
    def pick_source(self, field):
        label, kind = FIELD_INFO[field]
        options = [None] + [s for s in self.sensors if s.kind == kind]
        current = self.cfg["sources"].get(field) or None
        idx = next((i for i, s in enumerate(options) if s and s.id == current), 0)
        top = 0
        while True:
            h, w = self.scr.getmaxyx()
            bw, bh = min(w - 4, 76), min(h - 4, len(options) + 4)
            by, bx = (h - bh) // 2, (w - bw) // 2
            win = curses.newwin(bh, bw, by, bx)
            win.keypad(True)
            win.bkgd(" ", curses.color_pair(0))
            win.erase()
            win.attron(curses.color_pair(C.TITLE))
            win.box()
            win.attroff(curses.color_pair(C.TITLE))
            title = f" Source for {label} "
            win.addnstr(0, 2, title, bw - 4, curses.color_pair(C.TITLE) | curses.A_BOLD)
            visible = bh - 4
            top = min(max(top, idx - visible + 1), idx)
            for row in range(visible):
                i = top + row
                if i >= len(options):
                    break
                s = options[i]
                if s is None:
                    name, reading = "Off (send 0)", ""
                else:
                    v = s.read()
                    reading = "n/a" if v is None else (f"{v:.1f} °C" if kind == "temp" else f"{v:.0f} rpm")
                    name = s.title
                attr = curses.color_pair(C.SEL) if i == idx else 0
                mark = "●" if (s and s.id == current) or (s is None and current is None) else " "
                win.addnstr(row + 1, 2, f"{mark} {name:<{bw - 20}}{reading:>12} ".ljust(bw - 4), bw - 4, attr)
            win.addnstr(bh - 2, 2, "enter select · esc cancel · values are live", bw - 4,
                        curses.color_pair(C.DIM))
            win.refresh()
            win.timeout(700)
            ch = win.getch()
            if ch in (curses.KEY_UP, ord("k")):
                idx = (idx - 1) % len(options)
            elif ch in (curses.KEY_DOWN, ord("j")):
                idx = (idx + 1) % len(options)
            elif ch in (10, 13, curses.KEY_ENTER, ord(" ")):
                chosen = options[idx]
                self.cfg["sources"][field] = chosen.id if chosen else ""
                config.save(self.cfg)
                self.say(f"{label} → {chosen.title if chosen else 'off'}")
                return
            elif ch in (27, ord("q"), curses.KEY_LEFT, ord("h")):
                return

    def show_logs(self):
        text = system.journal(200) or "(no log output)"
        lines = text.splitlines()
        pos = max(0, len(lines) - 1)
        while True:
            h, w = self.scr.getmaxyx()
            self.scr.erase()
            self.put(0, 1, "Service log", curses.color_pair(C.TITLE) | curses.A_BOLD)
            self.put(0, 14, "(↑↓ scroll · any other key closes)", curses.color_pair(C.DIM))
            view = h - 2
            start = max(0, min(pos - view + 1, len(lines) - view))
            for i, ln in enumerate(lines[start:start + view]):
                self.put(i + 1, 1, ln)
            self.scr.refresh()
            ch = self.scr.getch()
            if ch == curses.KEY_UP:
                pos = max(view - 1, pos - 1)
            elif ch == curses.KEY_DOWN:
                pos = min(len(lines) - 1, pos + 1)
            elif ch != -1:
                return

    # ---------- main loop ----------
    def run(self):
        curses.curs_set(0)
        _init_colors()
        self.scr.keypad(True)
        self.scr.timeout(1000)
        self.refresh_service(force=True)
        while True:
            self.refresh_service()
            self.draw()
            ch = self.scr.getch()
            if ch == ord("q"):
                return
            if ch in (curses.KEY_UP, ord("k")):
                self.sel = (self.sel - 1) % len(ROWS)
            elif ch in (curses.KEY_DOWN, ord("j")):
                self.sel = (self.sel + 1) % len(ROWS)
            elif ROWS[self.sel] == "interval" and ch in (curses.KEY_LEFT, curses.KEY_RIGHT, ord("h"), ord("l"),
                                                         10, 13, curses.KEY_ENTER):
                cur = int(self.cfg.get("interval", 1))
                opts = list(config.INTERVALS)
                i = opts.index(cur) if cur in opts else 0
                i = (i - 1) % len(opts) if ch in (curses.KEY_LEFT, ord("h")) else (i + 1) % len(opts)
                self.cfg["interval"] = opts[i]
                config.save(self.cfg)
                self.say(f"Update speed → {config.INTERVAL_LABELS.get(opts[i], '')} ({opts[i]} s)")
            elif ch in (10, 13, curses.KEY_ENTER, curses.KEY_RIGHT):
                self.pick_source(ROWS[self.sel])
            elif ch == ord("s"):
                if not system.has_systemd():
                    self.say("systemd not available", C.ERR)
                    continue
                active = self.svc[1]
                err = system.set_running(not active)
                self.refresh_service(force=True)
                self.say(err or ("Stopped" if active else "Started"), C.ERR if err else C.OK)
            elif ch == ord("a"):
                if not system.has_systemd():
                    continue
                on = not self.svc[2]
                err = system.set_enabled(on)
                self.refresh_service(force=True)
                self.say(err or ("Autostart on" if on else "Autostart off"), C.ERR if err else C.OK)
            elif ch == ord("p"):
                def setup():
                    print("Installing the udev rule and loading the fan sensor driver (needs sudo):\n")
                    return system.run_root_setup(load_sensors=not sensors.has_superio_fans(self.sensors))
                rc = self.run_outside(setup)
                self.rescan()
                if self.svc[1]:
                    system.set_running(False)
                    system.set_running(True)
                self.say("Setup done" if rc == 0 else f"Setup failed (exit {rc})", C.OK if rc == 0 else C.ERR)
            elif ch == ord("l"):
                self.show_logs()
            elif ch == ord("r"):
                self.rescan()
                self.say(f"Found {len(self.sensors)} sensors")
            elif ch == curses.KEY_RESIZE:
                pass


def main():
    os.environ.setdefault("ESCDELAY", "25")
    curses.wrapper(lambda scr: App(scr).run())
