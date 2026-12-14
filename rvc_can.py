#!/usr/bin/env python3
"""Общие хелперы CAN / BAP для стендового управления MQB RVC High.

Payload собираются по именованным сигналам (не bytes.fromhex):
  BAP — MIGINC/BAP_RE + docs/CAMERA_CAN_BAP.md
  Gateway_72 / ESP_* — opendbc vw_mqb
  Parkhilfe_01 — PQ KMatrix (тот же ID 0x497) + сверка с рабочими стендовыми кадрами
  битовый pack — Intel LE, как WARMW00D can_decode.c
"""

from __future__ import annotations

import can

# --- BAP LSG 0x0B (VPS / RVC) на Infotainment MQB ---
ASG_ID = 0x17330B00  # MIB / наш эмулятор → камера
FSG_ID = 0x17330B10  # камера → MIB
BAP_LSG_VPS = 0x0B

# Opcode (3 бита) — BAP_RE
BAP_OP_GET = 1
BAP_OP_SETGET = 2
BAP_OP_HEARTBEAT = 3
BAP_OP_STATUS = 4

# FCT камеры (LSG 0x0B)
BAP_FCT_GET_ALL = 0x01
BAP_FCT_CONFIG = 0x02
BAP_FCT_COLOR = 0x17
BAP_FCT_CONTRAST = 0x18
BAP_FCT_BRIGHTNESS = 0x19
BAP_FCT_VPS_DISPLAY = 0x1A

# Индекс UI → байт ракурса VPS_Display
VIEWS = (
    ("Вид 1 — стандарт", 0x01),
    ("Вид 2 — парковка", 0x02),
    ("Вид 3 — фаркоп / прицеп", 0x08),
    ("Вид 4 — широкий / fish-eye", 0x07),
)

# Картинка: SetGet value + pad 0x00 → Status value + 0x01
PIC_RAW_MIN = 0x1E  # 30
PIC_RAW_MAX = 0x46  # 70
PIC_RAW_DEFAULT = 0x32  # 50


# ---------------------------------------------------------------------------
# Intel LE bit helpers (WARMW00D / opendbc)
# ---------------------------------------------------------------------------

def can_get_bits(data: bytes | bytearray, start: int, length: int) -> int:
    """Прочитать little-endian сигнал: start — номер LSB, length — ширина в битах."""
    if length <= 0 or length > 64:
        raise ValueError("length")
    raw = 0
    for i in range(min(8, len(data)) - 1, -1, -1):
        raw = (raw << 8) | data[i]
    return (raw >> start) & ((1 << length) - 1)


def can_put_bits(data: bytearray, start: int, length: int, value: int) -> None:
    """Записать little-endian сигнал в data (обычно 8 байт)."""
    if length <= 0 or length > 64:
        raise ValueError("length")
    if len(data) < 8:
        raise ValueError("data must be at least 8 bytes")
    raw = 0
    for i in range(7, -1, -1):
        raw = (raw << 8) | data[i]
    mask = ((1 << length) - 1) << start
    raw = (raw & ~mask) | ((int(value) & ((1 << length) - 1)) << start)
    for i in range(8):
        data[i] = (raw >> (8 * i)) & 0xFF


def send(bus: can.BusABC, arb: int, data: bytes) -> None:
    bus.send(
        can.Message(
            arbitration_id=arb,
            data=data,
            is_extended_id=arb > 0x7FF,
            is_rx=False,
        )
    )


# ---------------------------------------------------------------------------
# BAP framing
# ---------------------------------------------------------------------------

def bap_header(opcode: int, lsg: int, fct: int) -> bytes:
    """Двухбайтовый заголовок BAP: opcode(3)|lsg(6)|fct(6)."""
    op = opcode & 0x7
    lsg_u = lsg & 0x3F
    fct_u = fct & 0x3F
    # b0: 0 | OOO | LLLL(high 4 of LSG) ; b1: LL(low 2) | FFFFFF
    b0 = (op << 4) | (lsg_u >> 2)
    b1 = ((lsg_u & 0x3) << 6) | fct_u
    return bytes([b0, b1])


def bap_frame(opcode: int, lsg: int, fct: int, payload: bytes = b"") -> bytes:
    return bap_header(opcode, lsg, fct) + bytes(payload)


def bap_get_config() -> bytes:
    """Get BAP-Config (FCT 0x02)."""
    return bap_frame(BAP_OP_GET, BAP_LSG_VPS, BAP_FCT_CONFIG)


def bap_get_all() -> bytes:
    """GetAll (FCT 0x01)."""
    return bap_frame(BAP_OP_GET, BAP_LSG_VPS, BAP_FCT_GET_ALL)


