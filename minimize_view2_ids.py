#!/usr/bin/env python3
"""Сужение ID из switch_modes для ракурса 2 (без Process stopped).

Интерактивно: прогон реплея с whitelist ID → смотрите экран → y/n.
Бинарный поиск по списку кандидатов (ASG всегда включён).

Пример:
  python minimize_view2_ids.py --channel COM3
  python minimize_view2_ids.py --trial esp --channel COM3
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPLAY = HERE / "replay_view2_trace.py"
TRACE = Path(r"d:\YandexDisk\mqb-rvc-bap-trace-analysis\car_traces\switch_modes_1_2_3_4_3_2_1.trc")
LOG = HERE / "minimize_view2_results.txt"

# Уже пробовали статикой — FAIL; в полном реплее — PASS
CORE_PARK = [0x3C0, 0x3DA, 0x3DB, 0x497, 0x3DC, 0x663, 0x65A]

# ESP / скорость / PLA-статусы (частотные + осмысленные)
ESP_CLUSTER = [0xFD, 0x101, 0x107, 0x147, 0x116, 0x40]

# Следующий ярус по частоте из трассы
TIER2 = [
    0x31B,
    0x30B,
    0x30C,
    0x327,
    0x326,
    0x328,
    0x329,
    0x369,
    0x3C7,
    0x3D1,
    0x3B5,
    0x3D5,
    0x3D6,
    0x3D0,
    0x48A,
    0x48E,
    0x3BE,
]

TRIALS = {
    "core": CORE_PARK,
    "esp": CORE_PARK + ESP_CLUSTER,
    "esp_tier2": CORE_PARK + ESP_CLUSTER + TIER2,
}


def log(msg: str) -> None:
    print(msg, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(msg + "\n")


def run_replay(channel: str, ids: list[int], name: str, hold: float, speed: float) -> None:
    only = ",".join(f"{i:X}" for i in sorted(set(ids)))
    cmd = [
        sys.executable,
        str(REPLAY),
        "--channel",
        channel,
        "--trace",
        str(TRACE),
        "--only-ids",
        only,
        "--name",
        name,
        "--hold-after",
        str(hold),
        "--speed",
        str(speed),
        "--loops",
        "1",
        "--warmup",
    ]
    log(f"\n>>> RUN {name} ids={only}")
    subprocess.run(cmd, check=False)


def ask_pass() -> bool:
    while True:
        ans = input("Экран ОК? (нет Process stopped) [y/n]: ").strip().lower()
        if ans in ("y", "yes", "д", "да"):
            return True
        if ans in ("n", "no", "н", "нет"):
            return False


def binary_search(channel: str, candidates: list[int], hold: float, speed: float) -> list[int]:
    """candidates без ASG; ASG добавит replay. Ищем минимальный достаточный набор."""
    necessary = list(CORE_PARK)  # база; если core+cand не PASS — расширяем снаружи
    pool = [c for c in candidates if c not in necessary]

    # Сначала проверим, что necessary+pool = PASS
    run_replay(channel, necessary + pool, "bin_full_pool", hold, speed)
    if not ask_pass():
        log("FAIL: даже core+pool не хватает — расширьте pool")
        return necessary + pool

    essential_extra: list[int] = []
    rest = pool
    while rest:
        if len(rest) == 1:
            run_replay(channel, necessary + essential_extra + rest, f"bin_check_{rest[0]:X}", hold, speed)
            if ask_pass():
                # может быть не нужен — проверим без него
                run_replay(
                    channel,
                    necessary + essential_extra,
                    f"bin_drop_{rest[0]:X}",
                    hold,
                    speed,
                )
                if ask_pass():
                    log(f"DROP 0x{rest[0]:X} (не нужен)")
                else:
                    essential_extra.append(rest[0])
                    log(f"KEEP 0x{rest[0]:X}")
            else:
                log(f"UNEXPECTED fail with 0x{rest[0]:X} in set")
                essential_extra.append(rest[0])
            break

        mid = len(rest) // 2
        left, right = rest[:mid], rest[mid:]
        run_replay(
            channel,
            necessary + essential_extra + left,
            f"bin_left_{len(left)}",
            hold,
            speed,
        )
        if ask_pass():
            log(f"PASS half left ({len(left)}) — right отбрасываем")
            rest = left
        else:
            log(f"FAIL half left — нужен right ({len(right)})")
            # left может частично нужен: оставим поиск по right, но left тоже проверим позже
            # классика: essential в right ∪ subset(left). Упростим: rest=right, и left добавим в следующий проход как обязательный проверить
            run_replay(
                channel,
                necessary + essential_extra + right,
                f"bin_right_{len(right)}",
                hold,
                speed,
            )
            if ask_pass():
                log("PASS half right alone")
                rest = right
            else:
                log("обе половины нужны — оставляем обе")
                essential_extra.extend(left)
                rest = right

    result = necessary + essential_extra
    log(f"RESULT ids={[hex(x) for x in result]}")
    return result


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--channel", default="COM3")
    ap.add_argument("--hold-after", type=float, default=18.0)
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument(
        "--trial",
        choices=list(TRIALS.keys()) + ["binary", "list"],
        default="esp",
        help="готовый набор или binary-search",
    )
    args = ap.parse_args()

    if not REPLAY.is_file() or not TRACE.is_file():
        print("нет replay_view2_trace.py или трассы", file=sys.stderr)
        return 2

    LOG.write_text("minimize view2\n", encoding="utf-8")

    if args.trial == "list":
        for k, ids in TRIALS.items():
            print(k, ",".join(f"{i:X}" for i in ids))
        return 0

    if args.trial == "binary":
        binary_search(
            args.channel,
            CORE_PARK + ESP_CLUSTER + TIER2,
            args.hold_after,
            args.speed,
        )
        return 0

    ids = TRIALS[args.trial]
    run_replay(args.channel, ids, args.trial, args.hold_after, args.speed)
    ok = ask_pass()
    log(f"TRIAL {args.trial} -> {'PASS' if ok else 'FAIL'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
