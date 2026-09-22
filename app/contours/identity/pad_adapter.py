"""PAD (Presentation Attack Detection) adapter — P4.

Реализован интерфейс. Активная модель подключается после получения
attack-видео (replay, print, 3D mask).

Без attack test set — статус not_evaluable. Production claim запрещён.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


PAD_STATUS = "not_evaluable"
PAD_REASON = "no_attack_test_set"


@dataclass
class PadResult:
    status: str
    reason: str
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
            "apcer": self.apcer,
            "bpcer": self.bpcer,
            "acer": self.acer,
            "attack_types_tested": self.attack_types_tested,
            "attack_types_untested": self.attack_types_untested,
            "notes": self.notes,
        }


class PadAdapter:
    """Заглушка PAD. Модель подключается при наличии attack данных."""

    ATTACKS_PLANNED = [
        "print_photo",
        "replay_screen",
        "replay_video",
        "3d_mask",
        "partial_occlusion",
    ]

    def __init__(self, model_path: Path | None = None) -> None:
        self.model_path = model_path
        self._model_loaded = False

    def analyze(self, video_path: str | Path) -> PadResult:
        """Заглушка. Без реальной модели возвращает not_evaluable."""
        if not self._model_loaded:
            return PadResult(
                status=PAD_STATUS,
                reason=PAD_REASON,
                attack_types_tested=[],
                attack_types_untested=list(self.ATTACKS_PLANNED),
                notes=(
                    "PAD не реализован: нет attack test set. "
                    "Production claim запрещён ТЗ п.5.5. "
                    "Требуется: attack-видео (print/replay/3D mask), "
                    "threat model, attack protocol, approved infra."
                ),
            )

    def evaluate_protocol(
        self,
        bona_fide_videos: list[Path],
        attack_videos: dict[str, list[Path]],
    ) -> PadResult:
        """Оценка PAD по протоколу. Пока не реализовано."""
        if not attack_videos:
            return self.analyze(bona_fide_videos[0] if bona_fide_videos else "")

        # Здесь будет реальная оценка при наличии данных
        return PadResult(
            status="not_implemented",
            reason="model_not_connected",
            attack_types_tested=[],
            attack_types_untested=list(attack_videos.keys()),
        )
