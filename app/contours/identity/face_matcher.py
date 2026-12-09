"""Face matcher + Stage 1 Landmark Geometry Gate + tracking + PAD sample extraction."""
from __future__ import annotations

import base64
import math
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.config import settings

MIN_SHORT_SIDE = 480
FACE_PRESENCE_FAIL = 0.50
FACE_PRESENCE_WARN = 0.70
MULTIPLE_FACES_RATE_WARN = 0.50
MULTIPLE_FACES_RATE_FAIL = 0.70
LOST_TRACK_RATE_FAIL = 0.30
BLUR_THRESHOLD = 60.0
HEAD_POSE_YAW_MAX = 25.0
HEAD_POSE_PITCH_MAX = 20.0
HEAD_POSE_ROLL_MAX = 15.0
LIGHTING_BRIGHTNESS_MIN = 40.0
LIGHTING_BRIGHTNESS_MAX = 220.0
OCCLUSION_MAX = 0.15
SAMPLE_EVERY_N = 10
MAX_SAMPLED_FRAMES = 120
IOU_TRACK_THRESHOLD = 0.30

# Stage 1 (глаза, нос, рот, IPD, пропорции)
IPD_MIN_PASS = 32.0
IPD_MIN_FAIL = 18.0
LANDMARK_GEOMETRY_WARN = 0.60
LANDMARK_GEOMETRY_FAIL = 0.25


@dataclass
class QualityCheck:
    name: str
    value: float | None
    threshold: float | None
    unit: str
    status: str
    calibration_ref: str = "identity_v1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "threshold": self.threshold,
            "unit": self.unit,
            "status": self.status,
            "calibration_ref": self.calibration_ref,
        }


@dataclass
class VideoAnalysis:
    video_path: str
    total_frames: int
    sampled_frames: int
    faces_detected: int
    multiple_faces_frames: int = 0
    lost_track_frames: int = 0
    no_face_frames: int = 0
    quality_checks: list[QualityCheck] = field(default_factory=list)
    embedding: list[float] | None = None
    overall_quality: str = "not_evaluable"
    reason_codes: list[str] = field(default_factory=list)
    best_preview_b64: str | None = None
    frame_face_candidates: list[list[list[float]]] = field(default_factory=list)
    pad_samples: list[dict[str, Any]] = field(default_factory=list)
    fps: float = 25.0
    geom_signatures: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "video_path": self.video_path,
            "total_frames": self.total_frames,
            "sampled_frames": self.sampled_frames,
            "faces_detected": self.faces_detected,
            "multiple_faces_frames": self.multiple_faces_frames,
            "lost_track_frames": self.lost_track_frames,
            "no_face_frames": self.no_face_frames,
            "quality_checks": [c.to_dict() for c in self.quality_checks],
            "overall_quality": self.overall_quality,
            "reason_codes": self.reason_codes,
            "has_embedding": self.embedding is not None,
        }


def _iou(a: tuple, b: tuple) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return float(inter / union) if union > 0 else 0.0


def _norm_vec(face) -> np.ndarray | None:
    vec = getattr(face, "normed_embedding", None)
    if vec is None:
        vec = getattr(face, "embedding", None)
    if vec is None:
        return None
    arr = np.asarray(vec, dtype=np.float32)
    n = float(np.linalg.norm(arr))
    return (arr / n) if n > 0 else None


def _head_pose_from_landmarks(face) -> tuple[float | None, float | None, float | None]:
    try:
        kps = getattr(face, "kps", None)
        if kps is None or len(kps) < 5:
            return None, None, None
        left_eye, right_eye, nose = kps[0], kps[1], kps[2]
        eye_center_x = (left_eye[0] + right_eye[0]) / 2
        eye_center_y = (left_eye[1] + right_eye[1]) / 2
        eye_dist = abs(right_eye[0] - left_eye[0]) + 1e-6
        yaw = (nose[0] - eye_center_x) / eye_dist * 45.0
        pitch = (nose[1] - eye_center_y) / eye_dist * 30.0
        roll = math.degrees(math.atan2(right_eye[1] - left_eye[1], right_eye[0] - left_eye[0]))
        return float(yaw), float(pitch), float(roll)
    except Exception:
        return None, None, None


def _patch_std(gray: np.ndarray, cx: float, cy: float, r: int) -> tuple[float, float]:
    h, w = gray.shape[:2]
    x1, x2 = max(0, int(cx) - r), min(w, int(cx) + r + 1)
    y1, y2 = max(0, int(cy) - r), min(h, int(cy) + r + 1)
    if x2 <= x1 or y2 <= y1:
        return 0.0, 0.0
    patch = gray[y1:y2, x1:x2]
    return float(patch.mean()), float(patch.std())




GEOMETRY_MATCH_PASS = 0.576
GEOMETRY_MATCH_WARN = 0.570


def _part_signed_grad(gray_roi: np.ndarray, size: tuple[int, int]) -> np.ndarray | None:
    if gray_roi is None or gray_roi.size < 16:
        return None
    g = cv2.GaussianBlur(gray_roi.astype(np.float32), (5, 5), 1.4)
    g = (g - float(g.mean())) / (float(g.std()) + 1e-5)
    gx = cv2.resize(cv2.Sobel(g, cv2.CV_32F, 1, 0, ksize=3), size, interpolation=cv2.INTER_AREA).ravel()
    gy = cv2.resize(cv2.Sobel(g, cv2.CV_32F, 0, 1, ksize=3), size, interpolation=cv2.INTER_AREA).ravel()
    v = np.concatenate([gx, gy]).astype(np.float32)
    n = float(np.linalg.norm(v))
    return (v / (n + 1e-6)) if n > 0 else None