def bap_setget_display(view: int = 0x01) -> bytes:
    """SetGet VPS_Display: состояние 0x11, флаги 01 01, ракурс."""
    return bap_frame(
        BAP_OP_SETGET,
        BAP_LSG_VPS,
        BAP_FCT_VPS_DISPLAY,
        bytes([0x11, 0x01, 0x01, view & 0xFF]),
    )


def bap_display_off() -> bytes:
    """SetGet VPS_Display off: состояние 0x00 + нули."""
    return bap_frame(
        BAP_OP_SETGET,
        BAP_LSG_VPS,
        BAP_FCT_VPS_DISPLAY,
        bytes([0x00, 0x00, 0x00, 0x00]),
    )


def clamp_picture(value: int) -> int:
    return max(PIC_RAW_MIN, min(PIC_RAW_MAX, int(value)))


def bap_setget_color(raw: int) -> bytes:
    return bap_frame(
        BAP_OP_SETGET,
        BAP_LSG_VPS,
        BAP_FCT_COLOR,
        bytes([clamp_picture(raw) & 0xFF, 0x00]),
    )


def bap_setget_contrast(raw: int) -> bytes:
    return bap_frame(
        BAP_OP_SETGET,
        BAP_LSG_VPS,
        BAP_FCT_CONTRAST,
        bytes([clamp_picture(raw) & 0xFF, 0x00]),
    )


def bap_setget_brightness(raw: int) -> bytes:
    return bap_frame(
        BAP_OP_SETGET,
        BAP_LSG_VPS,
        BAP_FCT_BRIGHTNESS,
        bytes([clamp_picture(raw) & 0xFF, 0x00]),
    )


# ---------------------------------------------------------------------------
# Gateway_71 (0x3DA) — угол руля
# ---------------------------------------------------------------------------

def encode_3da(mag: int, direction: int, byte7: int = 0x02) -> bytes:
    """Кодирование угла руля в Gateway_71 (0x3DA).

    word @ bytes5..6: direction=(word>>2)&1, magnitude=word>>3 (~0.1°).
    Префикс bytes0..4 — стендовый шаблон (живой угол в word).
    """
    mag = max(0, min(0x1FFF, int(mag)))
    word = (mag << 3) | ((direction & 1) << 2)
    data = bytearray(8)
    data[1] = 0x0A
    data[2] = 0xE6
    data[5] = word & 0xFF
    data[6] = (word >> 8) & 0xFF
    data[7] = byte7 & 0xFF
    return bytes(data)


def signed_to_3da(signed_tenths: int, byte7: int = 0x02) -> bytes:
    """Знаковый угол в 0.1° → кадр 0x3DA (− влево, + вправо)."""
    direction = 1 if signed_tenths >= 0 else 0
    return encode_3da(abs(int(signed_tenths)), direction, byte7=byte7)


# ---------------------------------------------------------------------------
# Gateway_72 (0x3DB) — задний ход
# opendbc: BCM1_Rueckfahrlicht_Schalter @ bit 25
# ---------------------------------------------------------------------------

GW72_ID = 0x3DB
# Стендовый шаблон остальных битов (alt-флаги / ZV / …) из рабочей трассы
_GW72_TEMPLATE = bytes(
    [
        0x40,  # alt-флаги байта 0 (BCM/SMLS/…)
        0x80,  # alt-флаги байта 1
        0x00,
        0x00,  # bit25 (byte3 bit1) = BCM1_Rueckfahrlicht_Schalter
        0x04,  # bit38 (byte4 bit6) тоже встаёт при R в рабочем кадре
        0x10,
        0x01,
        0x54,
    ]
)
# opendbc: BCM1_Rueckfahrlicht_Schalter @ 25; bit38 — соседний флаг из стендового ON
GW72_BIT_RUECKFAHRLICHT = 25
GW72_BIT_REVERSE_AUX = 38  # byte4 bit6: 0x04 → 0x44 вместе с R


def gateway72(*, reverse_light: bool) -> bytes:
    """Gateway_72: reverse_light → Rueckfahrlicht (+ стендовый aux @38)."""
    data = bytearray(_GW72_TEMPLATE)
    on = 1 if reverse_light else 0
    can_put_bits(data, GW72_BIT_RUECKFAHRLICHT, 1, on)
    can_put_bits(data, GW72_BIT_REVERSE_AUX, 1, on)
    return bytes(data)


DB_OFF = gateway72(reverse_light=False)
DB_ON = gateway72(reverse_light=True)


