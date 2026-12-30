#!/usr/bin/env python3
"""
Phase A3 System 1 Fast Vision Detector & Visual Servoing (YOLO11n ONNX).

Runs on-demand YOLO11n (320x320 ONNX) via onnxruntime on live lores RGB24
frames from shatrox-camera (camera_hub.py) for 10-20 Hz real-time person
following ("come here") and COCO object search ("find my ..."), escalating to
System 2 (Qwen3.5-0.8B VLM) only for open-vocabulary items or fallback.

Design properties:
- Zero idle memory impact: ONNX session loads lazily on demand and unloads
  explicitly at end of navigation or after idle_unload_s.
- Zero new Pi dependencies: uses already-installed onnxruntime, numpy, PIL.
- Hardware/CI safe: visual servoing, COCO alias resolution, NMS, and letterbox
  math work even when onnxruntime/numpy are unavailable or stubbed in CI.
"""

from dataclasses import dataclass
import gc
import os
import re
import threading
import time

DEFAULT_MODEL_PATH = "/usr/share/yolo-models/yolo11n_320.onnx"
DEFAULT_INPUT_SIZE = 320
DEFAULT_CONF_THRESHOLD = 0.35
DEFAULT_IOU_THRESHOLD = 0.45
DEFAULT_IDLE_UNLOAD_S = 30.0

# Safety budgets from MOTION_PERCEPTION_ROADMAP.md Phase A3 gate
MAX_SOC_TEMP_C = 70.0
MIN_MEM_AVAILABLE_MIB = 400.0

# Standard 80 COCO class names (index order matches YOLO11n ONNX output)
COCO_CLASSES = (
    "person", "bicycle", "car", "motorcycle", "airplane", "bus", "train", "truck",
    "boat", "traffic light", "fire hydrant", "stop sign", "parking meter", "bench",
    "bird", "cat", "dog", "horse", "sheep", "cow", "elephant", "bear", "zebra",
    "giraffe", "backpack", "umbrella", "handbag", "tie", "suitcase", "frisbee",
    "skis", "snowboard", "sports ball", "kite", "baseball bat", "baseball glove",
    "skateboard", "surfboard", "tennis racket", "bottle", "wine glass", "cup",
    "fork", "knife", "spoon", "bowl", "banana", "apple", "sandwich", "orange",
    "broccoli", "carrot", "hot dog", "pizza", "donut", "cake", "chair", "couch",
    "potted plant", "bed", "dining table", "toilet", "tv", "laptop", "mouse",
    "remote", "keyboard", "cell phone", "microwave", "oven", "toaster", "sink",
    "refrigerator", "book", "clock", "vase", "scissors", "teddy bear",
    "hair drier", "toothbrush",
)

_COCO_SET = frozenset(COCO_CLASSES)

# Common natural spoken aliases -> canonical COCO class name.
# Non-COCO items (e.g. "keys", "wallet", "charger", "soldering iron") return None
# so vision_search_object escalates cleanly to the System 2 VLM.
COCO_ALIASES = {
    "me": "person",
    "human": "person",
    "someone": "person",
    "people": "person",
    "man": "person",
    "woman": "person",
    "guy": "person",
    "boy": "person",
    "girl": "person",
    "kid": "person",
    "bike": "bicycle",
    "motorbike": "motorcycle",
    "plane": "airplane",
    "kitty": "cat",
    "kitten": "cat",
    "puppy": "dog",
    "bag": "backpack",
    "rucksack": "backpack",
    "schoolbag": "backpack",
    "purse": "handbag",
    "luggage": "suitcase",
    "ball": "sports ball",
    "football": "sports ball",
    "soccer ball": "sports ball",
    "basketball": "sports ball",
    "water bottle": "bottle",
    "drink bottle": "bottle",
    "flask": "bottle",
    "mug": "cup",
    "coffee mug": "cup",
    "coffee cup": "cup",
    "tea cup": "cup",
    "glass": "cup",
    "sofa": "couch",
    "settee": "couch",
    "plant": "potted plant",
    "flower pot": "potted plant",
    "table": "dining table",
    "desk": "dining table",
    "television": "tv",
    "monitor": "tv",
    "screen": "tv",
    "computer": "laptop",
    "notebook": "laptop",
    "macbook": "laptop",
    "computer mouse": "mouse",
    "remote control": "remote",
    "tv remote": "remote",
    "controller": "remote",
    "phone": "cell phone",
    "mobile": "cell phone",
    "mobile phone": "cell phone",
    "smartphone": "cell phone",
    "iphone": "cell phone",
    "pixel": "cell phone",
    "fridge": "refrigerator",
    "teddy": "teddy bear",
    "stuffed bear": "teddy bear",
    "hair dryer": "hair drier",
}

