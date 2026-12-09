"""PAD (Presentation Attack Detection) — Stage 3 защита от подмены фото/экраном.

Комбинирует 4 независимых локальных сигнала:
1. Временна́я динамика глаз/лица (нежёсткие изменения пропорций + колебания яркости век/моргание);
2. 3D-параллакс носа (отличие объёмной головы от плоской 2D-проекции фото при повороте);
3. Пассивный частотный/текстурный анализ кропа лица (муар дисплея в FFT + блики/засветы);
4. Поиск прямоугольных рамок телефона/листа бумаги вокруг лица (Canny + HoughLinesP);
+ опциональный MiniFASNet ONNX классификатор при наличии `minifasnet*.onnx` в models_dir.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.config import settings

PAD_STATUS = "not_evaluable"
PAD_REASON = "no_attack_test_set"


@dataclass
class PadResult:
    status: str                  # pass | fail | not_evaluable
    reason: str
    score: float | None = None
    method: str = "passive_temporal_pad_v1"
    signals: dict[str, Any] = field(default_factory=dict)
    apcer: float | None = None
    bpcer: float | None = None
    acer: float | None = None
    attack_types_tested: list[str] = field(default_factory=list)
    attack_types_untested: list[str] = field(default_factory=list)
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "score": self.score,
            "method": self.method,
            "signals": self.signals,
            "apcer": self.apcer,
            "bpcer": self.bpcer,
            "acer": self.acer,
            "attack_types_tested": self.attack_types_tested,
            "attack_types_untested": self.attack_types_untested,
            "notes": self.notes,
        }


def _fft_screen_moire_score(face_bgr: np.ndarray) -> tuple[float, float]:
    """Оценивает вероятность муара экрана по высокочастотным пикам 2D-FFT (1.0 = чисто, 0.0 = муар)."""
    gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gray -= float(gray.mean())
    f = np.fft.fftshift(np.fft.fft2(gray))
    mag = np.log1p(np.abs(f))
    h, w = mag.shape
    cy, cx = h // 2, w // 2
    yy, xx = np.ogrid[:h, :w]
    dist = np.sqrt((yy - cy) ** 2 + (xx - cx) ** 2)
    # Исключаем центр (DC) и оси kx=0/ky=0 (блочные артефакты JPEG/H.264)
    band = (dist >= 10.0) & (dist <= 52.0) & (np.abs(yy - cy) >= 3) & (np.abs(xx - cx) >= 3)
    vals = mag[band]
    if vals.size == 0:
        return 0.7, 0.0
    med = float(np.median(vals))
    std = float(np.std(vals))
    p999 = float(np.percentile(vals, 99.8))
    spike_ratio = (p999 - med) / max(std, 1e-4)

    # Пересвеченные/бликовые пиксели экрана или глянца
    raw_gray = cv2.cvtColor(face_bgr, cv2.COLOR_BGR2GRAY)
    glare_ratio = float(np.mean(raw_gray >= 245))

    score = 1.0
    if spike_ratio > 5.8:
        score -= min(0.65, (spike_ratio - 5.8) * 0.22)
    if glare_ratio > 0.08:
        score -= min(0.40, (glare_ratio - 0.08) * 2.5)
    return float(max(0.0, min(1.0, score))), float(round(spike_ratio, 3))


def _bezel_score(ctx_bgr: np.ndarray, inner_box: list[int]) -> tuple[float, int]:
    """Ищет прямые рамки смартфона/планшета/листа бумаги вокруг лица в контекстном кропе."""
    gray = cv2.cvtColor(ctx_bgr, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 70, 170)
    x1, y1, x2, y2 = inner_box
    # Маскируем внутренность лица, оставляя внешний край (где бывают края телефона или бумаги)
    pad = 4
    mx1, my1 = max(0, x1 + pad), max(0, y1 + pad)
    mx2, my2 = min(160, x2 - pad), min(160, y2 - pad)
    if mx2 > mx1 and my2 > my1:
        edges[my1:my2, mx1:mx2] = 0

    lines = cv2.HoughLinesP(edges, 1, np.pi / 180.0, threshold=34, minLineLength=44, maxLineGap=6)
    hv_hits = 0
    has_h = False
    has_v = False
    if lines is not None and len(lines) > 0:
        for lx1, ly1, lx2, ly2 in np.asarray(lines, dtype=np.int32).reshape(-1, 4):
            ang = abs(math.degrees(math.atan2(int(ly2 - ly1), int(lx2 - lx1))))
            if ang <= 10.0 or ang >= 170.0:
                has_h = True
                hv_hits += 1
            elif 80.0 <= ang <= 100.0:
                has_v = True
                hv_hits += 1

    # Наличие обоих перпендикулярных краёв (прямоугольная рамка экрана/листа вокруг лица)
    rect_penalty = 0.0
    if has_h and has_v and hv_hits >= 3:
        rect_penalty = min(0.75, 0.35 + (hv_hits - 3) * 0.12)
    elif hv_hits >= 5:
        rect_penalty = min(0.50, hv_hits * 0.08)

    return float(max(0.0, 1.0 - rect_penalty)), int(hv_hits)


def _planar_3d_parallax_score(samples: list[dict[str, Any]]) -> tuple[float | None, float]:
    """Проверяет 3D-объёмность лица при изменении ракурса головы."""
    if len(samples) < 3:
        return None, 0.0
    yaws = [float(s["yaw"]) for s in samples if s.get("yaw") is not None]
    pitches = [float(s["pitch"]) for s in samples if s.get("pitch") is not None]
    if not yaws or not pitches:
        return None, 0.0
    pose_span = max(max(yaws) - min(yaws), max(pitches) - min(pitches))
    if pose_span < 3.0:
        return None, float(round(pose_span, 2))

    # Берём два кадра с максимальной разницей позы и строим аффинное преобразование по 4 внешним точкам
    pairs = [(i, float(s.get("yaw") or 0.0) + 0.5 * float(s.get("pitch") or 0.0)) for i, s in enumerate(samples)]
    i_min = min(pairs, key=lambda t: t[1])[0]
    i_max = max(pairs, key=lambda t: t[1])[0]
    k1 = np.asarray(samples[i_min]["kps"], dtype=np.float32)
    k2 = np.asarray(samples[i_max]["kps"], dtype=np.float32)
    outer_idx = [0, 1, 3, 4]
    m, _ = cv2.estimateAffine2D(k1[outer_idx], k2[outer_idx], method=cv2.LMEDS)
    if m is None:
        return None, float(round(pose_span, 2))
    nose1 = np.array([k1[2][0], k1[2][1], 1.0], dtype=np.float32)
    nose_pred = m @ nose1
    ipd = max(float(samples[i_max]["ipd_px"]), 1.0)
    res_norm = float(np.linalg.norm(nose_pred - k2[2])) / ipd
    # У объёмного лица при повороте на >=4° нос нелинейно смещается от плоскости глаз/рта
    score = min(1.0, max(0.25, res_norm / 0.05))
    return float(round(score, 3)), float(round(pose_span, 2))


def _face_pixel_dynamics(samples: list[dict[str, Any]]) -> tuple[float, float]:
    if len(samples) < 2:
        return 0.0, 0.0
    grays = [cv2.cvtColor(s["face_crop"], cv2.COLOR_BGR2GRAY).astype(np.float32) for s in samples]
    diffs = [float(np.mean(np.abs(grays[i] - grays[i - 1]))) for i in range(1, len(grays))]
    return round(float(np.median(diffs)), 3), round(float(np.max(diffs)), 3)


def _nonrigid_dynamics_score(samples: list[dict[str, Any]]) -> dict[str, float]:
    """Измеряет живые нежёсткие микродвижения (глаза/нос/рот) и динамику яркости глаз."""
    ratios = []
    eye_ratios = []
    for s in samples:
        k = np.asarray(s["kps"], dtype=np.float32)
        ipd = max(float(s["ipd_px"]), 1.0)
        le, re, nose, ml, mr = k
        eye_mid_y = (le[1] + re[1]) * 0.5
        mouth_mid_y = (ml[1] + mr[1]) * 0.5
        mouth_w = float(math.hypot(float(mr[0] - ml[0]), float(mr[1] - ml[1])))
        ratios.append([
            (float(nose[1]) - float(eye_mid_y)) / ipd,
            (float(mouth_mid_y) - float(nose[1])) / ipd,
            mouth_w / ipd,
        ])
        eye_ratios.append(float(s["eye_luma_ratio"]))

    prop_std = float(np.mean(np.std(np.asarray(ratios, dtype=np.float32), axis=0)))
    eye_std = float(np.std(np.asarray(eye_ratios, dtype=np.float32)))

    # Статичная фотография или её равномерный сдвиг даёт близкие к нулю нежёсткие искажения
    motion_score = min(1.0, (prop_std / 0.015) * 0.65 + (eye_std / 0.025) * 0.35)
    return {
        "prop_std": round(prop_std, 5),
        "eye_luma_std": round(eye_std, 5),
        "motion_score": round(float(motion_score), 3),
    }


class PadAdapter:
    """Stage 3 PAD: пассивный + временно́й анализ подмены (+ опциональная ONNX-модель)."""

    ATTACKS_PLANNED = [
        "print_photo",
        "replay_screen",
        "replay_video",
        "3d_mask",
        "partial_occlusion",
    ]

    def __init__(self, model_path: Path | None = None) -> None:
        self.model_path = model_path
        self._onnx_session = None
        self._onnx_input_name: str | None = None
        self._onnx_size: int = 80
        self._try_load_onnx()

    def _try_load_onnx(self) -> None:
        candidates: list[Path] = []
        if self.model_path is not None:
            candidates.append(Path(self.model_path))
        mdir = settings.resolved_models_dir
        if mdir.exists():
            for pat in ("*minifasnet*.onnx", "*anti_spoof*.onnx", "*pad_*.onnx"):
                candidates.extend(sorted(mdir.glob(pat)))
        for cand in candidates:
            if cand.exists() and cand.is_file():
                try:
                    import onnxruntime as ort
                    sess = ort.InferenceSession(
                        str(cand),
                        providers=["CUDAExecutionProvider", "CPUExecutionProvider"],
                    )
                    inp = sess.get_inputs()[0]
                    self._onnx_session = sess
                    self._onnx_input_name = inp.name
                    if len(inp.shape) == 4 and isinstance(inp.shape[2], int):
                        self._onnx_size = int(inp.shape[2])
                    self.model_path = cand
                    break
                except Exception:
                    continue

    def _run_onnx_crop(self, ctx_bgr: np.ndarray) -> float | None:
        if self._onnx_session is None or self._onnx_input_name is None:
            return None
        try:
            sz = self._onnx_size
            img = cv2.resize(ctx_bgr, (sz, sz), interpolation=cv2.INTER_AREA).astype(np.float32)
            blob = np.transpose(img, (2, 0, 1))[None, ...]
            out = self._onnx_session.run(None, {self._onnx_input_name: blob})[0][0]
            # Softmax (класс 1 в MiniFASNet стандартно = Real/Live)
            exp = np.exp(out - np.max(out))
            probs = exp / np.sum(exp)
            return float(probs[1]) if len(probs) >= 2 else float(probs[0])
        except Exception:
            return None

    def analyze_video(self, video_path: str | Path, pad_samples: list[dict[str, Any]] | None = None) -> PadResult:
        """Выполняет многосигнальную антиспуфинг-проверку по выборке кадров и точек лица."""
        samples = pad_samples or []
        method = "minifasnet_onnx+temporal_pad_v1" if self._onnx_session is not None else "passive_temporal_pad_v1"

        if not samples:
            return PadResult(
                status="not_evaluable",
                reason="insufficient_samples",
                score=None,
                method=method,
                attack_types_tested=[],
                attack_types_untested=list(self.ATTACKS_PLANNED),
                notes="Недостаточно кадров с корректными ключевыми точками лица для оценки подмены.",
            )

        # 1. Пассивный анализ текстуры и рамок на лучшей/средней выборке кадров
        step = max(1, len(samples) // 8)
        sub = samples[::step][:8]
        moire_vals = [_fft_screen_moire_score(s["face_crop"]) for s in sub]
        bezel_vals = [_bezel_score(s["ctx_crop"], s["inner_box_in_ctx"]) for s in sub]
        moire_score = float(np.median([v[0] for v in moire_vals]))
        fft_spike = float(np.median([v[1] for v in moire_vals]))
        bezel_score = float(np.median([v[0] for v in bezel_vals]))
        bezel_hits_max = int(max(v[1] for v in bezel_vals))

        onnx_scores = [sc for s in sub if (sc := self._run_onnx_crop(s["ctx_crop"])) is not None]
        onnx_score = float(np.median(onnx_scores)) if onnx_scores else None

        # 2. Временной анализ (нужно хотя бы 3 кадра)
        if len(samples) < 3:
            passive_score = 0.5 * moire_score + 0.5 * bezel_score
            if onnx_score is not None:
                passive_score = 0.6 * onnx_score + 0.4 * passive_score
            signals = {
                "samples_count": len(samples),
                "screen_moire_score": round(moire_score, 3),
                "fft_spike_ratio": round(fft_spike, 3),
                "bezel_score": round(bezel_score, 3),
                "bezel_line_hits": bezel_hits_max,
                "onnx_live_score": round(onnx_score, 3) if onnx_score is not None else None,
            }
            if passive_score < 0.42 or (onnx_score is not None and onnx_score < 0.35):
                return PadResult(
                    status="fail",
                    reason="spoof_detected",
                    score=round(passive_score, 3),
                    method=method,
                    signals=signals,
                    attack_types_tested=["replay_screen", "print_photo"],
                    attack_types_untested=["3d_mask"],
                )
            return PadResult(
                status="not_evaluable",
                reason="too_few_frames_for_temporal_liveness",
                score=round(passive_score, 3),
                method=method,
                signals=signals,
                attack_types_tested=[],
                attack_types_untested=list(self.ATTACKS_PLANNED),
                notes="Для полной проверки живости (моргание/параллакс) требуется минимум 3 кадра.",
            )

        dyn = _nonrigid_dynamics_score(samples)
        parallax_score, pose_span = _planar_3d_parallax_score(samples)
        face_mad_med, face_mad_max = _face_pixel_dynamics(samples)

        signals = {
            "samples_count": len(samples),
            "motion_score": dyn["motion_score"],
            "prop_std": dyn["prop_std"],
            "eye_luma_std": dyn["eye_luma_std"],
            "face_pixel_mad_med": face_mad_med,
            "face_pixel_mad_max": face_mad_max,
            "pose_span_deg": pose_span,
            "parallax_score": parallax_score,
            "screen_moire_score": round(moire_score, 3),
            "fft_spike_ratio": round(fft_spike, 3),
            "bezel_score": round(bezel_score, 3),
            "bezel_line_hits": bezel_hits_max,
            "onnx_live_score": round(onnx_score, 3) if onnx_score is not None else None,
        }

        # Жёсткие детекторы подмены (Fail-Closed)
        if len(samples) >= 3 and (
            (dyn["prop_std"] < 0.012 and dyn["eye_luma_std"] < 0.018 and pose_span < 2.5)
            or (face_mad_max < 8.5 and dyn["eye_luma_std"] < 0.055)
        ):
            score = round(min(0.24, 0.4 * dyn["motion_score"] + 0.3 * moire_score + 0.3 * bezel_score), 3)
            return PadResult(
                status="fail",
                reason="static_photo_detected",
                score=score,
                method=method,
                signals=signals,
                attack_types_tested=["print_photo", "replay_screen"],
                attack_types_untested=["3d_mask"],
                notes="Обнаружена статичная подмена без естественной мимики, моргания и 3D-движения.",
            )

        if len(samples) >= 3 and dyn["prop_std"] < 0.0085 and dyn["eye_luma_std"] < 0.018 and bezel_score <= 0.65:
            score = round(min(0.28, 0.4 * dyn["motion_score"] + 0.3 * moire_score + 0.3 * bezel_score), 3)
            return PadResult(
                status="fail",
                reason="print_or_screen_detected",
                score=score,
                method=method,
                signals=signals,
                attack_types_tested=["print_photo", "replay_screen"],
                attack_types_untested=["3d_mask"],
                notes="Плоская геометрия кадра + контур рамки устройства/бумаги вокруг лица.",
            )

        if moire_score < 0.45 and bezel_score < 0.55:
            score = round(0.45 * moire_score + 0.35 * bezel_score + 0.20 * dyn["motion_score"], 3)
            return PadResult(
                status="fail",
                reason="replay_screen_detected",
                score=score,
                method=method,
                signals=signals,
                attack_types_tested=["replay_screen"],
                attack_types_untested=["3d_mask"],
                notes="Обнаружены характерные признаки экрана: муар в спектре и рамка дисплея.",
            )

        # Взвешенная интегральная оценка живости
        components = [
            (0.40, dyn["motion_score"]),
            (0.25, moire_score),
            (0.20, bezel_score),
            (0.15, parallax_score if parallax_score is not None else min(0.45, dyn["motion_score"])),
        ]
        total_score = sum(w * val for w, val in components)
        if onnx_score is not None:
            total_score = 0.50 * onnx_score + 0.50 * total_score
            if onnx_score < 0.35:
                return PadResult(
                    status="fail",
                    reason="spoof_detected",
                    score=round(float(total_score), 3),
                    method=method,
                    signals=signals,
                    attack_types_tested=["print_photo", "replay_screen"],
                    attack_types_untested=["3d_mask"],
                )

        final_score = round(float(max(0.0, min(1.0, total_score))), 3)
        if final_score < 0.38:
            return PadResult(
                status="fail",
                reason="spoof_detected",
                score=final_score,
                method=method,
                signals=signals,
                attack_types_tested=["print_photo", "replay_screen"],
                attack_types_untested=["3d_mask"],
            )
        if final_score >= 0.50:
            return PadResult(
                status="pass",
                reason="liveness_confirmed",
                score=final_score,
                method=method,
                signals=signals,
                attack_types_tested=["print_photo", "replay_screen"],
                attack_types_untested=["3d_mask", "deepfake"],
                notes="Пройдены проверки живости (динамика лица, частотный спектр, отсутствие рамки подмены).",
            )

        return PadResult(
            status="not_evaluable",
            reason="liveness_inconclusive",
            score=final_score,
            method=method,
            signals=signals,
            attack_types_tested=["print_photo", "replay_screen"],
            attack_types_untested=["3d_mask"],
            notes="Пограничный результат PAD — рекомендуется проверка оператором.",
        )

    def analyze(self, video_path: str | Path) -> PadResult:
        """Автономный вызов PAD по пути к видео (без предварительно извлечённых сэмплов)."""
        p = Path(video_path)
        if not p.exists():
            return PadResult(
                status=PAD_STATUS,
                reason=PAD_REASON,
                attack_types_tested=[],
                attack_types_untested=list(self.ATTACKS_PLANNED),
            )
        from app.contours.identity.face_matcher import get_shared_matcher
        vid_res = get_shared_matcher().analyze_video(p)
        return self.analyze_video(p, vid_res.pad_samples)

    def evaluate_protocol(
        self,
        bona_fide_videos: list[Path],
        attack_videos: dict[str, list[Path]],
    ) -> PadResult:
        if not attack_videos:
            return self.analyze(bona_fide_videos[0] if bona_fide_videos else "")
        return PadResult(
            status="not_implemented",
            reason="benchmark_not_executed",
            attack_types_tested=[],
            attack_types_untested=list(attack_videos.keys()),
        )
