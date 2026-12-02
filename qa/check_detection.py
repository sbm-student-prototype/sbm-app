"""Reproducible checks for the clip analysers.

Run from the repo root:

    python qa/check_detection.py [clip.mp4 ...]

Part 1 tests the event logic on synthetic detector output, so it needs no
video file. Part 2 runs the real analysers on whatever clips are passed and
prints a per-clip table. The accuracy numbers quoted in the app come from that
table, not from a guess.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import vision

W, H = 640.0, 480.0

# sample tuple: (t, box, score, w, h, aspect, frac, blob, disp)
LYING = (250, 200, 390, 320)     # wide box: aspect ~0.86
STANDING = (280, 40, 360, 320)   # tall box: aspect 3.5


def s(t, box, score=0.6, frac=0.0, blob=0.0, disp=0.0):
    if box is None:
        return (t, None, 0.0, W, H, None, frac, blob, disp)
    aspect = (box[3] - box[1]) / max(box[2] - box[0], 1e-6)
    return (t, box, score, W, H, aspect, frac, blob, disp)


def case(name, samples, expect):
    got = [e["type"] for e in vision.crib_events(samples)]
    ok = sorted(got) == sorted(expect)
    print(f"{'PASS' if ok else 'FAIL'}  {name:38s} expected {expect} got {got}")
    return ok


def logic_tests() -> bool:
    ok = True
    steady = [s(i * 0.5, LYING) for i in range(12)]
    ok &= case("child lying still, no events", steady, [])

    rise = [s(i * 0.5, LYING) for i in range(6)]
    rise += [s((i + 6) * 0.5, STANDING) for i in range(4)]
    rise += [s((i + 10) * 0.5, LYING) for i in range(3)]
    ok &= case("child rises then lies back", rise, ["stood_up"])

    moving = [s(i * 0.5, LYING, frac=0.30, blob=0.50, disp=0.10) for i in range(4)]
    ok &= case("child moving", moving, ["movement"])

    edge = [s(i * 0.5, LYING) for i in range(4)]
    edge += [s((i + 4) * 0.5, (20, 200, 110, 320)) for i in range(4)]
    ok &= case("child moves to the frame edge", edge, ["near_edge"])

    gone = [s(i * 0.5, LYING) for i in range(6)]
    gone += [s((i + 6) * 0.5, None, 0.0) for i in range(10)]
    ok &= case("child present then absent", gone, ["left_crib"])

    empty = [s(i * 0.5, None, 0.0) for i in range(10)]
    ok &= case("no child in the clip", empty, [])
    return ok


def clip_table(paths) -> None:
    import analyze

    print("\nclip                            dur   cry  move  child  stood  edge  left")
    for p in paths:
        p = Path(p)
        if not p.exists():
            print(f"{p.name:30s} missing")
            continue
        info = analyze.probe(p)
        res = analyze.analyze_clip(p)
        ev = res["events"]

        def count(t):
            return sum(1 for e in ev if e["type"] == t)

        child = res.get("child", {}).get("child_detected")
        print(f"{p.name:30s} {info['duration'] or 0:5.1f} {count('cry'):5d} {count('movement'):5d} "
              f"{str(child):6s} {count('stood_up'):6d} {count('near_edge'):5d} {count('left_crib'):5d}")


if __name__ == "__main__":
    good = logic_tests()
    if sys.argv[1:]:
        clip_table(sys.argv[1:])
    print("\nall logic checks passed" if good else "\nlogic checks FAILED")
    sys.exit(0 if good else 1)