# ---------------------------------------------------------------------------
# Parkhilfe_01 (0x497)
# PQ KMatrix: PH_Systemzustand / PH_Display_Kundenwunsch / частоты / громкости.
# Byte7 Intel: Systemzustand@2:3, Display@5:2, KD_Fehler@7:1
# ---------------------------------------------------------------------------

PH_ID = 0x497

# PH_Systemzustand (PQ)
PH_SYS_AUS = 0  # Anlage_aus
PH_SYS_RGANG = 1  # Anlage_wg_RGang_akt
PH_SYS_MAN = 2  # Anlage_man_akt (кнопка PDC)
PH_SYS_AUTO = 3  # Anlage_auto_akt

# PH_Display_Kundenwunsch
PH_DISP_AUS = 0
PH_DISP_GRAPHIK = 1
PH_DISP_REAR_VIEW = 2
PH_DISP_AUTO = 3

# Стендовые тон/громкость (одни и те же в PH_OFF и PH_ON)
PH_FREQ_HINTEN = 4
PH_LAUT_HINTEN = 7
PH_FREQ_VORN = 6
PH_LAUT_VORN = 4

# Доп. байты при активном PDC (рабочий PH_ON): точная нарезка byte2 — из трассы
PH_PDC_BYTE2 = 0x43
PH_PDC_BYTE3 = 0x01  # в т.ч. признак аудио/PLA-соседства в стендовом кадре
PH_PDC_WEG_RAW = 2  # PH_Freie_Weglaenge_Heck, raw (×0.01 m в PQ)


def parkhilfe01(
    *,
    systemzustand: int = PH_SYS_AUS,
    display_kundenwunsch: int = PH_DISP_AUTO,
    frequenz_hinten: int = PH_FREQ_HINTEN,
    lautstaerke_hinten: int = PH_LAUT_HINTEN,
    frequenz_vorn: int = PH_FREQ_VORN,
    lautstaerke_vorn: int = PH_LAUT_VORN,
    freie_weglaenge_heck_raw: int = 0,
    kd_fehler: int = 0,
    pdc_aux: bool = False,
) -> bytes:
    """Собрать Parkhilfe_01 по именованным полям PQ + стендовые PDC-aux."""
    data = bytearray(8)
    data[0] = int(freie_weglaenge_heck_raw) & 0xFF
    if pdc_aux:
        data[2] = PH_PDC_BYTE2
        data[3] = PH_PDC_BYTE3
    data[4] = (int(lautstaerke_hinten) & 0xF) << 4 | (int(frequenz_hinten) & 0xF)
    data[5] = (int(lautstaerke_vorn) & 0xF) << 4 | (int(frequenz_vorn) & 0xF)
    can_put_bits(data, 7 * 8 + 2, 3, systemzustand)
    can_put_bits(data, 7 * 8 + 5, 2, display_kundenwunsch)
    can_put_bits(data, 7 * 8 + 7, 1, kd_fehler)
    return bytes(data)


PH_OFF = parkhilfe01(systemzustand=PH_SYS_AUS, pdc_aux=False)
PH_ON = parkhilfe01(
    systemzustand=PH_SYS_MAN,
    freie_weglaenge_heck_raw=PH_PDC_WEG_RAW,
    pdc_aux=True,
)


# ---------------------------------------------------------------------------
# VW MQB CRC8H2F (opendbc volkswagen_mqb_checksum)
# ---------------------------------------------------------------------------

def _crc8h2f_table() -> list[int]:
    table: list[int] = []
    for i in range(256):
        crc = i
        for _ in range(8):
            crc = ((crc << 1) ^ 0x2F) & 0xFF if (crc & 0x80) else (crc << 1) & 0xFF
        table.append(crc)
    return table


_CRC8H2F = _crc8h2f_table()


def vw_mqb_checksum(data: bytes | bytearray, xor_table: tuple[int, ...] | int) -> int:
    """Volkswagen MQB AUTOSAR CRC8H2F + XOR-паддинг по счётчику (opendbc)."""
    crc = 0xFF
    for i in range(1, len(data)):
        crc ^= data[i]
        crc = _CRC8H2F[crc]
    counter = data[1] & 0x0F
    pad = xor_table[counter] if isinstance(xor_table, tuple) else int(xor_table)
    crc ^= pad
    crc = _CRC8H2F[crc]
    return crc ^ 0xFF


# ---------------------------------------------------------------------------
# Klemmen_Status_01 (0x3C0) — Gateway/BCM, ~100 мс, DLC 4
# byte0 CRC, byte1 counter 0…15, byte2 флаги клемм, byte3 резерв
# XOR-паддинг CRC всегда 0xC3 (opendbc)
# ---------------------------------------------------------------------------

