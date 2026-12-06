"""Discover temperature and fan sensors from Linux hwmon (plus nvidia-smi)."""
from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass

SUPERIO_PREFIXES = ("nct", "it87", "it86", "it88", "f71", "w83", "asus", "dell", "thinkpad")


@dataclass
class Sensor:
    id: str        # stable id, e.g. "k10temp@0000:00:18.3/temp1"
    chip: str      # hwmon name, e.g. "k10temp"
    label: str     # e.g. "Tctl"
    kind: str      # "temp" or "fan"
    path: str      # sysfs *_input file, or "nvidia-smi:<index>"

    @property
    def title(self) -> str:
        return f"{self.chip} · {self.label}"

    @property
    def unit(self) -> str:
        return "°C" if self.kind == "temp" else "rpm"

    def read(self) -> float | None:
        if self.path.startswith("nvidia-smi:"):
            return _nvidia_temp(int(self.path.split(":", 1)[1]))
        try:
            raw = int(open(self.path).read())
        except (OSError, ValueError):
            return None
        return raw / 1000 if self.kind == "temp" else float(raw)


_nv_cache: tuple[float, list[float]] = (0.0, [])


def _nvidia_temp(index: int) -> float | None:
    global _nv_cache
    if time.monotonic() - _nv_cache[0] > 0.8:
        try:
            out = subprocess.run(
                ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=3).stdout
            _nv_cache = (time.monotonic(), [float(x) for x in out.split()])
        except (OSError, ValueError, subprocess.SubprocessError):
            _nv_cache = (time.monotonic(), [])
    temps = _nv_cache[1]
    return temps[index] if index < len(temps) else None


def _chip_id(hwmon_dir: str, name: str) -> str:
    dev = os.path.join(hwmon_dir, "device")
    if os.path.exists(dev):
        return f"{name}@{os.path.basename(os.path.realpath(dev))}"
    return name


def discover() -> list[Sensor]:
    found: list[Sensor] = []
    for h in sorted(glob.glob("/sys/class/hwmon/hwmon*"),
                    key=lambda p: int(re.sub(r"\D", "", os.path.basename(p)) or 0)):
        try:
            name = open(os.path.join(h, "name")).read().strip()
        except OSError:
            continue
        chip_id = _chip_id(h, name)
        for inp in sorted(glob.glob(os.path.join(h, "*_input")),
                          key=lambda p: (re.sub(r"\d", "", p), int(re.sub(r"\D", "", os.path.basename(p)) or 0))):
            stem = os.path.basename(inp)[: -len("_input")]
            kind = "temp" if stem.startswith("temp") else "fan" if stem.startswith("fan") else None
            if not kind:
                continue
            try:
                label = open(os.path.join(h, f"{stem}_label")).read().strip()
            except OSError:
                label = stem
            found.append(Sensor(f"{chip_id}/{stem}", name, label, kind, inp))
    if shutil.which("nvidia-smi"):
        for i, _ in enumerate(_nvidia_temp_list()):
            found.append(Sensor(f"nvidia-smi/gpu{i}", "nvidia", f"GPU {i}", "temp", f"nvidia-smi:{i}"))
    return found


def _nvidia_temp_list() -> list[float]:
    _nvidia_temp(0)
    return _nv_cache[1]


def has_superio_fans(sensors: list[Sensor]) -> bool:
    return any(s.kind == "fan" and s.chip.startswith(SUPERIO_PREFIXES) for s in sensors)


def guess_defaults(sensors: list[Sensor]) -> dict[str, str]:
    """Pick sensible sources for the five screen fields."""
    temps = [s for s in sensors if s.kind == "temp"]
    fans = [s for s in sensors if s.kind == "fan"]

    def first(pred, pool):
        return next((s.id for s in pool if pred(s)), "")

    cpu_temp = (first(lambda s: s.chip == "k10temp" and s.label in ("Tctl", "Tdie"), temps)
                or first(lambda s: s.chip == "zenpower" and "Tdie" in s.label, temps)
                or first(lambda s: s.chip == "coretemp" and s.label.startswith("Package"), temps)
                or first(lambda s: s.chip in ("k10temp", "coretemp", "zenpower"), temps))

    gpu_fan_sensor = next((s for s in fans if s.chip in ("amdgpu", "nouveau", "radeon")), None)
    gpu_chip = gpu_fan_sensor.id.split("/")[0] if gpu_fan_sensor else ""
    gpu_temp = (first(lambda s: s.id.startswith(gpu_chip + "/") and s.label == "edge", temps) if gpu_chip else "") \
        or (first(lambda s: s.id.startswith(gpu_chip + "/"), temps) if gpu_chip else "") \
        or first(lambda s: s.chip == "nvidia", temps) \
        or first(lambda s: s.chip in ("amdgpu", "nouveau", "radeon", "i915", "xe"), temps)

    board = [s for s in fans if s.chip.startswith(SUPERIO_PREFIXES)]
    readings = {s.id: (s.read() or 0) for s in board}
    pump = first(lambda s: "pump" in s.label.lower(), board)
    if not pump:
        # AIO pumps spin fast and steady (~2000-3000 rpm); take the fastest header
        fastest = sorted(board, key=lambda s: -readings[s.id])
        if fastest and readings[fastest[0].id] >= 1500:
            pump = fastest[0].id
    rest = sorted((s for s in board if s.id != pump), key=lambda s: -readings[s.id])
    cpu_fan = first(lambda s: "cpu" in s.label.lower(), rest) or next(
        (s.id for s in rest if readings[s.id] > 0), "")

    return {"cpu_temp": cpu_temp, "pump": pump, "cpu_fan": cpu_fan,
            "gpu_temp": gpu_temp, "gpu_fan": gpu_fan_sensor.id if gpu_fan_sensor else ""}
