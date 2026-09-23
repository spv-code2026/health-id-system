# ADR-002: Operating Point 0.31 (не 0.62 из ТЗ)

## Status
Accepted

## Date
2026-09-21

## Context
ТЗ УКЗ-17 п.5.6 предлагает стартовый порог cosine similarity = 0.62.
Требуется калибровка на реальных данных V1.

## Decision
Использовать **0.31** как operating point:
- EER = 0.48% достигается при 0.31
- Порог 0.62 даёт высокий FRR (~30%)
- Границы:
  - score ≥ 0.31 → verified
  - 0.20 ≤ score < 0.31 → manual_review
  - score < 0.20 → not_verified

## Justification
Данные V1 (2199 видео, 22 субъекта):
| Threshold | FAR | FRR | TAR |
|-----------|-----|-----|-----|
| 0.20 | 6.4% | 0.45% | 99.55% |
| 0.28 | 0.88% | 0.47% | 99.53% |
| 0.31 (EER) | 0.48% | 0.48% | — |
| 0.62 (ТЗ) | — | ~30% | низкий |

## Consequences
- Operating point зафиксирован в `app/contours/identity/router.py`.
- V1 report документирует обоснование.
- Изменение — новый ADR + regression test.

## Alternatives
- Порог 0.62 из ТЗ — не подходит по FRR.
- Порог 0.28 — меньше manual_review, но выше FAR.
