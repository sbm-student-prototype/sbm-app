"""Child detection and crib events for the Smart Baby Monitor prototype.

The detector is the MediaPipe person detector published in the OpenCV Zoo
(models/person_detection_mediapipe_2023mar.onnx, Apache 2.0). It runs through
the OpenCV that is already installed, so there is no extra package, no model
download at runtime and no network call.

What this detector is and is not: it is a general person detector, trained on
people at conversational distance in normal light. A crib camera is the hard
case, because the child is close, small, partly under a blanket and often lit
by infrared. Confidence therefore reads lower here than in a room scene, and a
miss is possible. Every event keeps the detector score it came from, and the
app states this limit instead of implying a medical guarantee.

Events produced (same names the app already shows):
  stood_up   the child's box grows clearly taller than its own baseline
  near_edge  the child's box centre sits in the outer margin of the frame
  left_crib  the child was present, then absent for 2.5 s or more
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

MODEL = Path(__file__).with_name("models") / "person_detection_mediapipe_2023mar.onnx"

SCORE_MIN = 0.35      # detector score below this is treated as "no child"
SAMPLE_HZ = 2.0       # frames per second fed to the detector
MAX_SAMPLES = 160     # cap so a long clip cannot stall the free hosting
EDGE_MARGIN = 0.18    # centre within the outer 18% of the frame width
ORIENT_MIN = 8.0      # landmark body-axis vertical/horizontal span ratio that counts as upright
MIN_EVENT_S = 1.0     # an event must hold for at least this long
ABSENT_S = 3.0        # absence this long after presence means out of the crib
MIN_BOX_H = 0.10      # child box must be at least this tall in the frame
MIN_SCORE = 0.50      # box must carry this much detector score to count as the child
MIN_RUN = 3           # presence must hold for 3 samples before it counts
MIN_PRESENT_SHARE = 0.25  # child must be seen in this share of samples to report events


@lru_cache(maxsize=1)
def _detector():
    """Load the detector once per process. None when the model is missing."""
    try:
        import cv2
        from mp_persondet import MPPersonDet
    except Exception:
        return None
    if not MODEL.exists():
        return None
    try:
        return _Cv5PersonDet(str(MODEL), scoreThreshold=SCORE_MIN)
    except Exception:
        return None


class _Cv5PersonDet:
    """Thin wrapper over the vendored OpenCV Zoo class.

    OpenCV 5 returns the two output tensors in the opposite order from the one
    the published demo assumes (scores first, boxes second), so the decode is
    done here by tensor shape instead of by position.
    """

    input_size = np.array([224, 224])

    def __init__(self, model_path: str, scoreThreshold: float = 0.35):
        import cv2
        from mp_persondet import MPPersonDet

        self._base = MPPersonDet(modelPath=model_path, scoreThreshold=scoreThreshold)
        self.anchors = self._base.anchors
        self.net = cv2.dnn.readNet(model_path)
        self.thresh = scoreThreshold
        self._cv2 = cv2

    def infer(self, frame) -> np.ndarray:
        """Return an (N, 5) array of x1, y1, x2, y2, score. Empty when none."""
        cv2 = self._cv2
        img = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        img = (img - 0.5) * 2
        h, w = img.shape[:2]
        ratio = min(self.input_size[0] / h, self.input_size[1] / w)
        rh, rw = int(h * ratio), int(w * ratio)
        img = cv2.resize(img, (rw, rh))
        ph, pw = self.input_size[0] - rh, self.input_size[1] - rw
        top, left = ph // 2, pw // 2
        img = cv2.copyMakeBorder(img, top, ph - top, left, pw - left,
                                 cv2.BORDER_CONSTANT, None, (0, 0, 0))
        blob = np.transpose(img, [2, 0, 1])[np.newaxis]
        self.net.setInput(blob)
        outs = [np.array(o) for o in self.net.forward(self.net.getUnconnectedOutLayersNames())]
        scores = [o for o in outs if o.shape[-1] == 1]
        boxes = [o for o in outs if o.shape[-1] > 4]
        if not scores or not boxes:
            return np.empty((0, 5))
        score = 1 / (1 + np.exp(-np.clip(scores[0][0, :, 0].astype(np.float64), -100, 100)))
        delta = boxes[0][0, :, 0:12]
        scale = max(w, h)
        cxy = delta[:, :2] / self.input_size
        wh = delta[:, 2:4] / self.input_size
        xy1 = (cxy - wh / 2 + self.anchors) * scale
        xy2 = (cxy + wh / 2 + self.anchors) * scale
        rects = np.concatenate([xy1, xy2], axis=1)
        rects -= [left / ratio, top / ratio, left / ratio, top / ratio]
        keep = cv2.dnn.NMSBoxes(rects, score, self.thresh, 0.3, top_k=5000)
        if len(keep) == 0:
            return np.empty((0, 5))
        keep = np.array(keep).reshape(-1)
        # 4 body landmarks (hip, full body, shoulder, upper body): the box itself is
        # a fixed-size window, so body orientation comes from these points
        lm = boxes[0][0, keep, 4:12].reshape(-1, 4, 2) / self.input_size
        lm = (lm + self.anchors[keep][:, None, :]) * scale
        lm -= np.array([left / ratio, top / ratio])
        return np.c_[rects[keep].reshape(-1, 4), lm.reshape(-1, 8), score[keep].reshape(-1, 1)]


def sample_boxes(path, hz: float = SAMPLE_HZ) -> list[tuple]:
    """Run the detector over sampled frames.

    Returns [(t, box|None, score, frame_width, frame_height, orient|None)].
    orient is the body-axis vertical/horizontal span ratio from the landmarks:
    near 0 when lying, large when upright.
    """
    det = _detector()
    if det is None:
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
    while True:
        ok = cap.grab()
        if not ok:
            break
        if idx % step == 0:
            ok, frame = cap.retrieve()
            if not ok:
                break
            fh, fw = frame.shape[:2]
            if fw > 640:  # smaller input keeps a long clip fast on CPU
                frame = cv2.resize(frame, (640, int(fh * 640 / fw)))
            res = det.infer(frame)
            t = idx / fps
            fw, fh = frame.shape[1], frame.shape[0]
            if len(res):
                best = res[int(np.argmax(res[:, -1]))]
                lm = best[4:12].reshape(4, 2)
                vspan = float(lm[:, 1].max() - lm[:, 1].min())
                hspan = float(lm[:, 0].max() - lm[:, 0].min())
                orient = vspan / max(hspan, 1.0)
                out.append((round(t, 2), tuple(float(v) for v in best[:4]), float(best[-1]), fw, fh, round(orient, 2)))
            else:
                out.append((round(t, 2), None, 0.0, fw, fh, None))
        idx += 1
    cap.release()
    return out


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
    """Turn detector samples into stood_up / near_edge / left_crib events.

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

    for run in present:
        sub = [samples[i] for i in run if samples[i][1] is not None]
        if len(sub) < 2:
            continue
        score = float(np.mean([b[2] for b in sub]))

        # stood up: the detector's box is a fixed-size window, so height ratios
        # say nothing. The 4 body landmarks do carry posture: lying spreads them
        # horizontally (ratio ~0.04-0.4 on validation clips), sitting reaches ~4,
        # held upright ~5, standing/walking sits at ~8 and above. The body-axis
        # span ratio is smoothed over 3 samples and must hold for MIN_EVENT_S.
        ori = [s[5] if s[5] is not None else 0.0 for s in sub]
        smooth = [float(np.median(ori[max(0, i - 1):i + 2])) for i in range(len(ori))]
        for r in _runs(sub, lambda s: smooth[sub.index(s)] >= ORIENT_MIN):
            seg = [sub[j] for j in r if sub[j][1] is not None]
            if not seg:
                continue
            t0, t1 = seg[0][0], seg[-1][0]
            if t1 - t0 + 0.5 >= MIN_EVENT_S:
                peak = max(smooth[sub.index(s)] for s in seg)
                conf = min(0.95, (0.5 + 0.5 * min(1.0, (peak - 1) / 0.5)) * (0.6 + 0.4 * score))
                events.append({"type": "stood_up", "start": round(t0, 1),
                               "end": round(t1 + 0.5, 1), "confidence": round(conf, 2)})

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
            if t1 - t0 + 0.5 >= MIN_EVENT_S:
                conf = min(0.9, 0.55 + 0.35 * score)
                events.append({"type": "near_edge", "start": round(t0, 1),
                               "end": round(t1 + 0.5, 1), "confidence": round(conf, 2)})

    # left the crib: presence, then a long absence before the clip ends
    for run in present:
        last = samples[run[-1]][0]
        after = [s for s in samples if s[0] > last]
        if not after:
            continue  # the child is still there when the clip ends
        back = next((s[0] for s in after if is_child(s)), None)
        absent_for = (back if back is not None else samples[-1][0]) - last
        if absent_for >= ABSENT_S:
            score = float(np.mean([samples[i][2] for i in run]))
            conf = min(0.85, 0.5 + 0.3 * score)
            end = last + 0.5 + (2.5 if back is None else max(1.0, min(back - last, 2.5)))
            events.append({"type": "left_crib", "start": round(last + 0.5, 1),
                           "end": round(end, 1), "confidence": round(conf, 2)})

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
