"""systemd user service, udev rule and sensor-driver setup."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

from . import device

UNIT_NAME = "redragon-aio.service"
UDEV_RULE_PATH = "/etc/udev/rules.d/70-redragon-aio.rules"
MODULES_LOAD_PATH = "/etc/modules-load.d/redragon-aio-sensors.conf"

UDEV_RULE = f"""# Redragon AIO LCD (CH340 USB-serial): stable name + access for the logged-in user
SUBSYSTEM=="tty", ATTRS{{idVendor}}=="{device.USB_VID}", ATTRS{{idProduct}}=="{device.USB_PID}", \\
  SYMLINK+="{os.path.basename(device.SYMLINK)}", TAG+="uaccess"
"""

# Super-I/O drivers that expose motherboard fan headers (pump / CPU fan)
SUPERIO_MODULES = ("nct6775", "nct6683")


def unit_path() -> str:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "systemd", "user", UNIT_NAME)


def unit_text() -> str:
    # works for pipx/venv installs, the plain-copy installer and a git checkout alike
    pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return f"""[Unit]
Description=Redragon AIO LCD: send CPU/GPU temperatures and fan speeds
After=default.target

[Service]
Environment=PYTHONPATH={pkg_parent}
Environment=PYTHONUNBUFFERED=1
ExecStart={sys.executable} -m redragon_aio daemon
Restart=always
RestartSec=5

[Install]
WantedBy=default.target
"""


def _systemctl(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["systemctl", "--user", *args], capture_output=True, text=True)


def has_systemd() -> bool:
    return shutil.which("systemctl") is not None


def service_installed() -> bool:
    return os.path.exists(unit_path())


def service_active() -> bool:
    return _systemctl("is-active", "--quiet", UNIT_NAME).returncode == 0


def service_enabled() -> bool:
    return _systemctl("is-enabled", "--quiet", UNIT_NAME).returncode == 0


def install_service(enable: bool = True, start: bool = True) -> str:
    os.makedirs(os.path.dirname(unit_path()), exist_ok=True)
    with open(unit_path(), "w") as f:
        f.write(unit_text())
    _systemctl("daemon-reload")
    if enable:
        _systemctl("enable", UNIT_NAME)
    if start:
        r = _systemctl("restart", UNIT_NAME)
        if r.returncode:
            return r.stderr.strip() or "failed to start"
    return ""


def uninstall_service():
    _systemctl("disable", "--now", UNIT_NAME)
    try:
        os.remove(unit_path())
    except FileNotFoundError:
        pass
    _systemctl("daemon-reload")


def set_running(run: bool) -> str:
    if run and not service_installed():
        return install_service(enable=False, start=True)
    r = _systemctl("start" if run else "stop", UNIT_NAME)
    return r.stderr.strip() if r.returncode else ""


def set_enabled(on: bool) -> str:
    if on and not service_installed():
        install_service(enable=False, start=False)
    r = _systemctl("enable" if on else "disable", UNIT_NAME)
    return r.stderr.strip() if r.returncode else ""


def journal(lines: int = 20) -> str:
    r = subprocess.run(["journalctl", "--user", "-u", UNIT_NAME, "-n", str(lines), "--no-pager", "-o", "cat"],
                       capture_output=True, text=True)
    return r.stdout


def udev_rule_installed() -> bool:
    return os.path.exists(UDEV_RULE_PATH)


def port_accessible(port: str | None) -> bool:
    return bool(port) and os.access(port, os.R_OK | os.W_OK)


def root_setup_script(load_sensors: bool) -> str:
    """Shell script run through sudo: udev rule (+ optional fan sensor driver)."""
    lines = [
        "set -e",
        f"cat > {UDEV_RULE_PATH} <<'EOF'\n{UDEV_RULE}EOF",
        "udevadm control --reload",
        "udevadm trigger --subsystem-match=tty --action=add",
        f"echo 'Installed {UDEV_RULE_PATH}'",
    ]
    if load_sensors:
        for mod in SUPERIO_MODULES:
            lines.append(
                f"if modprobe {mod} 2>/dev/null && ls /sys/class/hwmon/*/name >/dev/null 2>&1 && "
                f"grep -qE '^(nct|it8)' /sys/class/hwmon/*/name; then "
                f"echo {mod} > {MODULES_LOAD_PATH}; echo 'Loaded {mod} (fan sensors) and enabled it at boot'; "
                f"exit 0; fi")
        lines.append("echo 'No supported fan sensor chip found (see README: fan sensors)'")
    return "\n".join(lines) + "\n"


def run_root_setup(load_sensors: bool = True) -> int:
    """Interactive: asks for the sudo password on the terminal."""
    script = root_setup_script(load_sensors)
    sudo = "sudo" if os.geteuid() != 0 else None
    cmd = ([sudo] if sudo else []) + ["sh", "-c", script]
    return subprocess.call(cmd)
