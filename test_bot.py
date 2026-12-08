"""Unit tests for TaskFlow Bot reminder parsing. Run: python test_bot.py"""
from datetime import timedelta

from bot import parse_duration

CASES = {
    "30m": timedelta(minutes=30),
    "1h 30m": timedelta(hours=1, minutes=30),
    "2d": timedelta(days=2),
    "45s": timedelta(seconds=45),
    "1d 3h 10m": timedelta(days=1, hours=3, minutes=10),
    "10": None,
    "abc": None,
    "0m": None,
    "xyz": None,
    "": None,
}


def main() -> None:
    failed = 0
    for raw, want in CASES.items():
        got = parse_duration(raw)
        ok = got == want
        if not ok:
            failed += 1
        print(f"{'OK  ' if ok else 'FAIL'} {raw!r:14} -> {got!r} (want {want!r})")
    print("ALL PASSED" if failed == 0 else f"{failed} FAILED")
    raise SystemExit(failed)


if __name__ == "__main__":
    main()