def extract_geometry_signature(
    face,
    bgr_img: np.ndarray | None = None,
    aligned_gray: np.ndarray | None = None,
) -> dict[str, Any] | None:
    """Извлекает 3D/2D геометрию и локальные градиентные признаки глаз, носа и рта."""
    lmk106 = getattr(face, "landmark_2d_106", None)
    lmk3d = getattr(face, "landmark_3d_68", None)
    kps = getattr(face, "kps", None)
    if kps is None or len(kps) < 5:
        return None
    kps_arr = np.asarray(kps, dtype=np.float32)
    le, re = kps_arr[0], kps_arr[1]
    eye_vec = re - le
    ipd = float(np.linalg.norm(eye_vec))
    if ipd < 12.0:
        return None
    yaw, pitch, _ = _head_pose_from_landmarks(face)

    pts3 = None
    if lmk3d is not None and len(lmk3d) >= 68:
        arr3 = np.asarray(lmk3d, dtype=np.float32)
        arr3 = arr3 - arr3.mean(axis=0, keepdims=True)
        n3 = float(np.sqrt(np.mean(np.sum(arr3 ** 2, axis=1))))
        if n3 > 0:
            pts3 = arr3 / n3

    pts2n = None
    feats = None
    if lmk106 is not None and len(lmk106) >= 106:
        pts2 = np.asarray(lmk106, dtype=np.float32)
        ang = -math.atan2(float(eye_vec[1]), float(eye_vec[0]))
        R = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]], dtype=np.float32)
        pts2n = ((pts2 - (le + re) * 0.5) @ R.T) / ipd
        d = lambda a, b: float(np.linalg.norm(pts2n[a] - pts2n[b]))
        feats = np.array([
            d(35, 39), d(89, 93), d(39, 89),
            d(72, 86), d(83, 85),
            d(52, 61), d(86, 62), d(86, 0),
            d(1, 17), d(9, 25),
        ], dtype=np.float32)
    else:
        ang = -math.atan2(float(eye_vec[1]), float(eye_vec[0]))
        R = np.array([[math.cos(ang), -math.sin(ang)], [math.sin(ang), math.cos(ang)]], dtype=np.float32)
        k2n = ((kps_arr - (le + re) * 0.5) @ R.T) / ipd
        nose_mid_y = float(k2n[2][1])
        mouth_w = float(np.linalg.norm(k2n[4] - k2n[3]))
        mouth_y = float((k2n[3][1] + k2n[4][1]) * 0.5)
        feats = np.array([
            nose_mid_y,
            mouth_y - nose_mid_y,
            mouth_w,
            float(k2n[2][0]),
        ], dtype=np.float32)

    if aligned_gray is None and bgr_img is not None:
        try:
            ac = _norm_crop_112(bgr_img, kps_arr)
            if ac is not None:
                aligned_gray = cv2.cvtColor(ac, cv2.COLOR_BGR2GRAY)
        except Exception:
            aligned_gray = None

    part_sg = None
    if aligned_gray is not None and aligned_gray.size > 0:
        ag = aligned_gray if aligned_gray.shape[:2] == (112, 112) else cv2.resize(aligned_gray, (112, 112))
        e_sg = _part_signed_grad(ag[18:56, 14:98], (14, 8))
        n_sg = _part_signed_grad(ag[40:78, 32:80], (10, 10))
        m_sg = _part_signed_grad(ag[72:102, 24:88], (12, 8))
        if e_sg is not None and n_sg is not None and m_sg is not None:
            part_sg = {"eyes": e_sg, "nose": n_sg, "mouth": m_sg}

    return {
        "pts2": pts2n,
        "pts3": pts3,
        "feats": feats,
        "part_sg": part_sg,
        "yaw": float(yaw or 0.0),
        "pitch": float(pitch or 0.0),
    }


def _kabsch_3d_rms(A: np.ndarray, B: np.ndarray) -> float:
    H = A.T @ B
    U, _, Vt = np.linalg.svd(H)
    R = Vt.T @ U.T
    if np.linalg.det(R) < 0:
        Vt[-1, :] *= -1
        R = Vt.T @ U.T
    aligned = A @ R.T
    return float(np.sqrt(np.mean(np.sum((aligned - B) ** 2, axis=1))))

def evaluate_stage1_geometry(face, gray: np.ndarray | None = None) -> dict[str, Any]:
    """Этап 1: проверка ключевых точек (глаза, нос, рот), IPD и геометрии лица."""
    kps = getattr(face, "kps", None)
    bbox = getattr(face, "bbox", None)
    if kps is None or bbox is None or len(kps) < 5:
        return {
            "landmarks_valid": False,
            "parts_visible": False,
            "stage1_pass": False,
            "stage1_strict": False,
            "ipd_px": None,
            "yaw": None,
            "pitch": None,
            "roll": None,
            "occlusion": 1.0,
        }

    kps_arr = np.asarray(kps, dtype=np.float32)
    if kps_arr.shape != (5, 2) or not np.all(np.isfinite(kps_arr)):
        return {
            "landmarks_valid": False,
            "parts_visible": False,
            "stage1_pass": False,
            "stage1_strict": False,
            "ipd_px": None,
            "yaw": None,
            "pitch": None,
            "roll": None,
            "occlusion": 1.0,
        }

    le, re, nose, ml, mr = kps_arr
    x1, y1, x2, y2 = [float(v) for v in bbox]
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)

    ipd_px = float(math.hypot(float(re[0] - le[0]), float(re[1] - le[1])))
    mouth_w = float(math.hypot(float(mr[0] - ml[0]), float(mr[1] - ml[1])))
    eye_mid_y = float((le[1] + re[1]) * 0.5)
    mouth_mid_y = float((ml[1] + mr[1]) * 0.5)
    eye_to_mouth_y = mouth_mid_y - eye_mid_y

    # Точки должны быть внутри bbox (с небольшим допуском на поворот) и анатомически упорядочены
    mx, my = 0.18 * bw, 0.18 * bh
    in_box = bool(
        np.all(kps_arr[:, 0] >= x1 - mx)
        and np.all(kps_arr[:, 0] <= x2 + mx)
        and np.all(kps_arr[:, 1] >= y1 - my)
        and np.all(kps_arr[:, 1] <= y2 + my)
    )
    order_ok = bool(
        le[0] < re[0]
        and ml[0] < mr[0]
        and eye_to_mouth_y > 0.30 * max(ipd_px, 1.0)
        and eye_mid_y < nose[1] < mouth_mid_y
    )
    nose_vert = (float(nose[1]) - eye_mid_y) / max(eye_to_mouth_y, 1e-6)
    mouth_ratio = mouth_w / max(ipd_px, 1e-6)
    proportions_ok = bool(
        ipd_px >= IPD_MIN_FAIL
        and 0.18 <= nose_vert <= 0.85
        and 0.35 <= mouth_ratio <= 1.55
    )
    landmarks_valid = bool(in_box and order_ok and proportions_ok)

    parts_visible = True
    occ = 0.0 if 0.60 <= (bw / bh) <= 0.95 else min(0.25, abs((bw / bh) - 0.775))
    if gray is not None and ipd_px >= IPD_MIN_FAIL:
        r_eye = max(3, int(0.16 * ipd_px))
        r_mouth = max(4, int(0.20 * ipd_px))
        _, std_le = _patch_std(gray, float(le[0]), float(le[1]), r_eye)
        _, std_re = _patch_std(gray, float(re[0]), float(re[1]), r_eye)
        _, std_n = _patch_std(gray, float(nose[0]), float(nose[1]), r_eye)
        _, std_m = _patch_std(gray, float((ml[0] + mr[0]) * 0.5), mouth_mid_y, r_mouth)
        low_contrast_zones = sum(1 for s in (std_le, std_re, std_n, std_m) if s < 2.2)
        if low_contrast_zones >= 2:
            parts_visible = False
            occ = max(occ, min(1.0, low_contrast_zones / 4.0))

    yaw, pitch, roll = _head_pose_from_landmarks(face)
    pose_ok = bool(
        yaw is not None
        and pitch is not None
        and roll is not None
        and abs(yaw) <= HEAD_POSE_YAW_MAX
        and abs(pitch) <= HEAD_POSE_PITCH_MAX
        and abs(roll) <= HEAD_POSE_ROLL_MAX
    )

    stage1_pass = bool(landmarks_valid and parts_visible and ipd_px >= IPD_MIN_PASS)
    stage1_strict = bool(stage1_pass and pose_ok)
    return {
        "landmarks_valid": landmarks_valid,
        "parts_visible": parts_visible,
        "stage1_pass": stage1_pass,
        "stage1_strict": stage1_strict,
        "ipd_px": ipd_px,
        "yaw": yaw,
        "pitch": pitch,
        "roll": roll,
        "occlusion": occ,
    }


