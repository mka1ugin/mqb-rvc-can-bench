#!/usr/bin/env python3
"""CLI: включение видео MQB RVC через адаптер Canable (SLCAN).

Минимальные ID машины (проверено на стенде):
  reverse: 0x3DB + 0x3C0 + BAP ASG
  pdc:     0x497 + 0x3C0 + BAP ASG
"""

from __future__ import annotations

import argparse
import sys
import threading
import time

import can

from rvc_can import (
    ASG_ID,
    FSG_ID,
    DB_OFF,
    DB_ON,
    PH_OFF,
    PH_ON,
    Alive3C0,
    bap_display_off,
    bap_get_all,
    bap_get_config,
    bap_setget_display,
    send,
)


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Включение видео MQB RVC через Canable (SLCAN)."
    )
    ap.add_argument("--channel", default="COM3", help="COM-порт адаптера")
    ap.add_argument("--bitrate", type=int, default=500_000, help="битрейт CAN")
    ap.add_argument("--hold", type=float, default=60.0, help="держать сессию, сек")
    ap.add_argument(
        "--mode",
        choices=("reverse", "pdc"),
        default="reverse",
        help="путь триггера: reverse или pdc",
    )
    args = ap.parse_args()

    bus = can.Bus(interface="slcan", channel=args.channel, bitrate=args.bitrate)
    state = {"da": None, "e2": None}
    stop = threading.Event()

    def on_rx() -> None:
        while not stop.is_set():
            msg = bus.recv(0.05)
            if not msg or msg.arbitration_id != FSG_ID or len(msg.data) < 3:
                continue
            if msg.data[1] == 0xDA:
                hx = msg.data.hex()
                if hx != state["da"]:
                    print(f"CAM VPS_Display {hx}", flush=True)
                    state["da"] = hx
            elif msg.data[1] == 0xE2:
                hx = msg.data.hex()
                if hx != state["e2"]:
                    print(f"CAM SysState    {hx}", flush=True)
                    state["e2"] = hx

    th = threading.Thread(target=on_rx, daemon=True)
    th.start()
    alive = Alive3C0()

    try:
        print(f"режим={args.mode}: BAP + прогрев 3C0 / неактивный триггер", flush=True)
        send(bus, ASG_ID, bap_get_config())
        time.sleep(0.2)
        send(bus, ASG_ID, bap_get_all())
        time.sleep(0.5)

        end = time.perf_counter() + 0.8
        while time.perf_counter() < end:
            send(bus, 0x3C0, alive.frame())
            send(bus, 0x3DB, DB_OFF)
            if args.mode == "pdc":
                send(bus, 0x497, PH_OFF)
            time.sleep(0.05)

        if args.mode == "reverse":
            print("Включаю задний ход на 3DB; запрос DA 11", flush=True)
        else:
            print("Включаю PDC на 497 (...68); 3DB остаётся OFF; запрос DA 11", flush=True)
        print(">>> смотрите монитор <<<", flush=True)

        next_da = 0.0
        end = time.perf_counter() + args.hold
        while time.perf_counter() < end:
            now = time.perf_counter()
            send(bus, 0x3C0, alive.frame())
            if args.mode == "reverse":
                send(bus, 0x3DB, DB_ON)
            else:
                send(bus, 0x3DB, DB_OFF)
                send(bus, 0x497, PH_ON)
            if now >= next_da:
                send(bus, ASG_ID, bap_setget_display(0x01))
                next_da = now + 0.5
            time.sleep(0.05)

        ok = (
            state["da"] == "42da11010101"
            and state["e2"] is not None
            and state["e2"].startswith("42e201")
        )
        print(f"готово ok={ok} DA={state['da']} E2={state['e2']}", flush=True)
        return 0 if ok else 1
    finally:
        try:
            send(bus, ASG_ID, bap_display_off())
        except Exception:
            pass
        stop.set()
        th.join(timeout=1)
        bus.shutdown()


if __name__ == "__main__":
    sys.exit(main())
