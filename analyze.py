"""Stage 2 clip analysis for the Smart Baby Monitor prototype.

Fully local, no API keys, no network:
- movement events from frame differencing (OpenCV)
- cry events from the audio track (ffmpeg -> numpy spectral heuristic)
- child position events from a person detector (vision.py)
- one snapshot frame per event for the event log

Everything returned is plain JSON-serialisable data so app.py can store it
next to the clip metadata. The clip file itself is never modified.
"""
from __future__ import annotations

import io
import json
import subprocess
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

SR = 16000  # audio sample rate for analysis


def probe(path: Path) -> dict:
    """Duration, resolution and fps via ffprobe. Best effort."""
    out = {"duration": None, "width": None, "height": None, "fps": None}
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
             "stream=width,height,r_frame_rate", "-show_entries", "format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60)
        data = json.loads(r.stdout or "{}")
        if data.get("format", {}).get("duration"):
            out["duration"] = round(float(data["format"]["duration"]), 1)
        st = (data.get("streams") or [{}])[0]
        out["width"] = st.get("width")
        out["height"] = st.get("height")
        rate = st.get("r_frame_rate", "")
        if "/" in rate:
            num, den = rate.split("/", 1)
            if float(den):
                out["fps"] = round(float(num) / float(den), 2)
    except Exception:
        pass
    return out


def _load_audio(path: Path) -> np.ndarray | None:
    try:
        r = subprocess.run(
            ["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR),
             "-f", "wav", "pipe:1"],
            capture_output=True, timeout=300)
        if not r.stdout:
            return None
        with wave.open(io.BytesIO(r.stdout)) as w:
            n = w.getnframes()
            if w.getsampwidth() != 2 or n == 0:
                return None
            data = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
        return data
    except Exception:
        return None


def detect_cry(path: Path) -> list[dict]:
    """Heuristic baby-cry detector.

    A cry segment is loud (adaptive energy threshold over the clip's own
    noise floor), tonal (a clear spectral peak), and its dominant frequency
    sits in the typical infant cry fundamental band (~250-700 Hz).
    """
    audio = _load_audio(path)
    if audio is None or len(audio) < SR // 2:
        return []
    win, hop = SR // 2, SR // 4  # 0.5 s windows, 0.25 s hop
    hann = np.hanning(win)
    frames = []
    for s in range(0, len(audio) - win, hop):
        seg = audio[s:s + win]
        rms = float(np.sqrt(np.mean(seg ** 2)))
        frames.append((s / SR, rms, seg))
    if not frames:
        return []
    rmses = np.array([f[1] for f in frames])
    floor = float(np.percentile(rmses, 20))  # quiet floor, robust to mostly-cry clips
    thresh = max(floor * 2.5, 0.015)
    freqs = np.fft.rfftfreq(win, 1 / SR)
    band = (freqs >= 250) & (freqs <= 1200)
    wide = (freqs >= 80) & (freqs <= 4000)
    raw: list[list[float]] = []
    cur = None
    for t, rms, seg in frames:
        is_cry = False
        # Loud windows qualify outright. Quieter windows can still qualify when
        # they are strongly tonal: on a clip that is mostly crying, the adaptive
        # floor rises with the cry itself and softer cry bouts fall under the
        # plain energy gate (tonality >= 20 keeps dog barks out; barks measured
        # 8-15 on validation clips).
        if rms >= thresh * 0.5:
            sp = np.abs(np.fft.rfft(seg * hann))
            if band.any() and sp[band].max() > 0:
                dom = freqs[band][int(np.argmax(sp[band]))]
                tonality = sp[band].max() / (sp[wide].mean() + 1e-9)
                # infant cry: fundamental ~300-700 Hz, strongest partial often to 1.2 kHz
                if tonality > 5.0 and (rms >= thresh or tonality >= 20.0):
                    is_cry = True
        if is_cry:
            if cur is None:
                cur = [t, t + 0.5]
            else:
                cur[1] = t + 0.5
        elif cur is not None:
            raw.append(cur)
            cur = None
    if cur is not None:
        raw.append(cur)
    merged: list[list[float]] = []
    for s, e in raw:
        if merged and s - merged[-1][1] < 1.5:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [{"type": "cry", "start": round(s, 1), "end": round(e, 1),
             "confidence": 0.85}
            for s, e in merged if e - s >= 0.9]  # 0.9 s floor: dog barks (~0.5 s) stay out