def _lighting_score(frame: np.ndarray) -> float | None:
    try:
        return float(cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).mean())
    except Exception:
        return None


def _encode_face_preview(frame: np.ndarray, face) -> str | None:
    vis = frame.copy()
    x1, y1, x2, y2 = [int(v) for v in face.bbox]
    cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 200, 255), 3)
    kps = getattr(face, "kps", None)
    if kps is not None:
        for kp in kps:
            cv2.circle(vis, (int(kp[0]), int(kp[1])), 5, (0, 255, 128), -1)
    ok, buf = cv2.imencode(".jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 85])
    return base64.b64encode(buf.tobytes()).decode("ascii") if ok else None


def _extract_pad_sample(
    frame: np.ndarray,
    gray: np.ndarray,
    face,
    geom: dict[str, Any],
    frame_idx: int,
    fps: float,
) -> dict[str, Any] | None:
    kps = getattr(face, "kps", None)
    if kps is None or len(kps) < 5 or geom.get("ipd_px") is None:
        return None
    h, w = frame.shape[:2]
    x1, y1, x2, y2 = [float(v) for v in face.bbox]
    bw, bh = max(8.0, x2 - x1), max(8.0, y2 - y1)

    # 1. Кроп лица 128x128 для частотного анализа экрана/текстуры
    fx1, fy1 = max(0, int(x1)), max(0, int(y1))
    fx2, fy2 = min(w, int(x2)), min(h, int(y2))
    if fx2 <= fx1 + 8 or fy2 <= fy1 + 8:
        return None
    face_crop = cv2.resize(frame[fy1:fy2, fx1:fx2], (128, 128), interpolation=cv2.INTER_AREA)

    # 2. Расширенный контекстный кроп 160x160 (для поиска рамок телефона/листа вокруг лица)
    cx, cy = (x1 + x2) * 0.5, (y1 + y2) * 0.5
    ew, eh = bw * 1.85, bh * 1.85
    cx1, cy1 = max(0, int(cx - ew * 0.5)), max(0, int(cy - eh * 0.5))
    cx2, cy2 = min(w, int(cx + ew * 0.5)), min(h, int(cy + eh * 0.5))
    ctx_crop = cv2.resize(frame[cy1:cy2, cx1:cx2], (160, 160), interpolation=cv2.INTER_AREA)

    # Координаты лица внутри ctx_crop (для маскирования самого лица при поиске рамок)
    scale_x = 160.0 / max(1, cx2 - cx1)
    scale_y = 160.0 / max(1, cy2 - cy1)
    inner_box_in_ctx = [
        int(max(0, (x1 - cx1) * scale_x)),
        int(max(0, (y1 - cy1) * scale_y)),
        int(min(160, (x2 - cx1) * scale_x)),
        int(min(160, (y2 - cy1) * scale_y)),
    ]

    # Яркость глаз, нормализованная по щекам (устойчиво к изменению освещения комнаты)
    kps_arr = np.asarray(kps, dtype=np.float32)
    ipd = float(geom["ipd_px"])
    r_eye = max(3, int(0.16 * ipd))
    le_mean, _ = _patch_std(gray, float(kps_arr[0][0]), float(kps_arr[0][1]), r_eye)
    re_mean, _ = _patch_std(gray, float(kps_arr[1][0]), float(kps_arr[1][1]), r_eye)
    cheek_y = float(kps_arr[2][1])
    lc_mean, _ = _patch_std(gray, float(kps_arr[0][0]), cheek_y, r_eye)
    rc_mean, _ = _patch_std(gray, float(kps_arr[1][0]), cheek_y, r_eye)
    cheek_avg = max(10.0, (lc_mean + rc_mean) * 0.5)
    eye_luma_ratio = ((le_mean + re_mean) * 0.5) / cheek_avg

    return {
        "frame_idx": frame_idx,
        "timestamp_s": frame_idx / max(fps, 1.0),
        "face_crop": face_crop,
        "ctx_crop": ctx_crop,
        "inner_box_in_ctx": inner_box_in_ctx,
        "kps": kps_arr,
        "ipd_px": ipd,
        "yaw": geom["yaw"],
        "pitch": geom["pitch"],
        "eye_luma_ratio": float(eye_luma_ratio),
    }



_ARCFACE_DST_112 = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ],
    dtype=np.float32,
)


