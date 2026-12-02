# Models

- `object_detection_yolox_2022nov.onnx` — YOLOX object detector (COCO, 80
  classes), from the OpenCV Zoo. Apache 2.0, see `LICENSE-yolox.txt`.
  Used for child/pet detection and crib events (vision.py).
- `yamnet.onnx` — YAMNet audio event classifier (AudioSet), Google.
  Apache 2.0, see `LICENSE-yamnet.txt`. Used for cry probability
  (analyze.py). Class indices follow the published YAMNet class map:
  19 "Crying, sobbing", 20 "Baby cry, infant cry".

Both run fully locally (OpenCV DNN and onnxruntime). No network calls.
