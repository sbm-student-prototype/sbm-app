"""Child detection and crib events for the Smart Baby Monitor prototype.

The detector is YOLOX from the OpenCV Zoo
(models/object_detection_yolox_2022nov.onnx, Apache 2.0), a general 80-class
object detector. It runs through the OpenCV that is already installed, so
there is no extra package, no model download at runtime and no network call.

It replaced the earlier MediaPipe person detector, which measured as unable to
tell cats from babies: a playing cat scored up to 1.00 as "person". On the
validation clips YOLOX scores cats 0.001-0.21 as person (and correctly reports
"cat" at 0.89-0.93) while babies score 0.77-0.94. As a second guard, a frame
where the cat or dog class outscores the person class is treated as no child.

What this detector is and is not: it is a general object detector trained on
everyday photos (COCO), not on crib cameras. A crib is the hard case: the
child is close, small, partly under a blanket and often lit by infrared.
Confidence therefore reads lower here than in a room scene, and a miss is
possible. Every event keeps the detector score or calibrated probability it
came from, and the app states this limit instead of implying a medical
guarantee.

Events produced (same names the app already shows):
  movement   sustained movement while the child is present
  stood_up   the child's box turns clearly taller than wide
  near_edge  the child's box centre sits in the outer margin of the frame
  left_crib  the child was present, then absent for a few seconds
  danger     stood up while near the edge (the fall-risk combination)
  fell       the child vanished and reappeared clearly lower, moving down fast
             (heuristic: a careful climb-down can look the same; reported as a
             prototype signal, not a measurement)

Movement and stood-up probabilities come from logistic fits measured on 10
open-licence test clips (2 Dec 2026; 181 movement samples, 156 posture
samples). Leave-one-clip-out per-sample accuracy measured on those clips:
movement 0.73, stood_up 0.84. Small sample, prototype-grade numbers.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = Path(__file__).with_name("models") / "object_detection_yolox_2022nov.onnx"

SCORE_MIN = 0.35      # person score below this is treated as "nothing recorded"
SAMPLE_HZ = 5.0       # frames per second fed to the detector
MAX_SAMPLES = 300     # cap so a long clip cannot stall the free hosting
EDGE_MARGIN = 0.18    # centre within the outer 18% of the frame width
MIN_EVENT_S = 1.0     # an event must hold for at least this long
ABSENT_S = 3.0        # absence this long after presence means out of the crib
MIN_BOX_H = 0.10      # child box must be at least this tall in the frame
MIN_SCORE = 0.35      # box must carry this much person score to count as the child
                   # (matches the detector floor SCORE_MIN; the cat/dog class guard
                   # stays the real animal defence: cats measure 0.001-0.21)
MIN_RUN = 3           # presence must hold for 3 samples before it counts
MIN_PRESENT_SHARE = 0.25  # child must be seen in this share of samples to report events
P_EVENT = 0.5         # calibrated probability that opens a movement/stood-up event

_INPUT = 416  # the published YOLOX 2022nov input size; 320 missed small persons
_PERSON, _CAT, _DOG = 0, 15, 16  # COCO class indices

# Logistic fits from the labelled validation clips (see module docstring).
# movement: p = sigmoid(w0 + w . ((frac, blob, disp) - mu) / sd)
_MOV_MU = np.array([0.2419, 0.3131, 0.0816])
_MOV_SD = np.array([0.2215, 0.2870, 0.1220])
_MOV_W = np.array([-0.8824, -0.9584, 2.7558, 0.0606])
# stood_up: p = sigmoid(w0 + w1 * (aspect - mu) / sd)
_UP_MU, _UP_SD, _UP_W = 1.3928, 0.5806, (-1.5550, 2.0784)


def _sigmoid(z):
    return 1.0 / (1.0 + np.exp(-z))


@lru_cache(maxsize=1)
def _grids():
    grids, strides = [], []
    for s in (8, 16, 32):
        n = _INPUT // s
        xv, yv = np.meshgrid(np.arange(n), np.arange(n))
        grids.append(np.stack((xv, yv), 2).reshape(-1, 2))
        strides.append(np.full((n * n, 1), s))
    return np.concatenate(grids), np.concatenate(strides)


@lru_cache(maxsize=1)
def _net():
    """Load the detector once per process. None when the model is missing."""
    if not MODEL.exists():
        return None
    try:
        import cv2
        return cv2.dnn.readNet(str(MODEL))
    except Exception:
        return None


ADULT_HFRAC = 0.75  # a person box filling this much of the frame height is an adult leaning in, not the child


def _iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if inter <= 0:
        return 0.0
    area = lambda q: max(0.0, q[2] - q[0]) * max(0.0, q[3] - q[1])
    return inter / max(area(a) + area(b) - inter, 1e-6)


def _detect_all(net, frame) -> list:
    """Every person in one frame: [(box, score, aspect)], best score first.

    The frame is suppressed when the cat or dog class outscores the best person
    class. Duplicate boxes over the same person are removed with a greedy NMS.
    """
    import cv2
    h, w = frame.shape[:2]
    r = min(_INPUT / h, _INPUT / w)
    nh, nw = int(h * r), int(w * r)
    img = cv2.resize(frame, (nw, nh))
    canvas = np.zeros((_INPUT, _INPUT, 3), np.uint8)
    top, left = (_INPUT - nh) // 2, (_INPUT - nw) // 2
    canvas[top:top + nh, left:left + nw] = img
    blob = np.transpose(canvas, (2, 0, 1))[np.newaxis].astype(np.float32)
    net.setInput(blob)
    out = net.forward(net.getUnconnectedOutLayersNames())[0][0]
    obj = out[:, 4:5]
    scores = obj * out[:, 5:]
    person = scores[:, _PERSON]
    best = float(person.max())
    if best < SCORE_MIN:
        return []
    animal = max(float(scores[:, _CAT].max()), float(scores[:, _DOG].max()))
    if animal > best:
        return []  # a pet explains this frame better than a child
    grids, estr = _grids()
    cands = []
    for i in np.where(person >= SCORE_MIN)[0]:
        cx = (out[i, 0] + grids[i, 0]) * estr[i, 0]
        cy = (out[i, 1] + grids[i, 1]) * estr[i, 0]
        bw = float(np.exp(out[i, 2]) * estr[i, 0])
        bh = float(np.exp(out[i, 3]) * estr[i, 0])
        x1 = (cx - bw / 2 - left) / r
        y1 = (cy - bh / 2 - top) / r
        box = (float(x1), float(y1), float(x1 + bw / r), float(y1 + bh / r))
        # frame-normalised aspect, matching what the calibration was fitted on
        aspect = (bh / h) / max(bw / w, 1e-6)
        cands.append((box, float(person[i]), aspect))
    cands.sort(key=lambda d: d[1], reverse=True)
    keep: list = []
    for c in cands:
        if all(_iou(c[0], k[0]) < 0.5 for k in keep):
            keep.append(c)
    return keep


def _pick_child(dets: list, prev_box, fh: float):
    """Choose the child among the frame's person boxes.

    Adults near the camera fill the frame, so when several people are visible
    the child is the smaller box; frame-filling boxes are dropped while a
    smaller person exists. Track continuity keeps the same child across frames.
    """
    if not dets:
        return None
    if len(dets) == 1:
        return dets[0]
    small = [d for d in dets if (d[0][3] - d[0][1]) / fh < ADULT_HFRAC]
    cand = small or dets
    if prev_box is not None:
        px, py = (prev_box[0] + prev_box[2]) / 2, (prev_box[1] + prev_box[3]) / 2
        return min(cand, key=lambda d: (((d[0][0] + d[0][2]) / 2 - px) ** 2 + ((d[0][1] + d[0][3]) / 2 - py) ** 2))
    return min(cand, key=lambda d: (d[0][2] - d[0][0]) * (d[0][3] - d[0][1]))


def _detect(net, frame):
    """Best person detection in one frame: (box, score, aspect) or None."""
    dets = _detect_all(net, frame)
    return dets[0] if dets else None


def sample_boxes(path, hz: float = SAMPLE_HZ) -> list[tuple]:
    """Run the detector over sampled frames.

    Returns [(t, box|None, score, frame_width, frame_height, aspect|None,
              frac, blob, disp)]:
      aspect  box height/width: near 1 lying, clearly above ~1.6 upright
      frac    changed-pixel share versus the previous sampled frame
      blob    largest changed-region share
      disp    box-centre travel per second, in frame fractions
    """
    net = _net()
    if net is None:
        return []
    import cv2

    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        return []
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    step = max(1, int(round(fps / hz)))
    if total and total / step > MAX_SAMPLES:
        step = max(1, int(round(total / MAX_SAMPLES)))
    out: list[tuple] = []
    idx = 0
    prev_gray = None
    prev_det = None
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if not ok:
                break
            if frame.shape[1] > 640:  # smaller input keeps a long clip fast on CPU
                frame = cv2.resize(frame, (640, int(frame.shape[0] * 640 / frame.shape[1])))
            fw, fh = frame.shape[1], frame.shape[0]
            t = idx / fps

            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            gray = cv2.GaussianBlur(gray, (21, 21), 0)
            frac = blob = 0.0
            if prev_gray is not None:
                # normalise global brightness so light changes do not look like motion
                g = gray.astype(np.float32)
                g = g - g.mean() + prev_gray.mean()
                diff = cv2.absdiff(g.astype(np.uint8), prev_gray)
                _, th = cv2.threshold(diff, 20, 255, cv2.THRESH_BINARY)
                th = cv2.morphologyEx(th, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
                frac = float(np.count_nonzero(th)) / th.size
                merged = cv2.morphologyEx(th, cv2.MORPH_CLOSE,
                                          cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
                n_lab, _l, stats, _c = cv2.connectedComponentsWithStats(merged, connectivity=8)
                blob = float(stats[1:, cv2.CC_STAT_AREA].max()) / merged.size if n_lab > 1 else 0.0
            prev_gray = gray

            det = _pick_child(_detect_all(net, frame), prev_det[0] if prev_det else None, fh)
            disp = 0.0
            if det and prev_det:
                cx = ((det[0][0] + det[0][2]) / 2 / fw)
                cy = ((det[0][1] + det[0][3]) / 2 / fh)
                px = ((prev_det[0][0] + prev_det[0][2]) / 2 / fw)
                py = ((prev_det[0][1] + prev_det[0][3]) / 2 / fh)
                disp = float(np.hypot(cx - px, cy - py)) * hz
            if det:
                prev_det = det
            if det:
                out.append((round(t, 2), det[0], round(det[1], 4), fw, fh,
                            round(det[2], 3), round(frac, 4), round(blob, 4), round(disp, 4)))
            else:
                out.append((round(t, 2), None, 0.0, fw, fh, None,
                            round(frac, 4), round(blob, 4), 0.0))
        idx += 1
    cap.release()
    return out


def _f(s, i, default=None):
    return s[i] if len(s) > i else default


def _p_move(s) -> float:
    v = (np.array([_f(s, 6, 0.0), _f(s, 7, 0.0), _f(s, 8, 0.0)]) - _MOV_MU) / _MOV_SD
    return float(_sigmoid(_MOV_W[0] + _MOV_W[1:] @ v))


def _p_stand(s) -> float | None:
    a = _f(s, 5)
    if a is None:
        return None
    return float(_sigmoid(_UP_W[0] + _UP_W[1] * (a - _UP_MU) / _UP_SD))


def _runs(samples: list[tuple], flag) -> list[list[int]]:
    """Index runs where flag(sample) is true, bridging a single missing sample."""
    runs: list[list[int]] = []
    cur: list[int] = []
    for i, s in enumerate(samples):
        if flag(s):
            cur.append(i)
        elif cur:
            if i + 1 < len(samples) and flag(samples[i + 1]):
                cur.append(i)  # one blip, keep the run together
            else:
                runs.append(cur)
                cur = []
    if cur:
        runs.append(cur)
    return runs


def crib_events(samples: list[tuple]) -> list[dict]:
    """Turn detector samples into movement / stood_up / near_edge / left_crib.

    Kept as a pure function of the sample list so the logic can be unit tested
    without a video file.
    """
    if len(samples) < 3:
        return []

    def is_child(s):
        """A box counts only when it is big enough and sure enough to be the child."""
        if s[1] is None or s[2] < MIN_SCORE:
            return False
        fh = s[4] or 480.0
        return (s[1][3] - s[1][1]) / fh >= MIN_BOX_H

    seen = sum(1 for s in samples if is_child(s))
    # a detector that catches the child in only a handful of frames is guessing;
    # report nothing rather than a risky-sounding event
    if not seen or seen / len(samples) < MIN_PRESENT_SHARE:
        return []

    events: list[dict] = []
    present = [r for r in _runs(samples, is_child) if len(r) >= MIN_RUN]

    # movement: calibrated probability from diff area, region size and box travel,
    # only while the child is present, so a pet or a light change cannot open one
    def moving(s):
        return is_child(s) and _p_move(s) >= P_EVENT

    for r in _runs(samples, moving):
        seg = [samples[j] for j in r]
        t0, t1 = seg[0][0], seg[-1][0]
        if t1 - t0 + 1.0 / SAMPLE_HZ >= MIN_EVENT_S:
            ps = [_p_move(s) for s in seg if moving(s)]
            conf = float(np.mean(ps)) if ps else 0.0
            events.append({"type": "movement", "start": round(t0, 1),
                           "end": round(t1 + 1.0 / SAMPLE_HZ, 1),
                           "confidence": round(conf, 2)})

    for run in present:
        sub = [samples[i] for i in run if samples[i][1] is not None]
        if len(sub) < 2:
            continue
        score = float(np.mean([b[2] for b in sub]))

        # stood up: the box is a real bounding box, so posture shows in its
        # aspect ratio: lying reads near 1.0, sitting ~1.5, standing ~1.75-2.9
        # on the validation clips. The calibrated probability is smoothed over
        # 3 samples and must hold for MIN_EVENT_S.
        ps = [_p_stand(s) for s in sub]
        ps = [p if p is not None else 0.0 for p in ps]
        smooth = [float(np.median(ps[max(0, i - 1):i + 2])) for i in range(len(ps))]
        for r in _runs(sub, lambda s: smooth[sub.index(s)] >= P_EVENT):
            seg = [sub[j] for j in r if sub[j][1] is not None]
            if not seg:
                continue
            t0, t1 = seg[0][0], seg[-1][0]
            if t1 - t0 + 1.0 / SAMPLE_HZ >= MIN_EVENT_S:
                conf = float(np.mean([max(_p_stand(s) or 0.0, 0.0) for s in seg]))
                events.append({"type": "stood_up", "start": round(t0, 1),
                               "end": round(t1 + 1.0 / SAMPLE_HZ, 1),
                               "confidence": round(conf, 2)})

        # near the edge: box centre in the outer margin of the frame
        def at_edge(s):
            fw = s[3] or 640.0
            cx = (s[1][0] + s[1][2]) / 2 / fw
            return cx < EDGE_MARGIN or cx > 1 - EDGE_MARGIN

        for r in _runs(sub, at_edge):
            seg = [sub[j] for j in r if sub[j][1] is not None]
            if not seg:
                continue
            t0, t1 = seg[0][0], seg[-1][0]
            if t1 - t0 + 1.0 / SAMPLE_HZ >= MIN_EVENT_S:
                conf = float(np.mean([s[2] for s in seg]))
                events.append({"type": "near_edge", "start": round(t0, 1),
                               "end": round(t1 + 1.0 / SAMPLE_HZ, 1),
                               "confidence": round(conf, 2)})

    # left the crib: presence, then a long absence before the clip ends
    for run in present:
        last = samples[run[-1]][0]
        after = [s for s in samples if s[0] > last]
        if not after:
            continue  # the child is still there when the clip ends
        back = next((s[0] for s in after if is_child(s)), None)
        absent_for = (back if back is not None else samples[-1][0]) - last
        if absent_for >= ABSENT_S:
            conf = float(np.mean([samples[i][2] for i in run]))
            end = last + 0.5 + (2.5 if back is None else max(1.0, min(back - last, 2.5)))
            events.append({"type": "left_crib", "start": round(last + 0.5, 1),
                           "end": round(end, 1), "confidence": round(conf, 2)})

    # danger: stood up while near the edge. Built from the two measured
    # signals above; on a crib-filling camera the frame edge is the crib edge.
    def _overlap(a, b):
        return min(a["end"], b["end"]) - max(a["start"], b["start"])
    stood = [e for e in events if e["type"] == "stood_up"]
    edges = [e for e in events if e["type"] == "near_edge"]
    for se in stood:
        for ee in edges:
            ov = _overlap(se, ee)
            if ov >= MIN_EVENT_S:
                events.append({"type": "danger",
                               "start": round(max(se["start"], ee["start"]), 1),
                               "end": round(min(se["end"], ee["end"]), 1),
                               "confidence": round(min(se["confidence"], ee["confidence"]), 2)})

    # fell: presence run ends, and within FALL_GAP_S a child box reappears
    # clearly lower and keeps moving down fast. Heuristic, n=1 clip so far.
    FALL_GAP_S = 8.0
    FALL_DROP = 0.10      # centre must reappear at least this much lower (frame fraction)
    FALL_SPEED = 0.02     # median downward centre travel per sample after reappearance
    for run in present:
        last_i = run[-1]
        last_s = samples[last_i]
        if last_s[1] is None:
            continue
        fh = last_s[4] or 480.0
        last_cy = (last_s[1][1] + last_s[1][3]) / 2 / fh
        after = [(i, s) for i, s in enumerate(samples)
                 if 0.5 <= s[0] - last_s[0] <= FALL_GAP_S and is_child(s)]
        if not after:
            continue
        ri, rs = after[0]
        re_cy = (rs[1][1] + rs[1][3]) / 2 / fh
        if re_cy - last_cy < FALL_DROP:
            continue
        traj = [s for _i, s in after[:6]]
        dys = [((b[1][1] + b[1][3]) / 2 - (a[1][1] + a[1][3]) / 2) / fh
               for a, b in zip(traj, traj[1:])]
        if not dys or float(np.median(dys)) < FALL_SPEED:
            continue
        conf = float(np.mean([s[2] for _i, s in after[:4]]))
        events.append({"type": "fell", "start": round(last_s[0] + 0.3, 1),
                       "end": round(traj[-1][0] + 0.3, 1),
                       "confidence": round(conf, 2)})
        # the fall explains this absence: drop a left_crib that starts inside it
        events = [e for e in events
                  if not (e["type"] == "left_crib" and last_s[0] - 1.0 <= e["start"] <= traj[-1][0] + 1.0)]

    events.sort(key=lambda e: e["start"])
    return events


def analyse_child(path) -> dict:
    """Detector pass plus derived events for one clip."""
    samples = sample_boxes(path)
    if not samples:
        return {"child_detected": None, "samples": 0, "events": [],
                "note": "person detector not available"}
    found = sum(1 for s in samples if s[1] is not None)
    confident = sum(1 for s in samples
                    if s[1] is not None and s[2] >= MIN_SCORE
                    and (s[1][3] - s[1][1]) / (s[4] or 480.0) >= MIN_BOX_H)
    return {
        "child_detected": confident / len(samples) >= MIN_PRESENT_SHARE if samples else False,
        "samples": len(samples),
        "samples_with_child": found,
        "events": crib_events(samples),
        # per-sample boxes for the annotated replay: (t, box|None, score, w, h)
        "detections": [[s[0], list(s[1]) if s[1] is not None else None,
                        round(s[2], 3), s[3], s[4]] for s in samples],
    }
