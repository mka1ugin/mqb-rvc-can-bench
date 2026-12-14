# MQB RVC CAN Bench

<p align="center">
  <strong>Bench control for VW MQB Rear View Camera (RVC High)</strong><br/>
  Activate video · switch views · drive dynamic guidelines — over CAN / BAP
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white"/>
  <img alt="CAN" src="https://img.shields.io/badge/CAN-500%20kbit%2Fs-orange"/>
  <img alt="BAP" src="https://img.shields.io/badge/BAP-LSG%200x0B%20VPS-6f42c1"/>
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green"/>
</p>

---

## What this is

A small Windows-friendly toolkit that **emulates the car side** (MIB ASG + a few gateway frames) so an MQB **RVC High** camera lights its video output on a bench display — without a full vehicle bus replay.

| Tool | Role |
|------|------|
| `rvc_gui.py` | GUI: COM port, Reverse / PDC start, 4 views, steering + picture sliders |
| `activate_video.py` | Headless CLI activation |
| `rvc_can.py` | Shared IDs, BAP helpers, angle encoding |

> **Safety:** use on an isolated bench. Do not inject these frames into a vehicle while driving.

---

## Quick start

```bash
pip install -r requirements.txt
python rvc_gui.py
```

1. Select the Canable COM port → **Connect**
2. Choose **Reverse** or **PDC button** → **Start camera**
3. Use **View 1–4** and the steering slider for guidelines

CLI alternative:

```bash
python activate_video.py --channel COM3 --mode reverse --hold 60
python activate_video.py --channel COM3 --mode pdc --hold 60
```

---

## Minimal CAN set (bench-proven)

You do **not** need a full Infotainment bus dump. Three logical pieces are enough:

| Piece | CAN ID | Purpose |
|-------|--------|---------|
| Keep-alive | `0x3C0` Klemmen_Status_01 | Rolling counter (“ignition / terminal” alive) |
| Trigger R | `0x3DB` Gateway_72 | Reverse-lamp related bits → camera offers display |
| Trigger PDC | `0x497` Parkhilfe_01 | Last byte `0x60→0x68` → same offer without reverse |
| Display / views | `0x17330B00` BAP ASG | `SetGet VPS_Display` = `22 DA 11 01 01 xx` |
| Steering lines | `0x3DA` Gateway_71 | Encoded wheel angle for dynamic overlays |

Camera answers on **`0x17330B10`**. Success looks like:

- `42 DA 11 01 01 xx` — display / view accepted  
- `42 E2 01 01` — SysState active  

Rejection / not ready often looks like `42 DA 10 …` with SysState `00 01`.

---

## Architecture

```mermaid
flowchart LR
  PC["PC + Canable\nSLCAN 500 kbit/s"]
  CAM["RVC High\n5Q0 / 6C-class"]
  DISP["Analog / LVDS\ndisplay"]

  PC -->|"0x3C0 + trigger\n+ BAP 0x17330B00"| CAM
  CAM -->|"BAP 0x17330B10"| PC
  CAM -->|video| DISP
```

---

## Documentation

The full protocol and how-to guide (BAP header, sequences, views, steering bit layout, troubleshooting):

**[docs/CAMERA_CAN_BAP.md](docs/CAMERA_CAN_BAP.md)**

BAP framing reference (community): [MIGINC/BAP_RE](https://github.com/MIGINC/BAP_RE)

---

## Hardware notes

- **Bus:** MQB Infotainment-style segment, **500 kbit/s**, high-speed CAN  
- **Adapter:** MKS Canable PRO (or compatible) in **SLCAN** mode — appears as a COM port on Windows  
- **Termination:** 120 Ω as required by your harness  
- **Camera:** RVC High with BAP on LSG `0x0B` (example part family `5Q0 980 556 *`)  
- **Power:** camera supply + ground; video out to a monitor the camera supports  

---

## Project layout

```
mqb-rvc-can-bench/
├── rvc_gui.py           # GUI
├── activate_video.py    # CLI activate
├── rvc_can.py           # shared helpers
├── requirements.txt
├── LICENSE
├── README.md
└── docs/
    └── CAMERA_CAN_BAP.md
```

No vehicle log files are included in this repository.

---

## License

MIT — see [LICENSE](LICENSE).
