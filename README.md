# Redragon AIO TUI

Linux replacement for **CpuTemp**, the Windows-only app that feeds the little LCD on
Redragon AIO liquid coolers. It shows your CPU temperature, pump speed, CPU fan speed,
GPU temperature and GPU fan speed on the cooler's screen, and gives you a terminal
dashboard to pick which sensor goes where.

```
 Redragon AIO · LCD controller                                              v0.1.0
 ──────────────────────────────────────────────────────────────────────────────────
  Screen  ● connected  /dev/redragon-aio  ·  updated 0.4s ago
  Service ● running  ·  starts at login
 ──────────────────────────────────────────────────────────────────────────────────
    Shown on screen                                         Source
  ▸  CPU temp    46.9 °C   ██████████████░░░░░░░░░░░░░░░░   k10temp · Tctl
     Pump        2732 rpm  ███████████████████████████░░░   nct6799 · fan2
     CPU fan      975 rpm  ██████████░░░░░░░░░░░░░░░░░░░░   nct6799 · fan3
     GPU temp    41.0 °C   ████████████░░░░░░░░░░░░░░░░░░   amdgpu · edge
     GPU fan        0 rpm  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░   amdgpu · fan1
     Speed      ‹ High 1 s ›                                how often the screen updates
```

- No dependencies: Python 3.9+ standard library only (curses).
- Background service (systemd user unit) keeps the screen updated, starts at login and
  reconnects when the cooler is unplugged or the PC wakes up.
- Picks sensible sensors automatically (AMD `k10temp`, Intel `coretemp`, `amdgpu`,
  `nvidia-smi`, motherboard Super-I/O fan headers) and lets you change any of them with
  live readings in the picker.
- The TUI never touches the serial port itself, so it can run alongside the service.

## Is my cooler supported?

Your cooler is very likely supported if:

- the Windows software for its screen is **CpuTemp** (`CpuTemp.exe`, from cputemp.com), and
- `lsusb` shows **`1a86:7523 QinHeng Electronics CH340 serial converter`** while the
  cooler's USB cable is plugged in.

Tested on: a Redragon AIO with CpuTemp 1.0.4, Arch Linux, Ryzen 5 9600X, ASUS PRIME
A620AM-K, Radeon RX 9060 XT. If it works (or doesn't) on yours, please open an issue
with the model name.

> The CH340 is a generic USB-serial chip also used by Arduino clones. The program only
> treats a port as the cooler after it answers the cooler's handshake.

## Install

```sh
git clone https://github.com/xii69/Redragon-AIO-TUI.git
cd Redragon-AIO-TUI
./install.sh
```

The installer copies the program to `~/.local/share/redragon-aio`, puts a
`redragon-aio` command in `~/.local/bin`, and then asks to:

1. **Set up permissions (sudo):** installs a udev rule
   (`/etc/udev/rules.d/70-redragon-aio.rules`) so your login can use the cooler's serial
   port and it gets a stable name, `/dev/redragon-aio`. If no motherboard fan sensors are
   visible it also loads the `nct6775` driver and enables it at boot.
2. **Install the background service:** `~/.config/systemd/user/redragon-aio.service`,
   enabled and started.

`./install.sh -y` answers yes to both; `--no-setup` / `--no-service` skip them.

Or with pipx: `pipx install git+https://github.com/xii69/Redragon-AIO-TUI.git`, then
`redragon-aio setup` and `redragon-aio install-service`.

## Use

Run `redragon-aio` to open the dashboard.

| Key | Action |
|---|---|
| `↑` `↓` | move between rows |
| `enter` | choose the sensor for the selected field (or "Off", which sends 0) |
| `←` `→` | update speed: Low (5 s), Mid (3 s), High (1 s), the same levels as CpuTemp |
| `s` | start / stop the background service |
| `a` | turn start-at-login on / off |
| `p` | permissions + fan sensor setup (asks for your sudo password) |
| `l` | show the service log |
| `r` | rescan sensors |
| `q` | quit (the service keeps running) |

Changes are saved to `~/.config/redragon-aio/config.json` and picked up by the running
service within a second; no restart needed.

Commands:

```
redragon-aio                  dashboard
redragon-aio status           one-shot status of port, service and values
redragon-aio sensors          list every temperature / fan sensor with its id
redragon-aio daemon [-v]      run the updater in the foreground (what the service runs)
redragon-aio setup            udev rule + fan sensor driver (sudo)
redragon-aio install-service  install, enable and start the user service
redragon-aio uninstall-service
redragon-aio send 50 2500 1000 45 800   send fixed values once (testing)
redragon-aio demo             sweep all values low -> high -> low (pauses the service)
```

## Troubleshooting

**Screen shows "not found".** Check `lsusb` for `1a86:7523`. The cooler's screen is
powered and connected over a separate internal USB header cable; make sure it's plugged
into the motherboard.

**"No permission for /dev/ttyUSB0".** Press `p` in the dashboard or run
`redragon-aio setup`. Alternatively add yourself to the serial group (`uucp` on Arch,
`dialout` on Debian/Ubuntu/Fedora) and log in again.

**Pump / CPU fan show 0.** Linux needs a driver for your motherboard's fan controller.
`redragon-aio setup` tries `nct6775` (most ASUS, MSI and ASRock boards). Gigabyte boards
usually use ITE chips that need the out-of-tree `it87` driver (AUR `it87-dkms-git`).
Running `sudo sensors-detect` (lm_sensors) also helps. Then press `r` to rescan.

**Pump and CPU fan swapped.** Select the row, press `enter`, and pick the other fan
header. Pumps run at a steady ~2000-3000 rpm; fans are slower and change with load.

**GPU fan shows 0.** Most modern GPUs stop their fans at idle; it's real. NVIDIA's
proprietary driver doesn't expose fan RPM, so only the temperature is available there.

**ModemManager grabs the port.** On some distros ModemManager probes new serial
devices. If the screen connects only sometimes, run
`sudo systemctl disable --now ModemManager` (if you don't use a mobile modem).

**Brightness.** CpuTemp 1.0.4 has no brightness control. Its only Low/Mid/High
setting is the update speed, which this tool has too. If your version of the official app
can change brightness, please open an issue with the app version.

**The side bars only loop an animation.** CpuTemp sends nothing but the five values above,
so the bars most likely animate on their own. Run `redragon-aio demo` and
watch them; if yours react, please report it.

## Uninstall

```sh
./uninstall.sh          # keeps your config
./uninstall.sh --purge  # also removes ~/.config/redragon-aio
```

## How it works

The protocol was reverse-engineered from CpuTemp 1.0.4 by capturing its serial traffic;
see [PROTOCOL.md](PROTOCOL.md).

## Disclaimer

Not affiliated with or endorsed by Redragon or the authors of CpuTemp. "Redragon" is a
trademark of its owner and is used here only to describe compatible hardware. Use at your
own risk.

## License

MIT