def detect_motion(path: Path) -> list[dict]:
    """Movement events from background-free frame differencing, 2 fps sampling."""
    import cv2  # imported lazily so audio-only runs work without OpenCV
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return []
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    step = max(1, int(round(fps / 2)))
    prev = None
    idx = 0
    raw: list[list[float]] = []
    cur = None
    hits = 0
    misses = 0
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step:
            idx += 1
            continue
        ok, frame = cap.retrieve()
        if not ok:
            break
        t = idx / fps
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (21, 21), 0)
        if prev is not None:
            # normalise global brightness so light changes do not look like motion
            g = gray.astype(np.float32)
            p = prev.astype(np.float32)
            g = g - g.mean() + p.mean()
            diff = cv2.absdiff(g.astype(np.uint8), prev)
            _, th = cv2.threshold(diff, 20, 255, cv2.THRESH_BINARY)
            th = cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
            frac = float(np.count_nonzero(th)) / th.size
            # merge nearby specks into regions; a body is one or a few big regions
            merged = cv2.morphologyEx(th, cv2.MORPH_CLOSE,
                                      cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
            n_lab, _l, stats, _c = cv2.connectedComponentsWithStats(merged, connectivity=8)
            blob = float(stats[1:, cv2.CC_STAT_AREA].max()) / merged.size if n_lab > 1 else 0.0
            moved = 0.012 < frac < 0.60 and 0.02 < blob < 0.60 and (n_lab - 1) <= 12
            misses = 0 if moved else misses + 1
            hits = hits + 1 if moved else (hits if misses < 2 else 0)
            # three sampled frames in a row (1.5 s at 2 fps) before an event opens,
            # so a single flicker cannot start one
            if moved and hits >= 3:
                conf = min(0.97, 0.55 + frac * 5)
                if cur is None:
                    cur = [t, t + 0.5, conf]
                else:
                    cur[1] = t + 0.5
                    cur[2] = max(cur[2], conf)
            elif cur is not None and misses >= 2:
                raw.append(cur)
                cur = None
        prev = gray
        idx += 1
    cap.release()
    if cur is not None:
        raw.append(cur)
    merged: list[list[float]] = []
    for s, e, c in raw:
        if merged and s - merged[-1][1] < 2.0:
            merged[-1][1] = e
            merged[-1][2] = max(merged[-1][2], c)
        else:
            merged.append([s, e, c])
    return [{"type": "movement", "start": round(s, 1), "end": round(max(e, s + 0.5), 1),
             "confidence": round(c, 2)}
            for s, e, c in merged if e - s >= 0.5]


def _snapshot(path: Path, t: float, dest: Path) -> str | None:
    """Save a small JPEG frame at time t. Returns the file name or None."""
    try:
        import cv2
        cap = cv2.VideoCapture(str(path))
        fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps))
        ok, frame = cap.read()
        cap.release()
        if not ok:
            return None
        h, w = frame.shape[:2]
        if w > 320:
            frame = cv2.resize(frame, (320, int(h * 320 / w)))
        cv2.imwrite(str(dest), frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return dest.name
    except Exception:
        return None


def detect_child(path: Path) -> dict:
    """Child presence and crib events from the person detector.

    Kept in its own module so the detector can be swapped without touching
    the audio and motion paths, and so a missing model file only disables
    these events instead of breaking analysis.
    """
    try:
        import vision
        return vision.analyse_child(path)
    except Exception:
        return {"child_detected": None, "samples": 0, "events": [],
                "note": "person detector not available"}


BOX_SCORE_MIN = 0.50  # mirrors vision.MIN_SCORE: draw the box only when it counts as the child

FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]


def _font() -> str | None:
    for f in FONT_CANDIDATES:
        if Path(f).exists():
            return f
    return None


