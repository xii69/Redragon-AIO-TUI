"""Serial protocol of the Redragon AIO LCD (CH340 USB-serial bridge, 1a86:7523).

Reverse-engineered from the vendor's Windows app "CpuTemp" 1.0.4. See PROTOCOL.md.

  115200 baud, 8N1, raw
  handshake: 02 01 00                       -> device replies b"1"
  status   : 01 0A + 5 x big-endian uint16  -> device replies b"!"
             cpu_temp*10, pump_rpm, cpu_fan_rpm, gpu_temp*10, gpu_fan_rpm
"""
from __future__ import annotations

import glob
import os
import struct
import termios
import time
import tty

USB_VID = "1a86"
USB_PID = "7523"
SYMLINK = "/dev/redragon-aio"

HANDSHAKE = b"\x02\x01\x00"
HANDSHAKE_REPLY = b"1"
STATUS_HEADER = b"\x01\x0a"
STATUS_REPLY = b"!"


def _u16(v: float) -> int:
    return max(0, min(0xFFFF, int(round(v))))


def encode_status(cpu_temp: float, pump_rpm: float, cpu_fan_rpm: float,
                  gpu_temp: float, gpu_fan_rpm: float) -> bytes:
    """Build a status frame. Temperatures are in °C, speeds in RPM."""
    return STATUS_HEADER + struct.pack(
        ">5H", _u16(cpu_temp * 10), _u16(pump_rpm), _u16(cpu_fan_rpm),
        _u16(gpu_temp * 10), _u16(gpu_fan_rpm))


def _usb_ids(tty_name: str) -> tuple[str, str] | None:
    path = os.path.realpath(f"/sys/class/tty/{tty_name}/device")
    while path not in ("/", ""):
        try:
            vid = open(os.path.join(path, "idVendor")).read().strip()
            pid = open(os.path.join(path, "idProduct")).read().strip()
            return vid, pid
        except OSError:
            path = os.path.dirname(path)
    return None


def find_ports() -> list[str]:
    """Serial ports that look like the AIO (CH340 with the vendor's IDs)."""
    ports = []
    for dev in sorted(glob.glob("/sys/class/tty/ttyUSB*")):
        name = os.path.basename(dev)
        if _usb_ids(name) == (USB_VID, USB_PID):
            ports.append(f"/dev/{name}")
    return ports


def resolve_port(configured: str = "auto") -> str | None:
    if configured and configured != "auto":
        return configured
    if os.path.exists(SYMLINK):
        return SYMLINK
    ports = find_ports()
    return ports[0] if ports else None


class AIO:
    def __init__(self, port: str):
        self.port = port
        self.fd = os.open(port, os.O_RDWR | os.O_NOCTTY)
        try:
            tty.setraw(self.fd)
            attrs = termios.tcgetattr(self.fd)
            attrs[4] = attrs[5] = termios.B115200
            attrs[2] &= ~termios.HUPCL
            termios.tcsetattr(self.fd, termios.TCSANOW, attrs)
            termios.tcflush(self.fd, termios.TCIOFLUSH)
            os.set_blocking(self.fd, False)
        except Exception:
            os.close(self.fd)
            raise

    def _xfer(self, data: bytes, expect: bytes, timeout: float = 0.5) -> bool:
        os.write(self.fd, data)
        end, got = time.monotonic() + timeout, b""
        while time.monotonic() < end:
            try:
                got += os.read(self.fd, 64)
                if expect in got:
                    return True
            except BlockingIOError:
                time.sleep(0.01)
        return False

    def handshake(self) -> bool:
        return self._xfer(HANDSHAKE, HANDSHAKE_REPLY)

    def send_status(self, cpu_temp, pump_rpm, cpu_fan_rpm, gpu_temp, gpu_fan_rpm) -> bool:
        return self._xfer(encode_status(cpu_temp, pump_rpm, cpu_fan_rpm, gpu_temp, gpu_fan_rpm),
                          STATUS_REPLY)

    def close(self):
        try:
            os.close(self.fd)
        except OSError:
            pass
