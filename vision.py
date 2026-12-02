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
    """Run the detector over sampled frames and keep the child's track.

    Every person is detected per frame, linked into tracks, and the child is
    chosen as the smallest steady track (a sitting adult still reads taller
    than a baby). Returns [(t, box|None, score, frame_width, frame_height,
    aspect|None, frac, blob, disp)]:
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
    raw: list[tuple] = []
    idx = 0
    prev_gray = None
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

            cands = _detect_all(net, frame)
            raw.append((round(t, 2), fw, fh, round(frac, 4), round(blob, 4), cands))
        idx += 1
    cap.release()
    return _child_track_samples(raw, hz)


TRACK_MISS = 8        # samples a track may go unseen before it is closed
TRACK_DIST = 0.30     # max centre travel between samples, in frame diagonals
TRACK_MIN = 10        # a track needs this many boxes to count as a person
STITCH_GAP = 15       # samples; fragments this close with matching size join
STITCH_SIZE = 1.6     # max box-height ratio when joining fragments


def _link_tracks(raw: list) -> list[dict]:
    """Link per-frame person boxes into tracks by centre proximity.

    The detector sees everyone in the room; tracking each person separately is
    what lets the child be chosen by size instead of by whoever was seen first.
    """
    tracks: list[dict] = []
    for i, (_t, fw, fh, _frac, _blob, cands) in enumerate(raw):
        diag = float(np.hypot(fw, fh)) or 1.0
        used: set[int] = []
        for box, score, aspect in cands:
            cx = (box[0] + box[2]) / 2
            cy = (box[1] + box[3]) / 2
            best, best_d = None, TRACK_DIST * diag
            for tr in tracks:
                if tr["last"] is None or i - tr["last_i"] > TRACK_MISS or tr["last"] in used:
                    continue
                bx = tr["boxes"][tr["last_i"]][0]
                bx_c = ((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2)
                d = float(np.hypot(cx - bx_c[0], cy - bx_c[1]))
                if d < best_d:
                    best, best_d = tr, d
            if best is None:
                tracks.append({"boxes": {i: (box, score, aspect)}, "last_i": i, "last": object()})
            else:
                best["boxes"][i] = (box, score, aspect)
                best["last_i"] = i
                used.append(best["last"])
    return tracks


def _stitch(tracks: list[dict], fw: float, fh: float) -> list[dict]:
    """Join track fragments that belong to one person.

    A jumping child drops out of the detector for seconds at a time; without
    stitching, each bounce becomes its own fragment and no fragment is long
    enough to count. Fragments only join when they do not overlap in time
    (two different children are visible at once, so they can never join),
    the gap is short, the centre stays close and the box height is similar.
    """
    diag = float(np.hypot(fw, fh)) or 1.0
    tracks = sorted(tracks, key=lambda tr: min(tr["boxes"]))
    changed = True
    while changed:
        changed = False
        for i in range(len(tracks)):
            a = tracks[i]
            a_end, a_start = max(a["boxes"]), min(a["boxes"])
            a_last = a["boxes"][a_end][0]
            a_h = a_last[3] - a_last[1]
            a_c = ((a_last[0] + a_last[2]) / 2, (a_last[1] + a_last[3]) / 2)
            for j in range(i + 1, len(tracks)):
                b = tracks[j]
                b_start, b_end = min(b["boxes"]), max(b["boxes"])
                if b_start < a_end or b_start - a_end > STITCH_GAP:
                    continue  # overlapping in time (different person) or too far
                b_first = b["boxes"][b_start][0]
                b_h = b_first[3] - b_first[1]
                b_c = ((b_first[0] + b_first[2]) / 2, (b_first[1] + b_first[3]) / 2)
                if max(a_h, b_h) / max(min(a_h, b_h), 1.0) > STITCH_SIZE:
                    continue
                if float(np.hypot(a_c[0] - b_c[0], a_c[1] - b_c[1])) > TRACK_DIST * diag:
                    continue
                a["boxes"].update(b["boxes"])
                tracks.pop(j)
                changed = True
                break
            if changed:
                break
    return tracks


def _pick_track(tracks: list[dict], n_samples: int):
    """The child is the person track with the smallest typical box height.

    Adults read taller than a baby even sitting down, at any distance from the
    camera, so the smallest steady track is the child. One track means the
    room had one visible person and there is nothing to choose.
    """
    big = [tr for tr in tracks
           if len(tr["boxes"]) >= max(TRACK_MIN, min(40, int(0.08 * n_samples)))]
    if not big:
        return None
    def med_h(tr):
        hs = sorted((b[0][3] - b[0][1]) for b in tr["boxes"].values())
        return hs[len(hs) // 2]
    return min(big, key=lambda tr: (med_h(tr), -len(tr["boxes"])))


SIBLING_SIZE = 1.6  # tracks this close in height to the child are siblings


def _child_track_samples(raw: list, hz: float) -> list[tuple]:
    """Rebuild the sample list around the chosen child track.

    Tracks within SIBLING_SIZE of the child's typical height count as the
    same child for presence: two small children in one room cannot be told
    apart reliably yet, so they are reported as one (known limitation). An
    adult reads clearly taller and stays excluded.
    """
    fw = raw[0][1] if raw else 640.0
    fh = raw[0][2] if raw else 480.0
    tracks = _stitch(_link_tracks(raw), fw, fh)
    child = _pick_track(tracks, len(raw))
    pool = [child] if child else []
    if child:
        # siblings join only when the child alone is barely seen: a second
        # small child explains thin coverage, an adult in frame does not
        own = sum(1 for i in range(len(raw))
                  if i in child["boxes"]
                  and child["boxes"][i][1] >= MIN_SCORE
                  and (child["boxes"][i][0][3] - child["boxes"][i][0][1]) / fh >= MIN_BOX_H)
        if own / max(len(raw), 1) < MIN_PRESENT_SHARE:
            hs = sorted((b[0][3] - b[0][1]) for b in child["boxes"].values())
            med = hs[len(hs) // 2]
            pool += [tr for tr in tracks if tr is not child
                     and sorted((b[0][3] - b[0][1]) for b in tr["boxes"].values())[len(tr["boxes"]) // 2]
                     <= SIBLING_SIZE * med]
    out: list[tuple] = []
    prev = None
    prev_i = None
    for i, (t, fw, fh, frac, blob, _cands) in enumerate(raw):
        cur = None
        for tr in pool:
            if i in tr["boxes"]:
                cur = tr["boxes"][i]
                if tr is child:
                    break  # the child's own box wins over a sibling's
        if cur is not None and child and i in child["boxes"]:
            cur = child["boxes"][i]
        disp = 0.0
        if cur and prev and prev_i is not None and i - prev_i > 2:
            prev = None  # reappeared somewhere else: not a measured jump
        if cur and prev:
            cx = (cur[0][0] + cur[0][2]) / 2 / fw
            cy = (cur[0][1] + cur[0][3]) / 2 / fh
            px = (prev[0][0] + prev[0][2]) / 2 / fw
            py = (prev[0][1] + prev[0][3]) / 2 / fh
            disp = float(np.hypot(cx - px, cy - py)) * hz
            if disp > TRACK_DIST * float(np.hypot(1.0, fh / fw)) * hz:
                disp = 0.0  # track switch between frames, not measured motion
        if cur:
            out.append((t, cur[0], round(cur[1], 4), fw, fh,
                        round(cur[2], 3), frac, blob, round(disp, 4)))
            prev = cur
            prev_i = i
        else:
            out.append((t, None, 0.0, fw, fh, None, frac, blob, 0.0))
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

    # left the crib: the last time the child is seen, then a long absence
    # before the clip ends (being picked up counts). Evaluated once from the
    # final sighting, so short trailing detections cannot mask the absence.
    seen_idx = [i for i, s in enumerate(samples) if is_child(s)]
    if seen_idx:
        last = samples[seen_idx[-1]][0]
        back = None
        absent_for = samples[-1][0] - last
        if absent_for >= ABSENT_S:
            conf = float(np.mean([samples[i][2] for i in seen_idx[-10:]]))
            end = last + 0.5 + 2.5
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

    # fell by posture: the child goes from upright to prone quickly while
    # staying in view. Upright reads aspect >= 1.5, lying prone reads <= 1.25
    # on the sampled clips; a voluntary sit-down ends higher, and lying down
    # on purpose takes longer than FALL_FAST_S.
    FALL_FAST_S = 2.0
    FALL_UP = 1.7     # kneeling/standing; a deliberate roll or sit-down starts lower
    FALL_PRONE = 1.25
    asp_pts = [(s[0], s[5], s[2]) for s in samples if is_child(s) and s[5] is not None]
    if len(asp_pts) >= 3:
        vals = [a for _t, a, _s in asp_pts]
        sm = [float(np.median(vals[max(0, i - 1):i + 2])) for i in range(len(vals))]
        fired_up_to = -1e9
        for i in range(1, len(asp_pts)):
            t, a, _s = asp_pts[i]
            if sm[i] > FALL_PRONE or t - fired_up_to < 4.0:
                continue
            back = [(asp_pts[j][0], sm[j]) for j in range(max(0, i - 8), i)
                    if asp_pts[i][0] - asp_pts[j][0] <= FALL_FAST_S]
            up = [bt for bt, ba in back if ba >= FALL_UP]
            if up:
                t0 = max(up)
                conf = float(np.mean([s for tt, _a, s in asp_pts if t0 <= tt <= t])) 
                events.append({"type": "fell", "start": round(t0 + 0.2, 1),
                               "end": round(t, 1), "confidence": round(conf, 2)})
                fired_up_to = t
    # a posture fall and an absence fall for the same moment are one fall
    falls = sorted([e for e in events if e["type"] == "fell"], key=lambda e: e["start"])
    deduped: list[dict] = []
    for e in falls:
        if deduped and e["start"] - deduped[-1]["end"] < 4.0:
            deduped[-1]["end"] = max(deduped[-1]["end"], e["end"])
            deduped[-1]["confidence"] = round(max(deduped[-1]["confidence"], e["confidence"]), 2)
        else:
            deduped.append(dict(e))
    events = [e for e in events if e["type"] != "fell"] + deduped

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