_ARTICLE_PREFIX_RE = re.compile(r"^(?:the|a|an|my|our|your|this|that|some)\s+", re.I)


@dataclass(frozen=True)
class Detection:
    """One normalized object detection in [0..1] image coordinates."""

    label: str
    class_id: int
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def cx(self):
        return 0.5 * (self.x1 + self.x2)

    @property
    def cy(self):
        return 0.5 * (self.y1 + self.y2)

    @property
    def width(self):
        return max(0.0, self.x2 - self.x1)

    @property
    def height(self):
        return max(0.0, self.y2 - self.y1)

    @property
    def area(self):
        return self.width * self.height

    @property
    def side(self):
        if self.cx < 0.38:
            return "left"
        if self.cx > 0.62:
            return "right"
        return "center"

    @property
    def location_phrase(self):
        if self.side == "left":
            return "to my left"
        if self.side == "right":
            return "to my right"
        return "straight ahead"


def resolve_coco_label(query):
    """Map a spoken object name to a canonical COCO class, or None for VLM fallback."""
    if not query:
        return None
    text = re.sub(r"[^a-z0-9\s-]", " ", str(query).lower()).strip()
    text = re.sub(r"\s+", " ", text)
    for _ in range(3):
        stripped = _ARTICLE_PREFIX_RE.sub("", text).strip()
        if stripped == text:
            break
        text = stripped
    if not text:
        return None

    candidates = [text]
    if text.endswith("es") and len(text) > 3:
        candidates.append(text[:-2])
    if text.endswith("s") and len(text) > 2:
        candidates.append(text[:-1])

    for cand in candidates:
        if cand in _COCO_SET:
            return cand
        if cand in COCO_ALIASES:
            return COCO_ALIASES[cand]
    return None


def _box_iou(a, b):
    ix1 = max(a[0], b[0])
    iy1 = max(a[1], b[1])
    ix2 = min(a[2], b[2])
    iy2 = min(a[3], b[3])
    iw = max(0.0, ix2 - ix1)
    ih = max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    denom = area_a + area_b - inter
    return inter / denom if denom > 0.0 else 0.0


def nms_detections(detections, iou_threshold=DEFAULT_IOU_THRESHOLD, max_detections=20):
    """Class-aware greedy NMS over Detection objects."""
    if not detections:
        return []
    ordered = sorted(detections, key=lambda d: d.confidence, reverse=True)
    kept = []
    for det in ordered:
        det_box = (det.x1, det.y1, det.x2, det.y2)
        suppressed = False
        for prev in kept:
            if prev.class_id == det.class_id:
                prev_box = (prev.x1, prev.y1, prev.x2, prev.y2)
                if _box_iou(det_box, prev_box) >= iou_threshold:
                    suppressed = True
                    break
        if not suppressed:
            kept.append(det)
            if len(kept) >= max_detections:
                break
    return kept


