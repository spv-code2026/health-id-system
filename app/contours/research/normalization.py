from __future__ import annotations


def normalized_score(
    x: float | None,
    low: float,
    high: float,
    lower_scale: float,
    upper_scale: float,
    valid_min: float,
    valid_max: float,
) -> float | None:
    """Normalized score по ТЗ п.6.5.

    Возвращает None при отсутствии значения или выходе за valid_*.
    Внутри [low, high] -> 1.0.
    Ниже low -> линейно к 0 по lower_scale.
    Выше high -> линейно к 0 по upper_scale.
    """
    if x is None:
        return None
    if x < valid_min or x > valid_max:
        return None
    if low <= x <= high:
        return 1.0
    if x < low:
        return max(0.0, 1.0 - (low - x) / lower_scale)
    return max(0.0, 1.0 - (x - high) / upper_scale)
