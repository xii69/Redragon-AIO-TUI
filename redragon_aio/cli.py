"""Command line entry point: `redragon-aio [command]`."""
from __future__ import annotations

import argparse
import sys
import time

from . import __version__, config, device, sensors, system


def cmd_sensors(_):
    cfg = config.load()
    used = {v: k for k, v in cfg["sources"].items() if v}
    for s in sensors.discover():
        v = s.read()
        val = "n/a" if v is None else (f"{v:.1f} °C" if s.kind == "temp" else f"{v:.0f} rpm")
        tag = f"  <- {used[s.id]}" if s.id in used else ""
        print(f"{s.id:<42} {s.label:<14} {val:>10}{tag}")


def cmd_status(_):
    cfg = config.load()
    port = device.resolve_port(cfg.get("port", "auto"))
    print(f"port        {port or 'not found'}" + (
        "" if not port or system.port_accessible(port) else "  (no permission: run `redragon-aio setup`)"))
    if system.has_systemd():
        print(f"service     {'running' if system.service_active() else 'stopped'}, "
              f"{'autostart on' if system.service_enabled() else 'autostart off'}")
    st = config.read_state()
    if st:
        age = time.time() - st.get("updated", 0)
        print(f"screen      {'connected' if st.get('connected') and age < 6 else 'not updating'}"
              + (f" ({st['error']})" if st.get("error") else ""))
    by_id = {s.id: s for s in sensors.discover()}
    for f in config.FIELDS:
        s = by_id.get(cfg["sources"].get(f) or "")
        v = s.read() if s else None
        print(f"{f:<11} {('off' if not s else 'n/a' if v is None else f'{v:.1f}'):>8}  {s.title if s else ''}")


def cmd_daemon(args):
    from . import daemon
    daemon.run(verbose=args.verbose)


def cmd_install(args):
    err = system.install_service(enable=True, start=not args.no_start)
    if err:
        print(f"service installed but failed to start: {err}", file=sys.stderr)
        return 1
    print(f"installed {system.unit_path()} (enabled{'' if args.no_start else ', started'})")


def cmd_uninstall(_):
    system.uninstall_service()
    print("service removed")


def cmd_setup(args):
    load = not args.no_sensors and not sensors.has_superio_fans(sensors.discover())
    return system.run_root_setup(load_sensors=load)


def cmd_send(args):
    port = device.resolve_port(args.port or config.load().get("port", "auto"))
    if not port:
        print("AIO not found", file=sys.stderr)
        return 1
    aio = device.AIO(port)
    try:
        if not aio.handshake():
            print(f"{port}: no handshake reply", file=sys.stderr)
            return 1
        ok = aio.send_status(args.cpu_temp, args.pump, args.cpu_fan, args.gpu_temp, args.gpu_fan)
        print("sent" if ok else "not acknowledged")
        return 0 if ok else 1
    finally:
        aio.close()


def cmd_demo(args):
    """Sweep every value from low to high so you can see how the screen reacts."""
    from . import daemon
    was_running = system.has_systemd() and system.service_active()
    if was_running:
        system.set_running(False)
        print("(service paused during the demo)")
    aio = None
    try:
        aio = daemon.connect(args.port or config.load().get("port", "auto"))
        print(f"connected to {aio.port}; sweeping for ~{args.seconds}s, Ctrl+C stops")
        steps = max(2, int(args.seconds / 0.5))
        for i in range(steps):
            # 0 -> 1 -> 0 triangle wave
            t = 1 - abs(1 - 2 * i / (steps - 1))
            v = (20 + 80 * t, 500 + 3000 * t, 300 + 2700 * t, 20 + 80 * t, 3000 * t)
            aio.send_status(*v)
            print("\rcpu {:5.1f}C  pump {:4.0f}  fan {:4.0f}  gpu {:5.1f}C  gpu-fan {:4.0f}".format(*v),
                  end="", flush=True)
            time.sleep(0.5)
        print()
    except KeyboardInterrupt:
        print()
    except OSError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    finally:
        if aio:
            aio.close()
        if was_running:
            system.set_running(True)
            print("(service resumed)")


def main(argv=None):
    p = argparse.ArgumentParser(prog="redragon-aio",
                                description="Drive the Redragon AIO cooler LCD on Linux. "
                                            "Run without a command to open the TUI.")
    p.add_argument("--version", action="version", version=f"redragon-aio {__version__}")
    sub = p.add_subparsers(dest="cmd")
    sub.add_parser("tui", help="open the dashboard (default)")
    d = sub.add_parser("daemon", help="keep the screen updated (used by the systemd service)")
    d.add_argument("-v", "--verbose", action="store_true", help="print every update")
    sub.add_parser("status", help="print device, service and sensor status")
    sub.add_parser("sensors", help="list every detected temperature/fan sensor")
    i = sub.add_parser("install-service", help="install + enable the systemd user service")
    i.add_argument("--no-start", action="store_true")
    sub.add_parser("uninstall-service", help="stop and remove the systemd user service")
    s = sub.add_parser("setup", help="install the udev rule and load fan sensor drivers (sudo)")
    s.add_argument("--no-sensors", action="store_true", help="only install the udev rule")
    t = sub.add_parser("send", help="send fixed values once (for testing)")
    t.add_argument("cpu_temp", type=float)
    t.add_argument("pump", type=float)
    t.add_argument("cpu_fan", type=float)
    t.add_argument("gpu_temp", type=float)
    t.add_argument("gpu_fan", type=float)
    t.add_argument("--port")
    dm = sub.add_parser("demo", help="sweep all values low -> high -> low to see how the screen reacts")
    dm.add_argument("--seconds", type=float, default=30)
    dm.add_argument("--port")
    args = p.parse_args(argv)

    handlers = {"daemon": cmd_daemon, "status": cmd_status, "sensors": cmd_sensors,
                "install-service": cmd_install, "uninstall-service": cmd_uninstall,
                "setup": cmd_setup, "send": cmd_send, "demo": cmd_demo}
    if args.cmd in (None, "tui"):
        if not sys.stdout.isatty():
            p.error("the TUI needs a terminal; see `redragon-aio --help` for commands")
        from . import tui
        tui.main()
        return 0
    return handlers[args.cmd](args) or 0


if __name__ == "__main__":
    sys.exit(main())
