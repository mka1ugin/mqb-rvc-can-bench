#!/usr/bin/env python3
"""Регрессия: именованные энкодеры == прежние рабочие payload."""

from __future__ import annotations

from rvc_can import (
    DB_OFF,
    DB_ON,
    KL_15,
    KL_BENCH_ON,
    KL_S,
    PH_OFF,
    PH_ON,
    Alive3C0,
    Esp10,
    Esp20,
    bap_display_off,
    bap_get_all,
    bap_get_config,
    bap_header,
    bap_setget_brightness,
    bap_setget_color,
    bap_setget_contrast,
    bap_setget_display,
    can_get_bits,
    encode_esp10,
    encode_esp20,
    encode_klemmen,
    gateway72,
    klemmen_checksum,
    parkhilfe01,
)


def test_bap_headers() -> None:
    assert bap_get_config() == bytes([0x12, 0xC2])
    assert bap_get_all() == bytes([0x12, 0xC1])
    assert bap_header(2, 0x0B, 0x1A) == bytes([0x22, 0xDA])
    assert bap_setget_display(0x01) == bytes([0x22, 0xDA, 0x11, 0x01, 0x01, 0x01])
    assert bap_setget_display(0x02) == bytes([0x22, 0xDA, 0x11, 0x01, 0x01, 0x02])
    assert bap_display_off() == bytes([0x22, 0xDA, 0x00, 0x00, 0x00, 0x00])
    assert bap_setget_color(0x32) == bytes([0x22, 0xD7, 0x32, 0x00])
    assert bap_setget_contrast(0x32) == bytes([0x22, 0xD8, 0x32, 0x00])
    assert bap_setget_brightness(0x32) == bytes([0x22, 0xD9, 0x32, 0x00])


def test_gateway72() -> None:
    assert DB_OFF == bytes.fromhex("4080000004100154")
    assert DB_ON == bytes.fromhex("4080000244100154")
    assert gateway72(reverse_light=False) == DB_OFF
    assert gateway72(reverse_light=True) == DB_ON
    assert can_get_bits(DB_ON, 25, 1) == 1
    assert can_get_bits(DB_OFF, 25, 1) == 0


def test_parkhilfe() -> None:
    assert PH_OFF == bytes.fromhex("0000000074460060")
    assert PH_ON == bytes.fromhex("0200430174460068")
    assert parkhilfe01(systemzustand=0) == PH_OFF


def test_esp20() -> None:
    assert encode_esp20(counter=0) == bytes.fromhex("fb302b1200008280")
    e = Esp20(0)
    assert e.frame() == bytes.fromhex("fb302b1200008280")
    assert e.frame()[1] & 0x0F == 1


def test_esp10() -> None:
    assert encode_esp10(counter=0) == bytes.fromhex("ec000000000001ff")
    e = Esp10(0)
    assert e.frame() == bytes.fromhex("ec000000000001ff")
    assert can_get_bits(encode_esp10(counter=0), 46, 10) == 4
    assert can_get_bits(encode_esp10(counter=0), 56, 2) == 3


def test_klemmen() -> None:
    assert KL_BENCH_ON == (KL_S | KL_15) == 0x03
    # Кадры из switch_modes
    assert encode_klemmen(counter=0) == bytes.fromhex("74000300")
    assert encode_klemmen(counter=1) == bytes.fromhex("c1010300")
    assert encode_klemmen(counter=7) == bytes.fromhex("0e070300")
    f = encode_klemmen(counter=8)
    assert f[0] == klemmen_checksum(f)
    assert f[1] & 0x0F == 8
    assert f[2] == 0x03
    a = Alive3C0(0)
    assert a.frame() == bytes.fromhex("74000300")
    assert a.frame() == bytes.fromhex("c1010300")


if __name__ == "__main__":
    test_bap_headers()
    test_gateway72()
    test_parkhilfe()
    test_esp20()
    test_esp10()
    test_klemmen()
    print("ok")
