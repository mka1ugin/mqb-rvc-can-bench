#!/usr/bin/env python3
"""Реплей car_traces/switch_modes… на стенд: весь живой трафик, ракурс только 02.

- Шлём все кадры трассы, кроме ответов камеры (0x17330B10) — их даёт реальная RVC.
- Любой ASG SetGet VPS_Display (22 DA 11 01 01 xx) принудительно xx=02.
- Тайминг как в трассе (с разворотом переполнения времени).

Пример:
  python replay_view2_trace.py --channel COM3 --trace ..\\mqb-rvc-bap-trace-analysis\\car_traces\\switch_modes_1_2_3_4_3_2_1.trc
  python replay_view2_trace.py --channel COM3 --loops 2 --speed 1.0
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from pathlib import Path

import can

ASG_ID = 0x17330B00
FSG_ID = 0x17330B10
VIEW2 = 0x02


def parse_trc(path: Path) -> list[tuple[float, int, bytes]]:
    rows: list[tuple[float, int, bytes]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split("\t")
        if len(parts) < 6:
            continue
        try:
            t = float(parts[0].replace(",", "."))
            arb = int(parts[3], 16)
            data = bytes(int(x, 16) for x in parts[5].split() if x)
            rows.append((t, arb, data))
        except Exception:
            continue
    return rows


def unwrap_times(rows: list[tuple[float, int, bytes]]) -> list[tuple[float, int, bytes]]:
    """Трасса wrap'ает время (~60 → 0); делаем монотонные абсолютные секунды."""
    out: list[tuple[float, int, bytes]] = []
    acc = 0.0
    prev_raw: float | None = None
    for t, arb, data in rows:
        if prev_raw is not None and t < prev_raw - 1.0:
            acc += prev_raw
        out.append((acc + t, arb, data))
        prev_raw = t
    if out:
        t0 = out[0][0]
        out = [(t - t0, a, d) for t, a, d in out]
    return out


def force_view2(arb: int, data: bytes) -> bytes | None:
    """None = кадр выкинуть; иначе payload (возможно правленный)."""
    if arb == FSG_ID:
        return None  # не спойлерим ответы камеры с машины
    if (
        arb == ASG_ID
        and len(data) >= 6
        and data[0] == 0x22
        and data[1] == 0xDA
        and data[2] == 0x11
    ):
        # режимы 1/3/4 → всегда 2
        return bytes([0x22, 0xDA, 0x11, 0x01, 0x01, VIEW2])
    return data


