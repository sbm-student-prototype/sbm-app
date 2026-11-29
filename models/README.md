# Models

## person_detection_mediapipe_2023mar.onnx

MediaPipe person detector, 12 MB, 224x224 input, single-shot boxes plus body
landmarks. Taken from the OpenCV Zoo:

- source: https://github.com/opencv/opencv_zoo/tree/main/models/person_detection_mediapipe
- licence: Apache License 2.0 (see `LICENSE-person-detection.txt`)
- upstream model card and reported numbers live in that folder's README

Why this one: it runs on the CPU through OpenCV's own `dnn` module, which is
already a dependency, so the app needs no extra package, no model download at
runtime and no network call. A 224x224 frame costs roughly 15 to 25 ms here,
which lets the analyser sample a clip at 2 frames per second and still stay
responsive on free hosting.

`mp_persondet.py` at the repo root is the OpenCV Zoo helper class that carries
the detector's anchor table, copied unmodified. `vision.py` wraps it and does
the decode itself, because OpenCV 5 returns the two output tensors in the
opposite order from the one the published demo assumes.