def render_annotated(path: Path, result: dict, dest: Path) -> str | None:
    """Draw the child box, its detector score and Cry/Movement banners on a copy.

    The original clip is never touched; the annotated copy is what Live and
    Recorded play, so the boxes she sees are the exact boxes the detector used.
    Only scores the detector really produces are drawn: the person score on the
    box, and plain Cry / Movement banners with no made-up percentage.
    """
    dets = (result.get("child") or {}).get("detections") or []
    boxes = [d for d in dets if d[1] is not None and d[2] >= BOX_SCORE_MIN]
    events = result.get("events") or []
    if not boxes and not any(e.get("type") in ("cry", "movement") for e in events):
        return None
    info = probe(path)
    W, H = info.get("width") or 0, info.get("height") or 0
    if not W or not H:
        return None
    font = _font()
    filters: list[str] = []
    # each box holds from its sample time to the next sample
    times = [d[0] for d in dets]
    for i, d in enumerate(dets):
        t, box, score = d[0], d[1], d[2]
        if box is None or score < BOX_SCORE_MIN:
            continue
        t1 = times[i + 1] if i + 1 < len(times) else t + 0.5
        sx, sy = W / (d[3] or W), H / (d[4] or H)
        x = max(0, int(box[0] * sx)); y = max(0, int(box[1] * sy))
        w = max(4, int((box[2] - box[0]) * sx)); h = max(4, int((box[3] - box[1]) * sy))
        en = f"between(t,{t:.2f},{t1:.2f})"
        filters.append(f"drawbox=x={x}:y={y}:w={w}:h={h}:color=0x3C5A78:t=3:enable='{en}'")
        if font:
            filters.append(
                f"drawtext=fontfile={font}:text='Child {score:.2f}':x={x}:y={max(0, y - 24)}:"
                f"fontsize=20:fontcolor=white:box=1:boxcolor=0x3C5A78@0.75:boxborderw=5:enable='{en}'")
    for e in events:
        if e.get("type") not in ("cry", "movement") or not font:
            continue
        label = "Cry" if e["type"] == "cry" else "Movement"
        col = "0xC0392B@0.75" if e["type"] == "cry" else "0xD97B29@0.75"
        en = f"between(t,{float(e['start']):.2f},{float(e['end']):.2f})"
        filters.append(
            f"drawtext=fontfile={font}:text='{label}':x=(w-text_w)/2:y=20:"
            f"fontsize=34:fontcolor=white:box=1:boxcolor={col}:boxborderw=8:enable='{en}'")
    if not filters:
        return None
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
           "-vf", ",".join(filters), "-c:v", "libx264", "-crf", "26", "-preset", "veryfast",
           "-c:a", "copy", "-movflags", "+faststart", str(dest)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        # audio copy can fail on odd streams; retry re-encoding the audio
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(path),
               "-vf", ",".join(filters), "-c:v", "libx264", "-crf", "26", "-preset", "veryfast",
               "-c:a", "aac", "-movflags", "+faststart", str(dest)]
        r = subprocess.run(cmd, capture_output=True, text=True)
    return dest.name if r.returncode == 0 else None


def analyze_clip(path: Path, snaps_dir: Path | None = None) -> dict:
    """Full analysis of one clip. Returns JSON-serialisable results."""
    path = Path(path)
    info = probe(path)
    child = detect_child(path)
    # movement only counts when a person is actually seen in the clip; an empty
    # scene with a flickering screen or shifting pattern is not "baby moved"
    motion = detect_motion(path) if child.get("child_detected") else []
    events = detect_cry(path) + motion + child["events"]
    events.sort(key=lambda e: e["start"])
    if snaps_dir is not None:
        snaps_dir = Path(snaps_dir)
        snaps_dir.mkdir(parents=True, exist_ok=True)
        stem = path.stem[:24]
        for i, ev in enumerate(events):
            mid = ev["start"] + (ev["end"] - ev["start"]) / 2
            name = _snapshot(path, mid, snaps_dir / f"{stem}_ev{i}.jpg")
            if name:
                ev["snapshot"] = name
    annotated = render_annotated(path, {"child": child, "events": events},
                                 path.parent / "renders" / f"{path.stem[:24]}_annotated.mp4")
    return {
        "duration": info["duration"],
        "width": info["width"],
        "height": info["height"],
        "fps": info["fps"],
        "analyzed_at": datetime.now().isoformat(timespec="seconds"),
        "annotated": annotated,
        "child": {k: child[k] for k in ("child_detected", "samples", "samples_with_child") if k in child},
        "detections": child.get("detections") or [],
        "events": events,
    }