KLEMMEN_ID = 0x3C0
KLEMMEN_XOR = 0xC3

# Byte 2 — маска клемм
KL_S = 1 << 0  # ZAS_Kl_S — ключ / аксессуары
KL_15 = 1 << 1  # ZAS_Kl_15 — зажигание
KL_X = 1 << 2  # ZAS_Kl_X — разгрузка
KL_50 = 1 << 3  # ZAS_Kl_50 — стартер
# Стенд: Kl_S + Kl_15 (как в switch_modes и типичной эмуляции зажигания)
KL_BENCH_ON = KL_S | KL_15  # 0x03


def klemmen_checksum(data: bytes | bytearray) -> int:
    return vw_mqb_checksum(data, KLEMMEN_XOR)


def encode_klemmen(
    *,
    counter: int,
    terminals: int = KL_BENCH_ON,
    byte3: int = 0x00,
) -> bytes:
    """Klemmen_Status_01: CRC + counter + флаги клемм."""
    data = bytearray(4)
    data[1] = counter & 0x0F
    data[2] = terminals & 0xFF
    data[3] = byte3 & 0xFF
    data[0] = klemmen_checksum(data)
    return bytes(data)


class Alive3C0:
    """Циклический Klemmen_Status_01 с CRC и счётчиком 0…15."""

    def __init__(self, start_ctr: int = 0, terminals: int = KL_BENCH_ON) -> None:
        self.ctr = start_ctr & 0x0F
        self.terminals = terminals & 0xFF

    def frame(self) -> bytes:
        out = encode_klemmen(counter=self.ctr, terminals=self.terminals)
        self.ctr = (self.ctr + 1) & 0x0F
        return out


# ---------------------------------------------------------------------------
# ESP_20 (0x65D / 1629) — Gateway, ~1000 мс, DLC 8, Intel LE
# vw_mqb_2010.dbc / opendbc:
#   b0     CHECKSUM CRC8H2F
#   b1.0-3 COUNTER 0..15
#   b1.4-5 BR_Systemart
#   b1.6-7 резерв
#   b2     ESP_Zaehnezahl
#   b3.0-3 ESP_Charisma_FahrPr
#   b3.4-5 ESP_Charisma_Status
#   b3.6-7 резерв
#   b4..b5 резерв
#   b6.0-2 резерв (в трассе view02 = 2)
#   b6.3   BR_QBit_Reifenumfang (0=валидно)
#   b6.4-7 + b7  BR_Reifenumfang @52:12 LE: mm,
#          b6_hi=((mm&0xF)<<4), b7=(mm>>4)
# CRC: AUTOSAR E2E Profile 2 — байты 1..7, затем MAGIC[counter], XorOut 0xFF
# ---------------------------------------------------------------------------

ESP20_ID = 0x65D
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

# Стендовые значения из switch_modes / view02
ESP20_BR_SYSTEMART = 3
ESP20_ZAEHNEZAHL = 0x2B  # 43 (в авто часто ~48/96)
ESP20_CHARISMA_FAHRPR = 2
ESP20_CHARISMA_STATUS = 1
ESP20_QBIT_REIFENUMFANG = 0  # валидно
ESP20_REIFENUMFANG_MM = 2056  # → bytes 6..7 = 82 80
ESP20_RESERVE_48_50 = 2  # резерв b6.0-2 из трассы (bit49)


def esp20_checksum(data: bytes | bytearray) -> int:
    return vw_mqb_checksum(data, ESP20_XOR)


def encode_esp20(
    *,
    counter: int,
    br_systemart: int = ESP20_BR_SYSTEMART,
    zaehnezahl: int = ESP20_ZAEHNEZAHL,
    charisma_fahrpr: int = ESP20_CHARISMA_FAHRPR,
    charisma_status: int = ESP20_CHARISMA_STATUS,
    qbit_reifenumfang: int = ESP20_QBIT_REIFENUMFANG,
    reifenumfang_mm: int = ESP20_REIFENUMFANG_MM,
    reserve_48_50: int = ESP20_RESERVE_48_50,
) -> bytes:
    """ESP_20 по сигналам DBC + CRC (совпадает с рабочим view02)."""
    data = bytearray(8)
    can_put_bits(data, 8, 4, counter)
    can_put_bits(data, 12, 2, br_systemart)
    can_put_bits(data, 16, 8, zaehnezahl)
    can_put_bits(data, 24, 4, charisma_fahrpr)
    can_put_bits(data, 28, 2, charisma_status)
    can_put_bits(data, 48, 3, reserve_48_50)
    can_put_bits(data, 51, 1, qbit_reifenumfang)
    can_put_bits(data, 52, 12, reifenumfang_mm)
    data[0] = esp20_checksum(data)
    return bytes(data)


