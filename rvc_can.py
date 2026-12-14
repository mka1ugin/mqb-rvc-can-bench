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
# Вариант из full_startup (чуть другие биты в байтах 0/2) — для эксперимента PLA
PH_PLA = bytes.fromhex("0200470174460068")

# Сопутствующие кадры из switch_modes / minimize, пока открыт ракурс 2 (параллельная)
# 0x3DA byte7 в машине при view 02 = 0x04 (не 0x02)
DA_BYTE7_PARK = 0x04
# Gateway_73 (0x3DC): в трассе меняется только data[2]; берём частый payload
DC_PARK = bytes.fromhex("0088401002050002")
# Частый соседний ID в minimize вокруг Parkhilfe
ID663_PARK = bytes.fromhex("6028200E0DC22C04")
ID65A_PARK = bytes.fromhex("0000030800003C40")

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
# UI и шина — одно и то же: 30..70 (0x1E..0x46), середина 50 (0x32)
PIC_RAW_MIN = 0x1E  # 30
PIC_RAW_MAX = 0x46  # 70
PIC_RAW_DEFAULT = 0x32  # 50


def clamp_picture(value: int) -> int:
    return max(PIC_RAW_MIN, min(PIC_RAW_MAX, int(value)))


def bap_setget_color(raw: int) -> bytes:
    """FCT 0x17 Color — заголовок 22 D7."""
    return bytes([0x22, 0xD7, clamp_picture(raw) & 0xFF, 0x00])


def bap_setget_contrast(raw: int) -> bytes:
    """FCT 0x18 Contrast — заголовок 22 D8."""
    return bytes([0x22, 0xD8, clamp_picture(raw) & 0xFF, 0x00])


def bap_setget_brightness(raw: int) -> bytes:
    """FCT 0x19 Brightness — заголовок 22 D9."""
    return bytes([0x22, 0xD9, clamp_picture(raw) & 0xFF, 0x00])


class Alive3C0:
    """Klemmen_Status_01 (0x3C0): бегущий 16-бит LE-счётчик, байты 2..3 = 03 00."""

    def __init__(self, start: int = 0x0600) -> None:
        self.ctr = start

    def frame(self) -> bytes:
        self.ctr = (self.ctr + 0x100) & 0xFFFF
        return bytes([self.ctr & 0xFF, self.ctr >> 8, 0x03, 0x00])


# --- ESP_20 (0x65D): ключ к «Process stopped» на ракурсе 2 (стендовый minimize) ---
# CANSim4 / opendbc: Gateway/ESP, период 1000 мс, CRC8H2F + таблица констант по счётчику.
ESP20_ID = 0x65D
# Хвост из switch_modes при активном PDC/view2: Zaehnezahl=0x2B, … 82 80
ESP20_BODY = bytes.fromhex("2B1200008280")  # bytes[2..7]
ESP20_BYTE1_HI = 0x30  # BR_Systemart / SpannungsAnf как в трассе (ctr в младшем ниббле)
ESP20_XOR = (
    0xAC,
    0xB3,
    0xAB,
    0xEB,
    0x7A,
    0xE1,
    0x3B,
    0xF7,
    0x73,
    0xBA,
    0x7C,
    0x9E,
    0x06,
    0x5F,
    0x02,
    0xD9,
)


def _crc8h2f_table() -> list[int]:
    table: list[int] = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = ((crc << 1) ^ 0x2F) & 0xFF if (crc & 0x80) else (crc << 1) & 0xFF
        table.append(crc)
    return table


_CRC8H2F = _crc8h2f_table()


def esp20_checksum(data: bytes | bytearray) -> int:
    """Volkswagen MQB checksum для ESP_20 (как opendbc volkswagen_mqb_meb_checksum)."""
    crc = 0xFF
    for i in range(1, len(data)):
        crc ^= data[i]
        crc = _CRC8H2F[crc]
    crc ^= ESP20_XOR[data[1] & 0x0F]
    crc = _CRC8H2F[crc]
    return crc ^ 0xFF


class Esp20:
    """Циклический ESP_20 с живым счётчиком и корректным CRC."""

    def __init__(self, start_ctr: int = 0) -> None:
        self.ctr = start_ctr & 0x0F

    def frame(self) -> bytes:
        body = bytearray(8)
        body[1] = ESP20_BYTE1_HI | (self.ctr & 0x0F)
        body[2:8] = ESP20_BODY
        body[0] = esp20_checksum(body)
        self.ctr = (self.ctr + 1) & 0x0F
        return bytes(body)