def _norm_crop_112(bgr_img: np.ndarray, kps_arr: np.ndarray) -> np.ndarray | None:
    if bgr_img is None or kps_arr is None or len(kps_arr) < 5:
        return None
    src = np.asarray(kps_arr[:5], dtype=np.float32)
    M, _ = cv2.estimateAffinePartial2D(src, _ARCFACE_DST_112, method=cv2.LMEDS)
    if M is None:
        return None
    return cv2.warpAffine(bgr_img, M, (112, 112), borderValue=0.0)


@dataclass
class DetectedFace:
    bbox: np.ndarray
    kps: np.ndarray
    det_score: float
    normed_embedding: np.ndarray
    embedding: np.ndarray


class _OpenCVFaceAdapter:
    """Thread-safe обёртка над OpenCV YuNet (MIT) + SFace (Apache 2.0)."""

    def __init__(self, yunet_path: Path, sface_path: Path, det_size: tuple[int, int] = (640, 640)) -> None:
        self._lock = threading.Lock()
        self._detector = cv2.FaceDetectorYN.create(
            str(yunet_path),
            "",
            det_size,
            score_threshold=0.45,
            nms_threshold=0.30,
            top_k=5000,
        )
        self._recognizer = cv2.FaceRecognizerSF.create(str(sface_path), "")

    def get(self, frame: np.ndarray) -> list[DetectedFace]:
        if frame is None or frame.size == 0:
            return []
        h, w = frame.shape[:2]
        if h < 16 or w < 16:
            return []
        with self._lock:
            self._detector.setInputSize((w, h))
            _, raw_faces = self._detector.detect(frame)
            if raw_faces is None or len(raw_faces) == 0:
                return []
            results: list[DetectedFace] = []
            for row in raw_faces:
                x, y, bw, bh = float(row[0]), float(row[1]), float(row[2]), float(row[3])
                bbox = np.array([x, y, x + bw, y + bh], dtype=np.float32)
                kps = np.asarray(row[4:14], dtype=np.float32).reshape(5, 2)
                det_score = float(row[14])
                aligned = self._recognizer.alignCrop(frame, row)
                feat = self._recognizer.feature(aligned).ravel().astype(np.float32)
                norm = float(np.linalg.norm(feat))
                if norm > 0:
                    feat = feat / norm
                results.append(
                    DetectedFace(
                        bbox=bbox,
                        kps=kps,
                        det_score=det_score,
                        normed_embedding=feat,
                        embedding=feat,
                    )
                )
            return results