def compute_approach_twist(
    detection,
    min_distance_cm=None,
    kp_angular=0.75,
    max_linear=0.55,
    max_angular=0.65,
    stop_distance_cm=35.0,
    stop_box_height=0.92,
    deadband=0.08,
    box_stop_max_distance_cm=55.0,
):
    """
    Compute continuous (linear, angular, arrived) Twist command for visual servoing.

    Polarity matches Phase A1 motor_controller.drive_twist (ROS REP-103):
      - linear > 0 moves forward
      - angular > 0 turns left (CCW), angular < 0 turns right (CW)
    """
    if detection is None:
        return 0.0, 0.0, False

    if min_distance_cm is not None and min_distance_cm > 0 and min_distance_cm <= stop_distance_cm:
        return 0.0, 0.0, True
    # On a low-mounted camera, a standing person ~70-80 cm away already fills >85%
    # of frame height; gate box-height arrival when sonar reports clearly farther.
    max_box_dist = max(float(stop_distance_cm) + 20.0, float(box_stop_max_distance_cm))
    sonar_allows_box_stop = (
        min_distance_cm is None
        or min_distance_cm <= 0
        or min_distance_cm <= max_box_dist
    )
    if detection.height >= stop_box_height and sonar_allows_box_stop:
        return 0.0, 0.0, True

    # Normalized horizontal error in [-1.0 (far left), +1.0 (far right)]
    # Positive x_err (target on right) -> negative angular (turn right/CW)
    x_err = (detection.cx - 0.5) * 2.0
    if abs(x_err) < deadband:
        angular = 0.0
    else:
        raw_ang = -float(kp_angular) * x_err
        angular = max(-float(max_angular), min(float(max_angular), raw_ang))

    # Slow down when target is off-center (pivot in place if |x_err| >= 0.75)
    align_factor = max(0.0, 1.0 - abs(x_err) / 0.75)

    # Slow down smoothly as target fills frame or approaches stop distance
    size_span = max(0.15, float(stop_box_height) - 0.25)
    size_factor = max(0.25, min(1.0, (float(stop_box_height) - detection.height) / size_span))

    dist_factor = 1.0
    if min_distance_cm is not None and min_distance_cm > 0:
        dist_factor = max(0.25, min(1.0, (float(min_distance_cm) - float(stop_distance_cm)) / 55.0))

    linear = float(max_linear) * align_factor * min(size_factor, dist_factor)
    return round(linear, 3), round(angular, 3), False


def check_resource_budget(
    max_temp_c=MAX_SOC_TEMP_C,
    min_mem_available_mib=MIN_MEM_AVAILABLE_MIB,
):
    """Verify Pi thermal and RAM budgets before/during fast CV loops."""
    temp_c = None
    mem_mib = None
    try:
        with open("/sys/class/thermal/thermal_zone0/temp", "r", encoding="utf-8") as handle:
            temp_c = int(handle.read().strip()) / 1000.0
    except OSError:
        temp_c = None
    try:
        with open("/proc/meminfo", "r", encoding="utf-8") as handle:
            for line in handle:
                if line.startswith("MemAvailable:"):
                    mem_mib = int(line.split()[1]) / 1024.0
                    break
    except OSError:
        mem_mib = None

    if temp_c is not None and temp_c >= float(max_temp_c):
        return False, f"SoC temperature too high ({temp_c:.1f}C >= {max_temp_c:.0f}C)"
    if mem_mib is not None and mem_mib < float(min_mem_available_mib):
        return False, f"Available RAM too low ({mem_mib:.0f} MiB < {min_mem_available_mib:.0f} MiB)"
    return True, "ok"


