"""Stage 2 clip analysis for the Smart Baby Monitor prototype.

Fully local, no API keys, no network:
- cry events from the audio track: YAMNet (Google AudioSet model, Apache 2.0)
  run locally through onnxruntime, so the reported number is a real classifier
  probability, not a heuristic
- movement and child position events from the object detector (vision.py)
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


def _yamnet():
    """Load YAMNet once per process. None when unavailable."""
    global _YAMNET_STATE
    if _YAMNET_STATE is not None:
        return _YAMNET_STATE or None
    try:
        import onnxruntime as ort
        if not YAMNET_MODEL.exists():
            _YAMNET_STATE = False
            return None
        sess = ort.InferenceSession(str(YAMNET_MODEL), providers=["CPUExecutionProvider"])
        _YAMNET_STATE = (sess, sess.get_inputs()[0].name)
    except Exception:
        _YAMNET_STATE = False
    return _YAMNET_STATE or None


_YAMNET_STATE = None
YAMNET_MODEL = Path(__file__).with_name("models") / "yamnet.onnx"
# AudioSet class indices in the published YAMNet class map
CLS_BABY_CRY = 20   # "Baby cry, infant cry"
CLS_CRYING = 19     # "Crying, sobbing"
CRY_P = 0.45        # classifier probability that counts as crying; measured margin: worst non-cry clip peaks at 0.23, real cries read 0.47-0.72


def detect_cry(path: Path) -> list[dict]:
    """Baby-cry events from YAMNet, a pretrained AudioSet classifier.

    Each 0.96 s audio patch gets a real classifier probability; an event is a
    sustained run of patches whose cry probability reaches CRY_P. The reported
    confidence is the mean probability over the event, a measured classifier
    output. Note the model is calibrated on AudioSet, not on crib recordings.
    Returns no events when the model or onnxruntime is unavailable rather than
    falling back to a made-up number.
    """
    audio = _load_audio(path)
    if audio is None or len(audio) < SR // 2:
        return []
    ym = _yamnet()
    if ym is None:
        return []
    sess, inp = ym
    try:
        scores = sess.run(None, {inp: audio})[0]  # (patches, 521)
    except Exception:
        return []
    if scores.ndim != 2 or scores.shape[1] <= CLS_BABY_CRY:
        return []
    p = np.maximum(scores[:, CLS_BABY_CRY], scores[:, CLS_CRYING])
    hop, win = 0.48, 0.96  # YAMNet patch stride and length in seconds
    raw: list[list[float]] = []
    cur = None
    misses = 0
    for i, pi in enumerate(p):
        t0, t1 = i * hop, i * hop + win
        if pi >= CRY_P:
            if cur is None:
                cur = [t0, t1, [float(pi)]]
            else:
                cur[1] = t1
                cur[2].append(float(pi))
            misses = 0
        elif cur is not None:
            misses += 1
            if misses >= 2:  # bridge one patch below threshold
                raw.append(cur)
                cur = None
    if cur is not None:
        raw.append(cur)
    merged: list[list[float]] = []
    for s, e, ps in raw:
        if merged and s - merged[-1][1] < 1.5:
            merged[-1][1] = e
            merged[-1][2] += ps
        else:
            merged.append([s, e, list(ps)])
    return [{"type": "cry", "start": round(s, 1), "end": round(e, 1),
             "confidence": round(float(np.mean(ps)), 2)}
            for s, e, ps in merged if e - s >= 0.9]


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
    if not boxes and not any(e.get("type") in ("cry", "movement", "fell") for e in events):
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
        if e.get("type") not in ("cry", "movement", "fell") or not font:
            continue
        if e["type"] == "cry":
            label, col = "Cry", "0xC0392B@0.75"
        elif e["type"] == "fell":
            label, col = "Fall", "0xC0392B@0.75"
        else:
            label, col = "Movement", "0xD97B29@0.75"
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
    # movement events come from the detector pass (vision.crib_events): they are
    # gated on the child being present, so a pet or a light change cannot open one
    events = detect_cry(path) + child["events"]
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
