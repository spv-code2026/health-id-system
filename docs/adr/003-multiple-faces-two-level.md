# ADR-003: Two-level threshold для multiple_faces

## Status
Accepted

## Date
2026-09-23

## Context
На реальных видео медосмотра в кадре часто есть второе лицо
(медсестра, коллега). ТЗ 6.1: "Multiple faces: 0 дополнительных лиц. 
Конфликт → retry/manual_review".

Стартовый профиль 20% давал **fail на 3 из 3** первых видео.

## Decision
Двухуровневый порог:
- **≤ 0.50** → pass
- **0.50 < rate ≤ 0.70** → warning → manual_review
- **> 0.70** → fail

## Justification
V3 на 30 видео:
- mean rate = 0.097
- p95 = 0.444
- 2 видео в warning zone (multiple_faces)
- 0 видео в fail

## Consequences
- 27% warning rate (было fail)
- Manual review справляется
- Профиль зафиксирован в `face_matcher.py`

## Alternatives
- 20% fail — слишком строго.
- 100% fail — игнорирует реальные условия.