class FastDetector:
    """On-demand YOLO11n ONNX detector backed by onnxruntime."""

    def __init__(
        self,
        model_path=DEFAULT_MODEL_PATH,
        conf_threshold=DEFAULT_CONF_THRESHOLD,
        iou_threshold=DEFAULT_IOU_THRESHOLD,
        num_threads=4,
        idle_unload_s=DEFAULT_IDLE_UNLOAD_S,
    ):
        self.model_path = str(model_path or DEFAULT_MODEL_PATH)
        self.conf_threshold = float(conf_threshold)
        self.iou_threshold = float(iou_threshold)
        self.num_threads = max(1, int(num_threads))
        self.idle_unload_s = max(5.0, float(idle_unload_s))

        self._lock = threading.Lock()
        self._session = None
        self._input_name = None
        self._input_w = DEFAULT_INPUT_SIZE
        self._input_h = DEFAULT_INPUT_SIZE
        self._last_used = 0.0
        self._last_error = ""

    def is_available(self):
        if not os.path.isfile(self.model_path):
            return False
        try:
            import numpy as np  # noqa: F401
            import onnxruntime as ort  # noqa: F401
            return hasattr(np, "frombuffer") and hasattr(ort, "InferenceSession")
        except Exception:
            return False

    @property
    def is_loaded(self):
        with self._lock:
            return self._session is not None

    @property
    def last_error(self):
        return self._last_error

    def _ensure_loaded_locked(self):
        if self._session is not None:
            return True
        if not os.path.isfile(self.model_path):
            self._last_error = f"model_not_found:{self.model_path}"
            return False
        try:
            import onnxruntime as ort

            so = ort.SessionOptions()
            so.intra_op_num_threads = self.num_threads
            so.inter_op_num_threads = 1
            so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
            sess = ort.InferenceSession(
                self.model_path,
                sess_options=so,
                providers=["CPUExecutionProvider"],
            )
            inp = sess.get_inputs()[0]
            shape = inp.shape
            self._input_name = inp.name
            self._input_h = int(shape[2]) if len(shape) > 2 and isinstance(shape[2], int) else DEFAULT_INPUT_SIZE
            self._input_w = int(shape[3]) if len(shape) > 3 and isinstance(shape[3], int) else DEFAULT_INPUT_SIZE
            self._session = sess
            self._last_error = ""
            return True
        except Exception as exc:
            self._last_error = f"{type(exc).__name__}: {exc}"
            self._session = None
            return False

    def unload(self):
        """Release the ONNX session so idle RAM returns to baseline."""
        with self._lock:
            if self._session is not None:
                self._session = None
                self._input_name = None
                gc.collect()

    def unload_if_idle(self):
        with self._lock:
            if self._session is not None and (time.monotonic() - self._last_used) >= self.idle_unload_s:
                self._session = None
                self._input_name = None
                gc.collect()

    def _preprocess_rgb24(self, rgb_bytes, width, height):
        import numpy as np

        tw, th = self._input_w, self._input_h
        raw = np.frombuffer(rgb_bytes, dtype=np.uint8).reshape((height, width, 3))

        # Fast zero-resize path for native 320x240 camera_hub lores into 320x320 input
        if width == tw and height <= th:
            scale = 1.0
            pad_x = 0
            pad_y = (th - height) // 2
            canvas = np.full((th, tw, 3), 114, dtype=np.uint8)
            canvas[pad_y:pad_y + height, 0:width, :] = raw
        else:
            from PIL import Image

            scale = min(tw / float(width), th / float(height))
            nw = max(1, int(round(width * scale)))
            nh = max(1, int(round(height * scale)))
            pad_x = (tw - nw) // 2
            pad_y = (th - nh) // 2
            img = Image.fromarray(raw, mode="RGB").resize((nw, nh), getattr(Image, "Resampling", Image).BILINEAR)
            canvas = np.full((th, tw, 3), 114, dtype=np.uint8)
            canvas[pad_y:pad_y + nh, pad_x:pad_x + nw, :] = np.asarray(img, dtype=np.uint8)

        tensor = np.transpose(canvas.astype(np.float32) * (1.0 / 255.0), (2, 0, 1))[None, ...]
        return np.ascontiguousarray(tensor), scale, pad_x, pad_y

    def _decode_yolo11_output(
        self,
        raw_out,
        orig_w,
        orig_h,
        scale,
        pad_x,
        pad_y,
        conf_threshold,
        target_classes=None,
    ):
        import numpy as np

        # YOLO11 ONNX output shape: (1, 84, N) -> transpose to (N, 84)
        pred = raw_out[0]
        if pred.ndim == 2 and pred.shape[0] in (84, len(COCO_CLASSES) + 4):
            pred = pred.T
        if pred.ndim != 2 or pred.shape[1] < 5:
            return []

        boxes_xywh = pred[:, :4]
        scores = pred[:, 4:]
        class_ids = np.argmax(scores, axis=1)
        confs = scores[np.arange(scores.shape[0]), class_ids]

        mask = confs >= conf_threshold
        if not np.any(mask):
            return []

        boxes_xywh = boxes_xywh[mask]
        class_ids = class_ids[mask]
        confs = confs[mask]

        allowed_ids = None
        if target_classes:
            allowed_ids = {
                idx for idx, name in enumerate(COCO_CLASSES)
                if name in target_classes
            }

        detections = []
        inv_scale = 1.0 / max(scale, 1e-6)
        inv_w = 1.0 / float(orig_w)
        inv_h = 1.0 / float(orig_h)

        for box, cid, conf in zip(boxes_xywh, class_ids, confs):
            cid_int = int(cid)
            if cid_int < 0 or cid_int >= len(COCO_CLASSES):
                continue
            if allowed_ids is not None and cid_int not in allowed_ids:
                continue
            cx, cy, bw, bh = float(box[0]), float(box[1]), float(box[2]), float(box[3])
            x1 = ((cx - 0.5 * bw) - pad_x) * inv_scale * inv_w
            y1 = ((cy - 0.5 * bh) - pad_y) * inv_scale * inv_h
            x2 = ((cx + 0.5 * bw) - pad_x) * inv_scale * inv_w
            y2 = ((cy + 0.5 * bh) - pad_y) * inv_scale * inv_h
            x1 = max(0.0, min(1.0, x1))
            y1 = max(0.0, min(1.0, y1))
            x2 = max(0.0, min(1.0, x2))
            y2 = max(0.0, min(1.0, y2))
            if x2 <= x1 or y2 <= y1:
                continue
            detections.append(
                Detection(
                    label=COCO_CLASSES[cid_int],
                    class_id=cid_int,
                    confidence=round(float(conf), 3),
                    x1=round(x1, 4),
                    y1=round(y1, 4),
                    x2=round(x2, 4),
                    y2=round(y2, 4),
                )
            )
        return nms_detections(detections, iou_threshold=self.iou_threshold)

    def detect_rgb24(self, rgb_bytes, width, height, conf_threshold=None, target_classes=None):
        """Run YOLO11n inference on raw RGB24 bytes; returns list[Detection]."""
        if not rgb_bytes or width <= 0 or height <= 0:
            return []
        thresh = self.conf_threshold if conf_threshold is None else float(conf_threshold)
        with self._lock:
            if not self._ensure_loaded_locked():
                return []
            self._last_used = time.monotonic()
            tensor, scale, pad_x, pad_y = self._preprocess_rgb24(rgb_bytes, int(width), int(height))
            outputs = self._session.run(None, {self._input_name: tensor})
        return self._decode_yolo11_output(
            outputs[0],
            orig_w=int(width),
            orig_h=int(height),
            scale=scale,
            pad_x=pad_x,
            pad_y=pad_y,
            conf_threshold=thresh,
            target_classes=target_classes,
        )


def select_primary_target(detections, label):
    """Pick the strongest target detection (prefers larger & higher-confidence match)."""
    matches = [d for d in (detections or []) if d.label == label]
    if not matches:
        return None
    return max(matches, key=lambda d: (d.area * d.confidence, d.confidence))