class Esp20:
    """Циклический ESP_20 с живым счётчиком и корректным CRC."""

    def __init__(self, start_ctr: int = 0) -> None:
        self.ctr = start_ctr & 0x0F

    def frame(self) -> bytes:
        out = encode_esp20(counter=self.ctr)
        self.ctr = (self.ctr + 1) & 0x0F
        return out


# ---------------------------------------------------------------------------
# ESP_10 (0x116 / 278) — Gateway, ~200 мс, DLC 8, Intel LE
# vw_mqb_2010.dbc (opendbc) — НЕ путать с раскладками, где QBit по 2 бита
# и нет Fahrtrichtung (на живой трассе MQB они дают мусор в Wegimpuls):
#   b0       ESP_10_CRC
#   b1.0-3   ESP_10_BZ (counter 0..15)
#   b1.4-7   ESP_QBit_Wegimpuls_VL/VR/HL/HR  — по 1 биту @12..15 (0=норма)
#   @16:10   ESP_Wegimpuls_VL   (0..1000, круговой)
#   @26:10   ESP_Wegimpuls_VR
#   @36:10   ESP_Wegimpuls_HL
#   @46:10   ESP_Wegimpuls_HR
#   @56:2    ESP_VL_Fahrtrichtung (0..3; 3=Init в простое)
#   @58:2    ESP_VR_Fahrtrichtung
#   @60:2    ESP_HL_Fahrtrichtung
#   @62:2    ESP_HR_Fahrtrichtung
# CRC: E2E Profile 2, DataID[BZ] всегда 0xAC (восстановлено из switch_modes)
# ---------------------------------------------------------------------------

ESP10_ID = 0x116
ESP10_PERIOD_S = 0.2
ESP10_XOR = 0xAC
# Стоянка / view02: VL/VR/HL=0, HR=4, Fahrtrichtung=3 (Init) на все колёса
ESP10_WEGIMPULS_HR_BENCH = 4
ESP10_FAHRTRICHTUNG_INIT = 3


def esp10_checksum(data: bytes | bytearray) -> int:
    return vw_mqb_checksum(data, ESP10_XOR)


def encode_esp10(
    *,
    counter: int,
    wegimpuls_vl: int = 0,
    wegimpuls_vr: int = 0,
    wegimpuls_hl: int = 0,
    wegimpuls_hr: int = ESP10_WEGIMPULS_HR_BENCH,
    fahrtrichtung_vl: int = ESP10_FAHRTRICHTUNG_INIT,
    fahrtrichtung_vr: int = ESP10_FAHRTRICHTUNG_INIT,
    fahrtrichtung_hl: int = ESP10_FAHRTRICHTUNG_INIT,
    fahrtrichtung_hr: int = ESP10_FAHRTRICHTUNG_INIT,
    qbit_vl: int = 0,
    qbit_vr: int = 0,
    qbit_hl: int = 0,
    qbit_hr: int = 0,
) -> bytes:
    """ESP_10 по vw_mqb DBC + CRC (DataID=0xAC)."""
    data = bytearray(8)
    can_put_bits(data, 8, 4, counter)
    can_put_bits(data, 12, 1, qbit_vl)
    can_put_bits(data, 13, 1, qbit_vr)
    can_put_bits(data, 14, 1, qbit_hl)
    can_put_bits(data, 15, 1, qbit_hr)
    can_put_bits(data, 16, 10, wegimpuls_vl)
    can_put_bits(data, 26, 10, wegimpuls_vr)
    can_put_bits(data, 36, 10, wegimpuls_hl)
    can_put_bits(data, 46, 10, wegimpuls_hr)
    can_put_bits(data, 56, 2, fahrtrichtung_vl)
    can_put_bits(data, 58, 2, fahrtrichtung_vr)
    can_put_bits(data, 60, 2, fahrtrichtung_hl)
    can_put_bits(data, 62, 2, fahrtrichtung_hr)
    data[0] = esp10_checksum(data)
    return bytes(data)


class Esp10:
    """Циклический ESP_10 с живым счётчиком и корректным CRC."""

    def __init__(self, start_ctr: int = 0) -> None:
        self.ctr = start_ctr & 0x0F

    def frame(self) -> bytes:
        out = encode_esp10(counter=self.ctr)
        self.ctr = (self.ctr + 1) & 0x0F
        return out
