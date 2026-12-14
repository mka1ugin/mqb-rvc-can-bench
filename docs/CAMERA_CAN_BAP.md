# MQB RVC High — CAN & BAP bench guide

Complete reference for bringing up an MQB rear-view camera on the bench: wiring, BAP framing, activation paths, view modes, and dynamic guidelines.

---

## Table of contents

1. [Overview](#1-overview)
2. [Hardware & bus](#2-hardware--bus)
3. [Roles: ASG vs FSG](#3-roles-asg-vs-fsg)
4. [BAP on the wire](#4-bap-on-the-wire)
5. [Camera LSG 0x0B (VPS)](#5-camera-lsg-0x0b-vps)
6. [Session start (handshake)](#6-session-start-handshake)
7. [Video activation](#7-video-activation)
8. [View modes](#8-view-modes)
8a. [Picture: color / contrast / brightness](#8a-picture-color--contrast--brightness)
9. [Dynamic guidelines & steering](#9-dynamic-guidelines--steering)
10. [Keep-alive frames](#10-keep-alive-frames)
11. [Using the software](#11-using-the-software)
12. [Status decode cheat-sheet](#12-status-decode-cheat-sheet)
13. [Troubleshooting](#13-troubleshooting)
14. [References](#14-references)

---

## 1. Overview

On MQB, the **RVC High** unit is a real ECU (diagnostic address family **6C**). It speaks:

| Layer | What |
|-------|------|
| **Plain CAN** | Vehicle context: terminals, reverse, park-assist button, steering angle |
| **BAP** | Display protocol with the head unit (MIB): config, properties, view selection |

The bench PC **pretends to be the MIB (ASG)** plus a thin slice of the gateway. The camera (FSG) still owns video encoding and overlays.

```mermaid
sequenceDiagram
    participant PC as Bench PC (ASG)
    participant GW as Emulated gateway frames
    participant RVC as Camera (FSG)
    participant Scr as Display

    PC->>RVC: BAP Get Config / GetAll
    RVC-->>PC: BAP-Config, StatusAll, heartbeats
    GW->>RVC: 0x3C0 alive + R or PDC trigger
    RVC-->>PC: VPS_Display F1 (offer)
    PC->>RVC: SetGet VPS_Display 11 + view
    RVC-->>PC: Status 11 + SysState 01
    RVC->>Scr: Video + overlays
```

---

## 2. Hardware & bus

### Checklist

| Item | Notes |
|------|--------|
| Camera | MQB RVC High (BAP LSG `0x0B`) |
| Power | Stable camera supply + ground |
| CAN H/L | Twisted pair to adapter |
| Terminator | 120 Ω if the harness does not already terminate |
| Adapter | Canable / candleLight-class, **SLCAN**, 500 kbit/s |
| Display | Camera video output (CVBS / Fakra / whatever your unit exposes) |

### Bit rate

MQB Infotainment BAP for this camera runs at **500 kbit/s** high-speed CAN with **29-bit extended IDs** for BAP.

### Adapter tip (Windows)

MKS Canable PRO typically enumerates as a **COM port**. This project opens it with `python-can` interface `slcan`.

---

## 3. Roles: ASG vs FSG

| Role | German | Who | MQB CAN ID (camera LSG) |
|------|--------|-----|-------------------------|
| **ASG** | Anzeigesteuergerät | Display / MIB (here: your PC) | `0x17330B00` |
| **FSG** | Funktionssteuergerät | Camera | `0x17330B10` |

On MQB the LSG number is **also** embedded in the CAN ID (`…0B…` = LSG `0x0B`), but the **2-byte BAP header inside the payload still carries LSG + function** — same framing as PQ.

---

## 4. BAP on the wire

Community framing docs: [MIGINC/BAP_RE — Frames](https://github.com/MIGINC/BAP_RE/blob/main/docs/protocol/frames.md).

### Header (16 bits)

```
byte 0:  0 | OOO | LLLL
byte 1:  LL | FFFFFF

O = opcode (3 bits)
L = LSG (6 bits, split across the two bytes)
F = function ID (6 bits)
```

### Useful opcodes

| Op | Name | Typical sender |
|----|------|----------------|
| 1 | Get / GetAll | ASG |
| 2 | SetGet | ASG |
| 3 | HeartbeatStatus | FSG |
| 4 | Status / StatusAll | FSG |

### Example — Get BAP-Config for LSG `0x0B`, FCT `0x02`

```
opcode=1, LSG=0x0B, FCT=0x02  →  header bytes  12 C2
CAN:  0x17330B00   data: 12 C2
```

### Example — SetGet VPS_Display (FCT `0x1A`) view 1

```
opcode=2, LSG=0x0B, FCT=0x1A  →  header  22 DA
payload: 11 01 01 01
CAN:  0x17330B00   data: 22 DA 11 01 01 01
```

`DA` is not “magic hex” — it is the packed header for function **`0x1A` (VPS_Display)**.

---

## 5. Camera LSG 0x0B (VPS)

Logical name in car menus: **VPS / RVC**. DF **5.5** is common on later MQB High cameras (BAP-Config ends with `05 05`).

Selected functions (names from the public catalogue):

| FCT | Name | Bench relevance |
|-----|------|-----------------|
| `0x02` | BAP-Config | Version / DF announce |
| `0x01` | GetAll / StatusAll | Cache sync after connect |
| `0x1A` | VPS_Display | **On/off + view** |
| `0x22` | SysState | Active video session indicator |
| `0x17`–`0x19` | Color / Contrast / Brightness | Image tweaks (SetGet) |
| `0x04` | HeartBeat | Heartbeat period property |

Full catalogues: [BAP_RE LSG 0x0B](https://github.com/MIGINC/BAP_RE/blob/main/docs/catalogue/lsg0B-rvc-df5.5.md).

---

## 6. Session start (handshake)

The FSG may announce itself; the ASG should still:

1. **Get BAP-Config** — `12 C2` on `0x17330B00`
2. Wait for `02 C2 …` (or Reset) from `0x17330B10`
3. **GetAll** — `12 C1`
4. Receive segmented **StatusAll** (`80 … 42 C1 …` + continuation frames)
5. Listen to **HeartbeatStatus** rotation (`32 …`)

```mermaid
sequenceDiagram
    participant ASG as ASG (PC)
    participant FSG as FSG (camera)
    ASG->>FSG: 12 C2  Get BAP-Config
    FSG-->>ASG: 02 C2 03 01 0B 00 05 05
    ASG->>FSG: 12 C1  GetAll
    FSG-->>ASG: StatusAll (segmented)
    loop Heartbeat period
        FSG-->>ASG: HeartbeatStatus (rotating FCT)
    end
```

This alone does **not** turn video on. You still need a **vehicle trigger** + **VPS_Display SetGet**.

---

## 7. Video activation

### Mental model

| Step | Who | Meaning |
|------|-----|---------|
| Context | Gateway / park module | “Reverse” or “PDC UI open” |
| Offer | Camera | `VPS_Display` status **`F1`** |
| Accept | ASG | SetGet **`11 01 01 xx`** |
| Confirm | Camera | Status **`11 …`** + SysState **`01 01`** |

On the bench the PC both **creates the context** and **accepts** the display.

### Path A — Reverse gear

| ID | Name | Action |
|----|------|--------|
| `0x3C0` | Klemmen_Status_01 | Cyclic alive counter |
| `0x3DB` | Gateway_72 | Assert reverse-related bits (see payloads in `rvc_can.py`) |
| `0x17330B00` | BAP ASG | Periodic `22 DA 11 01 01 01` |

```mermaid
sequenceDiagram
    participant PC as Bench
    participant RVC as Camera
    PC->>RVC: BAP handshake
    loop ~50 ms
        PC->>RVC: 0x3C0 alive
        PC->>RVC: 0x3DB reverse ON
    end
    RVC-->>PC: 42 DA F1 …
    PC->>RVC: 22 DA 11 01 01 01
    RVC-->>PC: 42 DA 11 01 01 01
    RVC-->>PC: 42 E2 01 01
```

### Path B — PDC / park button

Reverse stays **off**. Instead:

| ID | Name | Action |
|----|------|--------|
| `0x3C0` | Klemmen_Status_01 | Same alive counter |
| `0x497` | Parkhilfe_01 | Last byte **`0x60 → 0x68`** (PDC active pattern used here) |
| `0x17330B00` | BAP ASG | Same SetGet `DA 11` |

> Note: in a real car, `0x3DA` byte 7 often moves `00 → 14` around the PDC event. On the bench, **`0x497` + `0x3C0` + BAP** is enough; `0x3DA` is reserved for **steering**, not required as the PDC trigger.

### Payloads used by this repo

Defined in [`rvc_can.py`](../rvc_can.py):

| Constant | Role |
|----------|------|
| `DB_OFF` / `DB_ON` | Gateway_72 reverse inactive / active |
| `PH_OFF` / `PH_ON` | Parkhilfe idle / PDC-active |
| `Alive3C0` | Incrementing LE counter, trailer bytes `03 00` |

---

## 8. View modes

Once `VPS_Display` is in the `11` state, change the **last byte** of the SetGet:

```text
22 DA 11 01 01 xx
              └─ view code
```

| UI button | `xx` | Typical purpose |
|----------:|------|-----------------|
| View 1 | `01` | Standard rear view |
| View 2 | `02` | Parking / parallel assist style |
| View 3 | `08` | Hitch / tow alignment view |
| View 4 | `07` | Wide / fish-eye style |

Camera should echo:

```text
42 DA 11 01 01 xx
```

with the same `xx`.

```mermaid
stateDiagram-v2
    [*] --> Off: DA 00 / no trigger
    Off --> Offer: vehicle trigger
    Offer --> View1: SetGet …01
    View1 --> View2: SetGet …02
    View2 --> View3: SetGet …08
    View3 --> View4: SetGet …07
    View4 --> View1: SetGet …01
    View1 --> Off: SetGet DA 00 / stop
```

---

## 8a. Picture: color / contrast / brightness

With the session active, the ASG writes three fixed 2-byte properties (plus the usual 2-byte BAP header):

| Control | FCT | SetGet (MIB → cam) | Status (cam → MIB) |
|---------|-----|--------------------|--------------------|
| Color | `0x17` | `22 D7 VV 00` | `42 D7 VV 01` |
| Contrast | `0x18` | `22 D8 VV 00` | `42 D8 VV 01` |
| Brightness | `0x19` | `22 D9 VV 00` | `42 D9 VV 01` |

`VV` is a single raw byte on the bus. UI ends **0% / 100%** correspond to **`0x1E` / `0x46`** (30 / 70 decimal). Mid-scale is about **`0x32`**. Linear map used by the GUI:

```text
raw = 0x1E + round((0x46 - 0x1E) * percent / 100)
```

Example: brightness 50% → `22 D9 32 00` → camera answers `42 D9 32 01` (typically within ~20 ms).

> The trailing `00` / `01` nibble pair is always seen that way in captures; treat `01` on the Status as “camera echoed the value”, not a universal success code for every BAP property.

## 9. Dynamic guidelines & steering

Guidelines track **steering** carried in **`0x3DA` Gateway_71** (100 ms class message in vehicle docs).

### Field layout (bench encoding)

Index bytes from 0:

```text
0x3DA DLC8
[0][1][2][3][4][5][6][7]
                 └─┬─┘
                   │
        word = data[5] | (data[6] << 8)
        direction = (word >> 2) & 1     # 0 = left, 1 = right
        magnitude = word >> 3           # 13-bit, ~0.1° / count
```

Byte 7 is **not** part of the angle field (in-car it also carries unrelated status bits). This project keeps a stable `byte7` while sweeping angle.

### Encoding helper

```python
word = (magnitude << 3) | ((direction & 1) << 2)
data[5] = word & 0xFF
data[6] = (word >> 8) & 0xFF
```

GUI slider uses **signed tenths of a degree** (−4500…+4500 ≈ ±450°).

| Slider | Direction bit | Lines |
|--------|---------------|-------|
| 0 | either / center | Straight |
| &gt; 0 | 1 (right) | Curve one way |
| &lt; 0 | 0 (left) | Curve the other way |

---

## 10. Keep-alive frames

### `0x3C0` Klemmen_Status_01

Without a moving counter the camera often accepts a trigger briefly, then falls back to `DA 10` / SysState `00 01`.

This project sends:

```text
ctr_lo, ctr_hi, 0x03, 0x00
```

with `ctr` increased by `0x0100` each tick (~50 ms loop).

### Periodic BAP refresh

While video is up, re-send:

```text
22 DA 11 01 01 <current_view>
```

about every **500 ms** so the session does not go stale if heartbeats are sparse on a quiet bus.

---

## 11. Using the software

### GUI — `rvc_gui.py`

| Control | Action |
|---------|--------|
| COM list + Connect | Open SLCAN @ 500 kbit/s |
| Reverse / PDC | Select trigger path |
| Start camera | Handshake + assert trigger + DA 11 |
| View 1–4 | SetGet view byte |
| Steering slider | Update `0x3DA` each TX cycle |
| Color / Contrast / Brightness | SetGet `D7` / `D8` / `D9` when sliders move |
| Status DA / E2 | Last camera BAP statuses |

### CLI — `activate_video.py`

```bash
python activate_video.py --channel COM3 --mode reverse --hold 60
python activate_video.py --channel COM3 --mode pdc --hold 30
```

Exit code `0` if final state is `DA=42da11010101` and `E2` starts with `42e201`.

---

## 12. Status decode cheat-sheet

| Camera frame | Meaning |
|--------------|---------|
| `42 DA F0 …` | Idle / offer low |
| `42 DA F1 …` | Camera requests display |
| `42 DA 11 01 01 xx` | Display on, view `xx` |
| `42 DA 10 …` | Not accepted / not ready |
| `42 DA 00 …` | Display cleared |
| `42 E2 01 01` | SysState active |
| `42 E2 00 01` | SysState inactive |
| `32 DA 11 …` | Heartbeat of current display property |

---

## 13. Troubleshooting

| Symptom | Likely cause | What to try |
|---------|--------------|-------------|
| No CAN RX at all | Wrong COM / bitrate / wiring | 500 kbit/s, check H/L, termination |
| Config OK, always `DA 10` | Missing `0x3C0` or trigger | Confirm reverse **or** PDC path; watch counter |
| Flash of video then black | Keep-alive stopped | Do not stop the TX loop; keep `0x3C0` |
| Views do not change | Still off / wrong session | Wait for `DA 11` before view clicks |
| Lines frozen | `0x3DA` not updating | Move slider; confirm TX of `0x3DA` |
| Adapter busy | Another app holds COM | Close candump / other tools |

---

## 14. References

| Resource | Use |
|----------|-----|
| [MIGINC/BAP_RE](https://github.com/MIGINC/BAP_RE) | BAP framing, opcodes, LSG catalogues |
| Digiteq CANSim4 user manual | MQB Infotainment ID names (`Gateway_71/72`, `Klemmen_Status_01`, …) |
| opendbc `vw_mqb*.dbc` | Signal names (e.g. reverse lamp on Gateway_72) — verify against your platform |

---

*This document describes a **bench emulation** pattern. Message layouts can vary by gateway generation; treat payloads in `rvc_can.py` as a known-working starting point, not a factory specification.*
