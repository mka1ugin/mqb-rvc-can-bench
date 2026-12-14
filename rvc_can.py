#!/usr/bin/env python3
"""Общие хелперы CAN / BAP для стендового управления MQB RVC High."""

from __future__ import annotations

import can

# --- BAP LSG 0x0B (VPS / RVC) на Infotainment MQB ---
ASG_ID = 0x17330B00  # MIB / наш эмулятор → камера
FSG_ID = 0x17330B10  # камера → MIB

# --- Кадры машины ---
DB_OFF = bytes.fromhex("4080000004100154")  # Gateway_72, задний ход ВЫКЛ
DB_ON = bytes.fromhex("4080000244100154")  # Gateway_72, задний ход ВКЛ
PH_OFF = bytes.fromhex("0000000074460060")  # Parkhilfe_01 idle
PH_ON = bytes.fromhex("0200430174460068")  # Parkhilfe_01 PDC активен

# Индекс UI → последний байт VPS_Display SetGet 22 DA 11 01 01 xx
VIEWS = (
    ("Ракурс 1 — стандарт", 0x01),
    ("Ракурс 2 — парковка", 0x02),
    ("Ракурс 3 — фаркоп / прицеп", 0x08),
    ("Ракурс 4 — широкий / fish-eye", 0x07),
)


def send(bus: can.BusABC, arb: int, data: bytes) -> None:
    bus.send(
        can.Message(
            arbitration_id=arb,
            data=data,
            is_extended_id=arb > 0x7FF,
            is_rx=False,
        )
    )


def encode_3da(mag: int, direction: int, byte7: int = 0x02) -> bytes:
    """Кодирование угла руля в Gateway_71 (0x3DA).

    word = data[5] | (data[6] << 8)
    direction = (word >> 2) & 1   # 0 = влево, 1 = вправо
    magnitude = word >> 3         # ~0.1° на отсчёт
    """
    mag = max(0, min(0x1FFF, int(mag)))
    word = (mag << 3) | ((direction & 1) << 2)
    return bytes(
        [0x00, 0x0A, 0xE6, 0x00, 0x00, word & 0xFF, (word >> 8) & 0xFF, byte7]
    )


def signed_to_3da(signed_tenths: int, byte7: int = 0x02) -> bytes:
    """Знаковый угол в 0.1° → кадр 0x3DA (− влево, + вправо)."""
    direction = 1 if signed_tenths >= 0 else 0
    return encode_3da(abs(int(signed_tenths)), direction, byte7=byte7)


def bap_setget_display(view: int = 0x01) -> bytes:
    return bytes([0x22, 0xDA, 0x11, 0x01, 0x01, view & 0xFF])


def bap_get_config() -> bytes:
    return bytes.fromhex("12C2")


def bap_get_all() -> bytes:
    return bytes.fromhex("12C1")


def bap_display_off() -> bytes:
    return bytes.fromhex("22da00000000")


# Картинка: SetGet 22 Dx VV 00 → Status 42 Dx VV 01
# Диапазон шины 0x1E..0x46 ↔ UI 0..100 (проверено на RVC DF 5.x)
PIC_RAW_MIN = 0x1E
PIC_RAW_MAX = 0x46
PIC_RAW_DEFAULT = 0x32  # середина


def ui_percent_to_raw(pct: int) -> int:
    pct = max(0, min(100, int(pct)))
    span = PIC_RAW_MAX - PIC_RAW_MIN
    return PIC_RAW_MIN + int(round(span * pct / 100.0))


def raw_to_ui_percent(raw: int) -> int:
    raw = max(PIC_RAW_MIN, min(PIC_RAW_MAX, int(raw)))
    span = PIC_RAW_MAX - PIC_RAW_MIN
    return int(round(100.0 * (raw - PIC_RAW_MIN) / span))


def bap_setget_color(raw: int) -> bytes:
    """FCT 0x17 Color — заголовок 22 D7."""
    return bytes([0x22, 0xD7, raw & 0xFF, 0x00])


def bap_setget_contrast(raw: int) -> bytes:
    """FCT 0x18 Contrast — заголовок 22 D8."""
    return bytes([0x22, 0xD8, raw & 0xFF, 0x00])


def bap_setget_brightness(raw: int) -> bytes:
    """FCT 0x19 Brightness — заголовок 22 D9."""
    return bytes([0x22, 0xD9, raw & 0xFF, 0x00])


class Alive3C0:
    """Klemmen_Status_01 (0x3C0): бегущий 16-бит LE-счётчик, байты 2..3 = 03 00."""

    def __init__(self, start: int = 0x0600) -> None:
        self.ctr = start

    def frame(self) -> bytes:
        self.ctr = (self.ctr + 0x100) & 0xFFFF
        return bytes([self.ctr & 0xFF, self.ctr >> 8, 0x03, 0x00])
