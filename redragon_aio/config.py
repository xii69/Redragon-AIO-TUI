"""User config (~/.config/redragon-aio/config.json) and daemon state file."""
from __future__ import annotations

import json
import os
import tempfile

FIELDS = ("cpu_temp", "pump", "cpu_fan", "gpu_temp", "gpu_fan")
# same three levels as the official app's "speed" slider
INTERVALS = (5, 3, 1)  # Low → Mid → High; → in the TUI goes faster
INTERVAL_LABELS = {1: "High", 3: "Mid", 5: "Low"}


def config_dir() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "redragon-aio")


def config_path() -> str:
    return os.path.join(config_dir(), "config.json")


def state_path() -> str:
    base = os.environ.get("XDG_RUNTIME_DIR") or os.path.join(
        os.environ.get("XDG_CACHE_HOME") or os.path.expanduser("~/.cache"))
    return os.path.join(base, "redragon-aio-state.json")


def _atomic_write(path: str, data: dict):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=".tmp-")
    with os.fdopen(fd, "w") as f:
        json.dump(data, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def load() -> dict:
    """Load the config, filling in detected defaults on first run."""
    cfg = {"port": "auto", "interval": 1, "sources": {}}
    try:
        with open(config_path()) as f:
            cfg.update(json.load(f))
    except (OSError, ValueError):
        pass
    if not cfg.get("sources"):
        from . import sensors
        cfg["sources"] = sensors.guess_defaults(sensors.discover())
        save(cfg)
    for f in FIELDS:
        cfg["sources"].setdefault(f, "")
    return cfg


def save(cfg: dict):
    _atomic_write(config_path(), cfg)


def mtime() -> float:
    try:
        return os.path.getmtime(config_path())
    except OSError:
        return 0.0


def write_state(state: dict):
    try:
        _atomic_write(state_path(), state)
    except OSError:
        pass


def read_state() -> dict:
    try:
        with open(state_path()) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}