class FaceMatcher:
    def __init__(
        self,
        model_root: str | Path | None = None,
        model_name: str = "yunet_sface",
        providers: list[str] | None = None,
        det_size: tuple[int, int] = (640, 640),
    ) -> None:
        resolved_root = Path(model_root) if model_root is not None else settings.resolved_models_dir
        local_models = Path("models")

        def _find_model(filename: str) -> Path:
            for base in (resolved_root, local_models):
                cand = base / filename
                if cand.exists():
                    return cand
            raise FileNotFoundError(f"OpenCV model not found: {filename} in {resolved_root} or {local_models}")

        yunet_path = _find_model("face_detection_yunet_2023mar.onnx")
        sface_path = _find_model("face_recognition_sface_2021dec.onnx")
        self.model_name = model_name
        self._app = _OpenCVFaceAdapter(yunet_path=yunet_path, sface_path=sface_path, det_size=det_size)

    def detect_faces(self, frame: np.ndarray) -> list[DetectedFace]:
        return self._app.get(frame)

    def analyze_video(self, video_path: str | Path) -> VideoAnalysis:
        path = Path(video_path)
        cap = cv2.VideoCapture(str(path))
        if not cap.isOpened():
            return VideoAnalysis(
                video_path=str(path),
                total_frames=0, sampled_frames=0, faces_detected=0,
                overall_quality="not_evaluable",
                reason_codes=["media_invalid"],
            )

        total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        width = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 25.0)
        if fps <= 0 or not math.isfinite(fps):
            fps = 25.0
        step = max(SAMPLE_EVERY_N, total_frames // MAX_SAMPLED_FRAMES) if total_frames > 0 else SAMPLE_EVERY_N

        sampled = 0
        faces_found = 0
        multiple_faces_frames = 0
        lost_track_frames = 0
        no_face_frames = 0

        scored_embeddings: list[tuple[float, float, bool, np.ndarray]] = []
        frame_face_candidates: list[list[list[float]]] = []
        blurs: list[float] = []
        poses: list[tuple[float, float, float]] = []
        lightings: list[float] = []
        occlusions: list[float] = []
        ipds: list[float] = []
        geometry_ok_count = 0
        pad_samples_raw: list[dict[str, Any]] = []
        geom_signatures: list[dict[str, Any]] = []

        main_bbox: tuple | None = None
        best_q = -1.0
        best_frame: np.ndarray | None = None
        best_face = None

        frame_idx = 0
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if frame_idx % step == 0:
                sampled += 1
                faces = self._app.get(frame)
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if faces else None

                chosen = None
                if len(faces) == 0:
                    no_face_frames += 1
                    lost_track_frames += 1
                elif len(faces) > 1:
                    multiple_faces_frames += 1
                    chosen = self._pick_main_face(faces, main_bbox)
                    main_bbox = tuple(chosen.bbox)
                    faces_found += 1
                else:
                    chosen = faces[0]
                    bbox = tuple(chosen.bbox)
                    if main_bbox is not None and _iou(main_bbox, bbox) < IOU_TRACK_THRESHOLD:
                        lost_track_frames += 1
                    main_bbox = bbox
                    faces_found += 1

                if faces:
                    s1_strict_vecs: list[list[float]] = []
                    s1_pass_vecs: list[list[float]] = []
                    hc_vecs: list[list[float]] = []
                    all_vecs: list[list[float]] = []
                    for f in faces:
                        v = _norm_vec(f)
                        if v is None:
                            continue
                        ds = float(getattr(f, "det_score", 0.7) or 0.7)
                        g = evaluate_stage1_geometry(f, gray)
                        vl = v.tolist()
                        all_vecs.append(vl)
                        if ds >= 0.65:
                            hc_vecs.append(vl)
                        if g["stage1_pass"] and ds >= 0.60:
                            s1_pass_vecs.append(vl)
                        if g["stage1_strict"] and ds >= 0.65:
                            s1_strict_vecs.append(vl)

                    chosen_list = s1_strict_vecs or s1_pass_vecs or hc_vecs or all_vecs
                    if chosen_list:
                        frame_face_candidates.append(chosen_list)

                if chosen is not None and gray is not None:
                    frame_blur = float(cv2.Laplacian(gray, cv2.CV_64F).var())
                    blurs.append(frame_blur)

                    bx1, by1, bx2, by2 = [max(0, int(v)) for v in chosen.bbox]
                    roi = gray[min(by1, height):min(by2, height), min(bx1, width):min(bx2, width)]
                    face_blur = float(cv2.Laplacian(roi, cv2.CV_64F).var()) if roi.size > 0 else frame_blur

                    geom = evaluate_stage1_geometry(chosen, gray)
                    if geom["ipd_px"] is not None:
                        ipds.append(float(geom["ipd_px"]))
                    if geom["landmarks_valid"] and geom["parts_visible"]:
                        geometry_ok_count += 1
                        gsig = extract_geometry_signature(chosen, bgr_img=frame)
                        if gsig is not None:
                            geom_signatures.append(gsig)
                    if geom["yaw"] is not None:
                        poses.append((geom["yaw"], geom["pitch"], geom["roll"]))
                    occlusions.append(float(geom["occlusion"]))

                    light = _lighting_score(frame)
                    if light is not None:
                        lightings.append(light)

                    if len(pad_samples_raw) < 40:
                        ps = _extract_pad_sample(frame, gray, chosen, geom, frame_idx, fps)
                        if ps is not None:
                            pad_samples_raw.append(ps)
                    elif len(pad_samples_raw) >= 40 and (frame_idx % (step * 2) == 0):
                        # Разрежаем при очень длинных видео, сохраняя покрытие до конца ролика
                        ps = _extract_pad_sample(frame, gray, chosen, geom, frame_idx, fps)
                        if ps is not None:
                            pad_samples_raw.append(ps)

                    emb = _norm_vec(chosen)
                    if emb is not None:
                        det_score = float(getattr(chosen, "det_score", 0.7) or 0.7)
                        area = max(1.0, float((bx2 - bx1) * (by2 - by1)))
                        pose_w = 1.0
                        if geom["yaw"] is not None and geom["pitch"] is not None:
                            pose_w = max(0.15, 1.0 - (abs(geom["yaw"]) / 45.0 + abs(geom["pitch"]) / 35.0) * 0.5)
                        s1_bonus = 1.5 if geom["stage1_strict"] else (1.1 if geom["stage1_pass"] else 0.4)
                        q_weight = (
                            (det_score ** 2)
                            * pose_w
                            * s1_bonus
                            * min(2.0, math.sqrt(area) / 100.0)
                            * min(2.0, max(0.2, face_blur / 60.0))
                        )
                        scored_embeddings.append((q_weight, det_score, geom["stage1_pass"], emb))
                        if q_weight > best_q:
                            best_q = q_weight
                            best_frame = frame.copy()
                            best_face = chosen

            frame_idx += 1

        cap.release()

        if len(pad_samples_raw) > 24:
            idxs = np.linspace(0, len(pad_samples_raw) - 1, 24, dtype=int)
            pad_samples = [pad_samples_raw[int(i)] for i in idxs]
        else:
            pad_samples = pad_samples_raw

        checks: list[QualityCheck] = []
        reason_codes: list[str] = []

        short_side = min(width, height)
        res_ok = short_side >= MIN_SHORT_SIDE
        checks.append(QualityCheck(
            name="resolution", value=float(short_side),
            threshold=float(MIN_SHORT_SIDE), unit="px_short_side",
            status="pass" if res_ok else "warning",
        ))
        if not res_ok:
            reason_codes.append("low_resolution")

        if sampled > 0:
            presence = faces_found / sampled
            if presence >= FACE_PRESENCE_WARN:
                st = "pass"
            elif presence >= FACE_PRESENCE_FAIL:
                st = "warning"
                reason_codes.append("borderline_face_presence")
            else:
                st = "fail"
                reason_codes.append("quality_low")
            checks.append(QualityCheck(
                name="face_presence", value=round(presence, 4),
                threshold=FACE_PRESENCE_WARN, unit="ratio", status=st,
            ))
        else:
            checks.append(QualityCheck(
                name="face_presence", value=None,
                threshold=FACE_PRESENCE_WARN, unit="ratio", status="not_evaluable",
            ))
            reason_codes.append("no_face")

        # Stage 1 checks: IPD + геометрия глаза/нос/рот
        if ipds:
            ipd_med = float(np.median(ipds))
            ipd_status = "pass" if ipd_med >= IPD_MIN_PASS else ("warning" if ipd_med >= IPD_MIN_FAIL else "fail")
            checks.append(QualityCheck(
                name="interpupillary_distance", value=round(ipd_med, 1),
                threshold=IPD_MIN_PASS, unit="px", status=ipd_status,
            ))
            if ipd_status != "pass":
                reason_codes.append("ipd_too_small")
        else:
            checks.append(QualityCheck(
                name="interpupillary_distance", value=None,
                threshold=IPD_MIN_PASS, unit="px", status="not_evaluable",
            ))

        if faces_found > 0:
            geom_ratio = geometry_ok_count / faces_found
            if geom_ratio >= LANDMARK_GEOMETRY_WARN:
                gst = "pass"
            elif geom_ratio >= LANDMARK_GEOMETRY_FAIL:
                gst = "warning"
                reason_codes.append("landmark_geometry_borderline")
            else:
                gst = "fail"
                reason_codes.append("landmark_geometry_failed")
            checks.append(QualityCheck(
                name="landmark_geometry", value=round(geom_ratio, 4),
                threshold=LANDMARK_GEOMETRY_WARN, unit="ratio", status=gst,
            ))
        else:
            checks.append(QualityCheck(
                name="landmark_geometry", value=None,
                threshold=LANDMARK_GEOMETRY_WARN, unit="ratio", status="not_evaluable",
            ))

        if sampled > 0:
            mf_rate = multiple_faces_frames / sampled
            if mf_rate <= MULTIPLE_FACES_RATE_WARN:
                mf_status = "pass"
            elif mf_rate <= MULTIPLE_FACES_RATE_FAIL:
                mf_status = "warning"
                reason_codes.append("multiple_faces")
            else:
                mf_status = "fail"
                reason_codes.append("multiple_faces")
            checks.append(QualityCheck(
                name="multiple_faces", value=round(mf_rate, 4),
                threshold=MULTIPLE_FACES_RATE_WARN, unit="rate", status=mf_status,
            ))

        if sampled > 0:
            lt_rate = lost_track_frames / sampled
            checks.append(QualityCheck(
                name="lost_track", value=round(lt_rate, 4),
                threshold=LOST_TRACK_RATE_FAIL, unit="rate",
                status="pass" if lt_rate <= LOST_TRACK_RATE_FAIL else "warning",
            ))
            if lt_rate > LOST_TRACK_RATE_FAIL:
                reason_codes.append("lost_track")

        if blurs:
            median_blur = float(np.median(blurs))
            blur_ok = median_blur >= BLUR_THRESHOLD
            checks.append(QualityCheck(
                name="blur", value=round(median_blur, 2),
                threshold=BLUR_THRESHOLD, unit="laplacian_var",
                status="pass" if blur_ok else "warning",
            ))
            if not blur_ok:
                reason_codes.append("high_blur")
        else:
            checks.append(QualityCheck(
                name="blur", value=None, threshold=BLUR_THRESHOLD,
                unit="laplacian_var", status="not_evaluable",
            ))

        if poses:
            yaw_med = float(np.median([p[0] for p in poses]))
            pitch_med = float(np.median([p[1] for p in poses]))
            roll_med = float(np.median([p[2] for p in poses]))
            pose_ok = (abs(yaw_med) <= HEAD_POSE_YAW_MAX
                       and abs(pitch_med) <= HEAD_POSE_PITCH_MAX
                       and abs(roll_med) <= HEAD_POSE_ROLL_MAX)
            checks.append(QualityCheck(
                name="head_pose",
                value=round(max(abs(yaw_med), abs(pitch_med), abs(roll_med)), 2),
                threshold=HEAD_POSE_YAW_MAX, unit="degrees",
                status="pass" if pose_ok else "warning",
            ))
            if not pose_ok:
                reason_codes.append("head_pose_out_of_range")
        else:
            checks.append(QualityCheck(
                name="head_pose", value=None, threshold=HEAD_POSE_YAW_MAX,
                unit="degrees", status="not_evaluable",
            ))

        if lightings:
            brightness = float(np.median(lightings))
            light_ok = LIGHTING_BRIGHTNESS_MIN <= brightness <= LIGHTING_BRIGHTNESS_MAX
            checks.append(QualityCheck(
                name="lighting", value=round(brightness, 1),
                threshold=LIGHTING_BRIGHTNESS_MIN, unit="brightness_0_255",
                status="pass" if light_ok else "warning",
            ))
            if not light_ok:
                reason_codes.append("lighting_poor")
        else:
            checks.append(QualityCheck(
                name="lighting", value=None, threshold=LIGHTING_BRIGHTNESS_MIN,
                unit="brightness_0_255", status="not_evaluable",
            ))

        if occlusions:
            occ_med = float(np.median(occlusions))
            occ_ok = occ_med <= OCCLUSION_MAX
            checks.append(QualityCheck(
                name="occlusion", value=round(occ_med, 4),
                threshold=OCCLUSION_MAX, unit="ratio",
                status="pass" if occ_ok else "warning",
            ))
            if not occ_ok:
                reason_codes.append("occlusion_high")
        else:
            checks.append(QualityCheck(
                name="occlusion", value=None, threshold=OCCLUSION_MAX,
                unit="ratio", status="not_evaluable",
            ))

        if any(c.status == "fail" for c in checks):
            overall = "fail"
        elif any(c.status == "warning" for c in checks):
            overall = "pass_with_warnings"
        elif any(c.status == "not_evaluable" for c in checks):
            overall = "not_evaluable"
        else:
            overall = "pass"

        embedding = None
        if scored_embeddings:
            s1_pool = [x for x in scored_embeddings if x[2] and x[1] >= 0.60]
            high_conf = [x for x in scored_embeddings if x[1] >= 0.60]
            pool = s1_pool or high_conf or scored_embeddings
            pool.sort(key=lambda x: x[0], reverse=True)
            top_k = pool[: min(20, max(5, len(pool) // 3))]
            weights = np.array([max(1e-4, x[0]) for x in top_k], dtype=np.float32)
            vecs = np.stack([x[3] for x in top_k], axis=0)
            agg = np.sum(vecs * weights[:, None], axis=0)
            norm = float(np.linalg.norm(agg))
            if norm > 0:
                agg = agg / norm
            embedding = agg.tolist()

        preview_b64 = _encode_face_preview(best_frame, best_face) if best_frame is not None and best_face is not None else None

        return VideoAnalysis(
            video_path=str(path),
            total_frames=total_frames,
            sampled_frames=sampled,
            faces_detected=faces_found,
            multiple_faces_frames=multiple_faces_frames,
            lost_track_frames=lost_track_frames,
            no_face_frames=no_face_frames,
            quality_checks=checks,
            embedding=embedding,
            overall_quality=overall,
            reason_codes=reason_codes,
            best_preview_b64=preview_b64,
            frame_face_candidates=frame_face_candidates,
            pad_samples=pad_samples,
            fps=fps,
            geom_signatures=geom_signatures,
        )


    def match_geometry_to_reference(self, vid_res: VideoAnalysis, ref_res: VideoAnalysis) -> dict[str, Any]:
        """Сравнивает 1:1 глаза (с бровями), нос, рот и 3D/2D-геометрию между видео и эталоном."""
        if not ref_res.geom_signatures or not vid_res.geom_signatures:
            return {
                "score": None,
                "status": "not_evaluable",
                "eye_score": None,
                "nose_score": None,
                "mouth_score": None,
                "mismatched_parts": [],
            }
        g_ref = ref_res.geom_signatures[0]
        pose_sorted = sorted(
            vid_res.geom_signatures,
            key=lambda g: abs(g["yaw"] - g_ref["yaw"]) + 1.2 * abs(g["pitch"] - g_ref["pitch"]),
        )[:20]

        top_geom = pose_sorted[:5]
        med_feats = np.median(np.stack([g["feats"] for g in top_geom], axis=0), axis=0)
        fdiff = float(np.mean(np.abs(g_ref["feats"] - med_feats) / np.maximum(np.abs(g_ref["feats"]), 0.15)))

        rms_3d = None
        if g_ref["pts3"] is not None:
            cand3 = [_kabsch_3d_rms(g["pts3"], g_ref["pts3"]) for g in top_geom if g["pts3"] is not None]
            if cand3:
                rms_3d = float(min(cand3))

        eye_geom = nose_geom = mouth_geom = None
        if g_ref["pts2"] is not None and all(g["pts2"] is not None for g in top_geom):
            med_2d = np.median(np.stack([g["pts2"] for g in top_geom], axis=0), axis=0)
            eye_idx = np.r_[33:43, 87:97]
            eye_d = float(np.sqrt(np.mean(np.sum((g_ref["pts2"][eye_idx] - med_2d[eye_idx]) ** 2, axis=1))))
            nose_d = float(np.sqrt(np.mean(np.sum((g_ref["pts2"][72:87] - med_2d[72:87]) ** 2, axis=1))))
            mouth_d = float(np.sqrt(np.mean(np.sum((g_ref["pts2"][52:72] - med_2d[52:72]) ** 2, axis=1))))
            eye_f = float(np.mean(np.abs(g_ref["feats"][:3] - med_feats[:3]) / np.maximum(g_ref["feats"][:3], 0.15)))
            nose_f = float(np.mean(np.abs(g_ref["feats"][3:5] - med_feats[3:5]) / np.maximum(g_ref["feats"][3:5], 0.15)))
            mouth_f = float(np.mean(np.abs(g_ref["feats"][5:8] - med_feats[5:8]) / np.maximum(g_ref["feats"][5:8], 0.15)))
            eye_geom = max(0.0, min(1.0, 1.0 - (eye_d / 0.11) * 0.60 - (eye_f / 0.16) * 0.40))
            nose_geom = max(0.0, min(1.0, 1.0 - (nose_d / 0.17) * 0.60 - (nose_f / 0.18) * 0.40))
            mouth_geom = max(0.0, min(1.0, 1.0 - (mouth_d / 0.19) * 0.60 - (mouth_f / 0.18) * 0.40))

        if rms_3d is not None:
            dist = 0.55 * (rms_3d / 0.178) + 0.45 * (fdiff / 0.059)
            geom_score = max(0.0, min(1.0, 1.0 - max(0.0, dist - 0.30) * 0.68))
        else:
            geom_score = max(0.0, min(1.0, 1.0 - fdiff * 2.8))

        ref_sg = g_ref.get("part_sg")
        sg_cands = [g["part_sg"] for g in pose_sorted if g.get("part_sg") is not None]
        if ref_sg is not None and sg_cands:
            best_tuple = None
            best_total = -1.0
            for csg in sg_cands:
                se = float(max(0.0, min(1.0, float(np.dot(ref_sg["eyes"], csg["eyes"])))))
                sn = float(max(0.0, min(1.0, float(np.dot(ref_sg["nose"], csg["nose"])))))
                sm = float(max(0.0, min(1.0, float(np.dot(ref_sg["mouth"], csg["mouth"])))))
                tot = 0.55 * se + 0.25 * sn + 0.20 * sm
                if tot > best_total:
                    best_total = tot
                    best_tuple = (se, sn, sm)
            se, sn, sm = best_tuple
            score = round(max(0.0, min(1.0, 0.94 * best_total + 0.06 * geom_score)), 3)
            eye_score = round(0.92 * se + 0.08 * eye_geom, 3) if eye_geom is not None else round(se, 3)
            nose_score = round(0.92 * sn + 0.08 * nose_geom, 3) if nose_geom is not None else round(sn, 3)
            mouth_score = round(0.92 * sm + 0.08 * mouth_geom, 3) if mouth_geom is not None else round(sm, 3)
            mismatched = []
            if eye_score < 0.58:
                mismatched.append("eyes")
            if nose_score < 0.62:
                mismatched.append("nose")
            if mouth_score < 0.48:
                mismatched.append("mouth")
        else:
            score = round(geom_score, 3)
            eye_score = round(eye_geom, 3) if eye_geom is not None else None
            nose_score = round(nose_geom, 3) if nose_geom is not None else None
            mouth_score = round(mouth_geom, 3) if mouth_geom is not None else None
            mismatched = []
            if eye_score is not None and eye_score < 0.56:
                mismatched.append("eyes")
            if nose_score is not None and nose_score < 0.56:
                mismatched.append("nose")
            if mouth_score is not None and mouth_score < 0.56:
                mismatched.append("mouth")

        status = "fail" if (score < GEOMETRY_MATCH_WARN or len(mismatched) >= 2) else ("pass" if score >= GEOMETRY_MATCH_PASS else "warning")
        return {
            "score": score,
            "status": status,
            "eye_score": eye_score,
            "nose_score": nose_score,
            "mouth_score": mouth_score,
            "rms_3d": round(rms_3d, 4) if rms_3d is not None else None,
            "feat_diff": round(fdiff, 4),
            "mismatched_parts": mismatched,
        }

    def match_video_to_reference(self, vid_res: VideoAnalysis, ref_embedding: list[float]) -> float:
        """1:1 сходство по top-5 лучшим кадрам (только среди кандидатов Stage 1 при их наличии)."""
        if vid_res.frame_face_candidates:
            per_frame_best = [
                max(self.cosine_similarity(vec, ref_embedding) for vec in frame_vecs)
                for frame_vecs in vid_res.frame_face_candidates
                if frame_vecs
            ]
            if per_frame_best:
                per_frame_best.sort(reverse=True)
                top = per_frame_best[: min(5, len(per_frame_best))]
                return float(sum(top) / len(top))
        if vid_res.embedding is None:
            return 0.0
        return self.cosine_similarity(vid_res.embedding, ref_embedding)

    @staticmethod
    def _pick_main_face(faces, prev_bbox):
        def rank(f) -> float:
            b = f.bbox
            area = max(1.0, float((b[2] - b[0]) * (b[3] - b[1])))
            det = float(getattr(f, "det_score", 0.5) or 0.5)
            iou_bonus = (1.0 + 2.0 * _iou(prev_bbox, tuple(b))) if prev_bbox is not None else 1.0
            return math.sqrt(area) * det * iou_bonus
        return max(faces, key=rank)

    @staticmethod
    def cosine_similarity(a: list[float], b: list[float]) -> float:
        va = np.asarray(a, dtype=np.float32)
        vb = np.asarray(b, dtype=np.float32)
        na = np.linalg.norm(va)
        nb = np.linalg.norm(vb)
        if na == 0 or nb == 0:
            return 0.0
        return float(np.dot(va, vb) / (na * nb))

    def verify_1to1(
        self,
        video_embedding: list[float],
        reference_embedding: list[float],
        threshold: float = 0.45,
    ) -> dict[str, Any]:
        score = self.cosine_similarity(video_embedding, reference_embedding)
        if score >= threshold:
            decision = "verification_pass"
        elif score >= threshold - 0.10:
            decision = "manual_review"
        else:
            decision = "fail"
        return {
            "match_score": round(score, 4),
            "threshold": threshold,
            "decision": decision,
            "algorithm_version": f"face_{self.model_name}_v1",
        }

    def analyze_image(self, image_path: str | Path) -> VideoAnalysis:
        path = Path(image_path)
        img = cv2.imread(str(path))
        if img is None:
            return VideoAnalysis(
                video_path=str(path),
                total_frames=0, sampled_frames=0, faces_detected=0,
                overall_quality="not_evaluable",
                reason_codes=["media_invalid"],
            )

        h, w = img.shape[:2]
        faces = self._app.get(img)
        if not faces:
            pad_y, pad_x = max(32, h // 4), max(32, w // 4)
            padded = cv2.copyMakeBorder(img, pad_y, pad_y, pad_x, pad_x, cv2.BORDER_REPLICATE)
            if min(h, w) < 320:
                padded = cv2.resize(padded, (0, 0), fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)
            faces = self._app.get(padded)

        checks: list[QualityCheck] = []
        reason_codes: list[str] = []

        short_side = min(w, h)
        res_ok = short_side >= MIN_SHORT_SIDE
        checks.append(QualityCheck(
            name="resolution", value=float(short_side),
            threshold=float(MIN_SHORT_SIDE), unit="px_short_side",
            status="pass" if res_ok else "warning",
        ))
        if not res_ok:
            reason_codes.append("low_resolution")

        if len(faces) == 0:
            checks.append(QualityCheck(
                name="face_presence", value=0.0, threshold=1.0,
                unit="ratio", status="fail",
            ))
            reason_codes.append("no_face")
            return VideoAnalysis(
                video_path=str(path),
                total_frames=1, sampled_frames=1, faces_detected=0,
                quality_checks=checks,
                overall_quality="fail",
                reason_codes=reason_codes,
            )

        if len(faces) > 1:
            reason_codes.append("multiple_faces")

        face = max(
            faces,
            key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]) * float(getattr(f, "det_score", 0.5) or 0.5),
        )
        checks.append(QualityCheck(
            name="face_presence", value=1.0, threshold=1.0,
            unit="ratio", status="pass",
        ))

        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        geom = evaluate_stage1_geometry(face, None)
        if geom["ipd_px"] is not None:
            checks.append(QualityCheck(
                name="interpupillary_distance", value=round(float(geom["ipd_px"]), 1),
                threshold=24.0, unit="px",
                status="pass" if geom["ipd_px"] >= 24.0 else "warning",
            ))
        checks.append(QualityCheck(
            name="landmark_geometry", value=1.0 if geom["landmarks_valid"] else 0.0,
            threshold=1.0, unit="ratio",
            status="pass" if geom["landmarks_valid"] else "warning",
        ))

        blur_val = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        blur_ok = blur_val >= BLUR_THRESHOLD
        checks.append(QualityCheck(
            name="blur", value=round(blur_val, 2),
            threshold=BLUR_THRESHOLD, unit="laplacian_var",
            status="pass" if blur_ok else "warning",
        ))
        if not blur_ok:
            reason_codes.append("high_blur")

        light = float(gray.mean())
        light_ok = LIGHTING_BRIGHTNESS_MIN <= light <= LIGHTING_BRIGHTNESS_MAX
        checks.append(QualityCheck(
            name="lighting", value=round(light, 1),
            threshold=LIGHTING_BRIGHTNESS_MIN, unit="brightness_0_255",
            status="pass" if light_ok else "warning",
        ))
        if not light_ok:
            reason_codes.append("lighting_poor")

        y, p_, r = geom["yaw"], geom["pitch"], geom["roll"]
        if y is not None:
            pose_ok = (abs(y) <= HEAD_POSE_YAW_MAX
                       and abs(p_) <= HEAD_POSE_PITCH_MAX
                       and abs(r) <= HEAD_POSE_ROLL_MAX)
            checks.append(QualityCheck(
                name="head_pose",
                value=round(max(abs(y), abs(p_), abs(r)), 2),
                threshold=HEAD_POSE_YAW_MAX, unit="degrees",
                status="pass" if pose_ok else "warning",
            ))
            if not pose_ok:
                reason_codes.append("head_pose_out_of_range")

        if any(c.status == "fail" for c in checks):
            overall = "fail"
        elif any(c.status == "warning" for c in checks):
            overall = "pass_with_warnings"
        else:
            overall = "pass"

        ref_sig = extract_geometry_signature(face, bgr_img=img)
        emb = _norm_vec(face)
        return VideoAnalysis(
            video_path=str(path),
            total_frames=1, sampled_frames=1, faces_detected=1,
            quality_checks=checks,
            embedding=emb.tolist() if emb is not None else None,
            overall_quality=overall,
            reason_codes=reason_codes,
            geom_signatures=[ref_sig] if ref_sig is not None else [],
        )

    def extract_frame_with_bbox(self, video_path: str | Path, frame_idx: int = 0) -> tuple[np.ndarray | None, dict | None]:
        cap = cv2.VideoCapture(str(video_path))
        if not cap.isOpened():
            return None, None
        cap.set(cv2.CAP_PROP_POS_FRAMES, frame_idx)
        ret, frame = cap.read()
        cap.release()
        if not ret:
            return None, None
        faces = self._app.get(frame)
        if not faces:
            return frame, None
        face = max(faces, key=lambda f: (f.bbox[2] - f.bbox[0]) * (f.bbox[3] - f.bbox[1]))
        bbox = [int(x) for x in face.bbox]
        kps = face.kps.tolist() if face.kps is not None else None
        return frame, {"bbox": bbox, "kps": kps}


_SHARED_MATCHER: FaceMatcher | None = None


def get_shared_matcher() -> FaceMatcher:
    global _SHARED_MATCHER
    if _SHARED_MATCHER is None:
        _SHARED_MATCHER = FaceMatcher()
    return _SHARED_MATCHER