def send(bus: can.BusABC, arb: int, data: bytes) -> None:
    bus.send(
        can.Message(
            arbitration_id=arb,
            data=data,
            is_extended_id=arb > 0x7FF,
            is_rx=False,
        )
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--channel", default="COM3")
    ap.add_argument("--bitrate", type=int, default=500_000)
    ap.add_argument(
        "--trace",
        type=Path,
        default=Path(__file__).resolve().parents[1]
        / "mqb-rvc-bap-trace-analysis"
        / "car_traces"
        / "switch_modes_1_2_3_4_3_2_1.trc",
    )
    ap.add_argument("--loops", type=int, default=1, help="сколько раз прогнать трассу")
    ap.add_argument(
        "--speed",
        type=float,
        default=1.0,
        help="множитель скорости (>1 = быстрее)",
    )
    ap.add_argument(
        "--hold-after",
        type=float,
        default=30.0,
        help="после реплея сколько секунд держать картинку",
    )
    ap.add_argument(
        "--hold-slice",
        type=float,
        default=3.0,
        help="для hold: зациклить последние N секунд трассы (живой трафик, не голый SetGet)",
    )
    ap.add_argument(
        "--warmup",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="перед реплеем: BAP handshake + PDC (в трассе камера уже была в сессии)",
    )
    ap.add_argument(
        "--only-ids",
        default="",
        help="whitelist ID через запятую (hex), плюс всегда ASG 0x17330B00",
    )
    ap.add_argument(
        "--exclude-ids",
        default="",
        help="blacklist ID через запятую (hex)",
    )
    ap.add_argument(
        "--name",
        default="",
        help="метка прогона в логе",
    )
    args = ap.parse_args()

    def parse_id_list(s: str) -> set[int]:
        out: set[int] = set()
        for part in s.replace(";", ",").split(","):
            part = part.strip().lower().replace("0x", "")
            if not part:
                continue
            out.add(int(part, 16))
        return out

    only = parse_id_list(args.only_ids)
    exclude = parse_id_list(args.exclude_ids)
    if only:
        only.add(ASG_ID)  # SetGet view2 всегда нужен

    if not args.trace.is_file():
        # рядом с analysis, если bench лежит sibling
        alt = Path(r"d:\YandexDisk\mqb-rvc-bap-trace-analysis\car_traces\switch_modes_1_2_3_4_3_2_1.trc")
        if alt.is_file():
            args.trace = alt
        else:
            print(f"нет файла трассы: {args.trace}", file=sys.stderr)
            return 2

    raw = parse_trc(args.trace)
    rows = unwrap_times(raw)
    if only:
        before = len(rows)
        rows = [(t, a, d) for t, a, d in rows if a in only]
        print(f"only-ids={sorted(hex(x) for x in only)} kept {len(rows)}/{before}", flush=True)
    if exclude:
        before = len(rows)
        rows = [(t, a, d) for t, a, d in rows if a not in exclude]
        print(
            f"exclude-ids={sorted(hex(x) for x in exclude)} kept {len(rows)}/{before}",
            flush=True,
        )

    label = args.name or "replay"
    print(
        f"[{label}] trace={args.trace.name} frames={len(rows)} "
        f"duration={rows[-1][0]:.1f}s loops={args.loops} speed={args.speed}",
        flush=True,
    )

    bus = can.Bus(interface="slcan", channel=args.channel, bitrate=args.bitrate)
    state = {"da": None, "e2": None, "n_tx": 0, "n_v2": 0}
    stop = threading.Event()

    def on_rx() -> None:
        while not stop.is_set():
            msg = bus.recv(0.05)
            if not msg or msg.arbitration_id != FSG_ID or len(msg.data) < 2:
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

    try:
        if args.warmup:
            print("warmup: GetConfig / GetAll / 3C0+497…", flush=True)
            ctr = 0x0600

            def alive() -> bytes:
                nonlocal ctr
                ctr = (ctr + 0x100) & 0xFFFF
                return bytes([ctr & 0xFF, ctr >> 8, 0x03, 0x00])

            send(bus, ASG_ID, bytes.fromhex("12C2"))
            time.sleep(0.2)
            send(bus, ASG_ID, bytes.fromhex("12C1"))
            time.sleep(0.4)
            t_end = time.perf_counter() + 1.5
            while time.perf_counter() < t_end:
                send(bus, 0x3C0, alive())
                send(bus, 0x3DB, bytes.fromhex("4080000004100154"))
                send(bus, 0x497, bytes.fromhex("0200430174460068"))
                send(bus, ASG_ID, bytes([0x22, 0xDA, 0x11, 0x01, 0x01, VIEW2]))
                time.sleep(0.05)
            print(f"warmup done DA={state['da']} E2={state['e2']}", flush=True)

        for loop in range(args.loops):
            print(f"=== loop {loop + 1}/{args.loops} ===", flush=True)
            t_wall0 = time.perf_counter()
            for t_rel, arb, data in rows:
                payload = force_view2(arb, data)
                if payload is None:
                    continue
                target = t_rel / max(args.speed, 1e-6)
                delay = target - (time.perf_counter() - t_wall0)
                if delay > 0:
                    time.sleep(delay)
                try:
                    send(bus, arb, payload)
                    state["n_tx"] += 1
                    if (
                        arb == ASG_ID
                        and len(payload) >= 6
                        and payload[:5] == bytes.fromhex("22da110101")
                    ):
                        state["n_v2"] += 1
                except Exception as exc:
                    print(f"TX err: {exc}", flush=True)
                    time.sleep(0.05)

        if args.hold_after > 0 and rows:
            # Голый SetGet без циклических ID → снова Process stopped.
            # Держим, зацикливая хвост трассы (живые payload/CRC/счётчики).
            t_end_trace = rows[-1][0]
            slice_t0 = max(0.0, t_end_trace - max(args.hold_slice, 0.2))
            slice_rows = [(t - slice_t0, a, d) for t, a, d in rows if t >= slice_t0]
            # На всякий случай периодически вбиваем view2
            slice_rows.append((slice_rows[-1][0] + 0.05, ASG_ID, bytes([0x22, 0xDA, 0x11, 0x01, 0x01, VIEW2])))
            print(
                f"hold {args.hold_after:.0f}s: loop last {args.hold_slice:.1f}s "
                f"({len(slice_rows)} frames)  "
                f"prior tx={state['n_tx']} view2_setget={state['n_v2']}",
                flush=True,
            )
            hold_deadline = time.perf_counter() + args.hold_after
            while time.perf_counter() < hold_deadline:
                t_wall0 = time.perf_counter()
                for t_rel, arb, data in slice_rows:
                    if time.perf_counter() >= hold_deadline:
                        break
                    payload = force_view2(arb, data)
                    if payload is None:
                        continue
                    target = t_rel / max(args.speed, 1e-6)
                    delay = target - (time.perf_counter() - t_wall0)
                    if delay > 0:
                        time.sleep(min(delay, hold_deadline - time.perf_counter()))
                    try:
                        send(bus, arb, payload)
                        state["n_tx"] += 1
                    except Exception as exc:
                        print(f"TX err: {exc}", flush=True)
                        time.sleep(0.05)

        print(
            f"done DA={state['da']} E2={state['e2']} "
            f"tx={state['n_tx']} view2_setget={state['n_v2']}",
            flush=True,
        )
        return 0
    finally:
        stop.set()
        th.join(timeout=1)
        bus.shutdown()


if __name__ == "__main__":
    sys.exit(main())
