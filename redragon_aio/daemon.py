"""Background loop that keeps the AIO screen updated."""
from __future__ import annotations

import os
import signal
import sys
import time

from . import config, device, sensors

RETRY_DELAY = 3
RESCAN_EVERY = 30


def read_values(cfg: dict, by_id: dict) -> dict:
    vals = {}
    for field in config.FIELDS:
        s = by_id.get(cfg["sources"].get(field) or "")
        v = s.read() if s else None
        vals[field] = v if v is not None else 0.0
    return vals


def connect(configured: str) -> device.AIO:
    """Open the first port that answers the AIO handshake."""
    if configured and configured != "auto":
        candidates = [configured]
    else:
        candidates = ([device.SYMLINK] if os.path.exists(device.SYMLINK) else []) + device.find_ports()
    if not candidates:
        raise OSError("AIO not found (no CH340 1a86:7523 serial port)")
    errors = []
    for port in dict.fromkeys(os.path.realpath(p) if p != device.SYMLINK else p for p in candidates):
        try:
            aio = device.AIO(port)
        except OSError as e:
            errors.append(f"{port}: {e.strerror or e}")
            continue
        if aio.handshake():
            return aio
        aio.close()
        errors.append(f"{port}: no reply to handshake")
    raise OSError("; ".join(errors))


def run(verbose: bool = False):
    stop = False

    def _term(*_):
        nonlocal stop
        stop = True

    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)

    cfg, cfg_mtime = config.load(), config.mtime()
    by_id = {s.id: s for s in sensors.discover()}
    last_scan = time.monotonic()
    aio: device.AIO | None = None
    state = {"pid": os.getpid(), "connected": False, "port": None, "error": None,
             "values": {}, "updated": 0}

    def log(msg, err=False):
        print(msg, file=sys.stderr if err else sys.stdout, flush=True)

    while not stop:
        # pick up config changes made by the TUI
        if config.mtime() != cfg_mtime:
            cfg, cfg_mtime = config.load(), config.mtime()
            by_id = {s.id: s for s in sensors.discover()}
            last_scan = time.monotonic()
            if aio and device.resolve_port(cfg.get("port", "auto")) != aio.port:
                aio.close()
                aio = None
            log("config reloaded")
        # sensors can appear later (driver loaded, GPU woke up)
        missing = any(cfg["sources"].get(f) and cfg["sources"][f] not in by_id for f in config.FIELDS)
        if missing and time.monotonic() - last_scan > RESCAN_EVERY:
            by_id = {s.id: s for s in sensors.discover()}
            last_scan = time.monotonic()

        try:
            if aio is None:
                aio = connect(cfg.get("port", "auto"))
                log(f"connected to {aio.port}")
                state.update(connected=True, port=aio.port, error=None)
            v = read_values(cfg, by_id)
            if not aio.send_status(v["cpu_temp"], v["pump"], v["cpu_fan"], v["gpu_temp"], v["gpu_fan"]):
                raise OSError(f"{aio.port}: status not acknowledged")
            state.update(values=v, updated=time.time(), connected=True, error=None)
            config.write_state(state)
            if verbose:
                log("cpu {cpu_temp:.1f}C  pump {pump:.0f}  cpu-fan {cpu_fan:.0f}  "
                    "gpu {gpu_temp:.1f}C  gpu-fan {gpu_fan:.0f}".format(**v))
            # wake early when the TUI changes the config, so a new speed applies at once
            _sleep(float(cfg.get("interval", 1)), lambda: stop or config.mtime() != cfg_mtime)
        except OSError as e:
            msg = str(e)
            if state.get("error") != msg:
                log(msg, err=True)
            state.update(connected=False, error=msg, updated=time.time())
            config.write_state(state)
            if aio:
                aio.close()
                aio = None
            _sleep(RETRY_DELAY, lambda: stop)

    if aio:
        aio.close()
    state.update(connected=False, error="stopped", updated=time.time())
    config.write_state(state)


def _sleep(seconds: float, should_stop):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not should_stop():
        time.sleep(min(0.2, end - time.monotonic()) if end > time.monotonic() else 0)
