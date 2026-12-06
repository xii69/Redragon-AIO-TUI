# Redragon AIO LCD serial protocol

Reverse-engineered from **CpuTemp 1.0.4** (Electron app, main process shipped as V8
bytecode). The app was run under Wine with its serial binding redirected to a TCP socket
and bridged to the real device with `socat -x`, which logged every byte in both
directions.

## Transport

- USB: WCH CH340 USB-serial bridge, `1a86:7523` → `/dev/ttyUSB*` (kernel `ch341` driver)
- 115200 baud, 8 data bits, no parity, 1 stop bit, no flow control
- The device never talks first; it only answers.

## Messages

Every host message is `[type] [payload length] [payload...]`.

### Handshake

| Direction | Bytes | Meaning |
|---|---|---|
| host → device | `02 01 00` | type 2 (connect), length 1, payload `00` |
| device → host | `31` | ASCII `"1"`: ready |

CpuTemp sends this to every candidate port and treats the first one that answers as the
cooler. It repeats every 3 s until it gets an answer.

### Status (sent every 1, 3 or 5 s)

| Direction | Bytes |
|---|---|
| host → device | `01 0A` + 10 bytes payload |
| device → host | `21` (ASCII `"!"`: acknowledged) |

Payload: five **big-endian unsigned 16-bit** values:

| Offset | Value | Unit |
|---|---|---|
| 0 | CPU temperature | °C × 10 |
| 2 | Pump speed | rpm |
| 4 | CPU fan speed | rpm |
| 6 | GPU temperature | °C × 10 |
| 8 | GPU fan speed | rpm |

Example captured from CpuTemp fed with 57 °C / 2345 rpm / 0 rpm / 61 °C / 1500 rpm:

```
01 0a  02 3a  09 29  00 00  02 62  05 dc
       570    2345   0      610    1500
```

When a field is disabled in CpuTemp's settings it sends 0 for it.

## Not yet decoded

CpuTemp also contains code for transferring files to the device (`transportFile`,
images/video) and checking fan firmware versions. Those messages were never observed on
this hardware and aren't implemented. Captures from other models are welcome.
