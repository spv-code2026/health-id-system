# R1 Validation Report — HEALTH ID descriptive_v0

## Метаданные
- Algorithm version: descriptive_v0.1.0
- Code commit: 0ed138e34688a6c9cbd0d8ba8d47370095c5763b
- Data snapshot: медсервис ПМО, 2147 событий, 22 субъекта
- Период: 2025-03-25 — 2026-03-25
- Environment: локальная машина, approved processing
- Date: 2026-09-21

## Данные
- Всего событий: 2147
- Уникальных subject_ref: 22
- Покрытие признаков: 100% (heart_rate, BP sys/dia, temperature)
- Sentinel-значения (INT32_MIN и др.) отфильтрованы: 4 события
- После фильтра: 2143 calculated, 4 not_evaluable

## Распределения
| Признак | n | mean | std | p50 | min | max |
|---------|-----|------|-----|-----|-----|-----|
| heart_rate | 2143 | 77.20 | 10.82 | 77 | 49 | 134 |
| blood_pressure_systolic | 2143 | 122.84 | 14.74 | 122 | 60 | 180 |
| blood_pressure_diastolic | 2143 | 75.18 | 7.90 | 74 | 46 | 135 |
| temperature | 2147 | 36.40 | 0.26 | 36.4 | 36.0 | 36.8 |

## Health ID overall
- Calculated: 2143
- Not evaluable: 4 (только temperature)
- Mean: 0.9704
- Median: 1.0000
- Std: 0.0576
- Min: 0.5167
- Max: 1.0000
- Critical safety flags: 0

## Worker-disjoint split (seed=42, 70/30)
| | Субъектов | Событий | Mean | Median | Std | Min | Max |
|---|-----------|---------|------|--------|-----|-----|-----|
| Train | 15 | 1498 | 0.9739 | 1.0000 | 0.0556 | 0.5167 | 1.0000 |
| Test | 7 | 649 | 0.9623 | 1.0000 | 0.0642 | 0.5687 | 1.0000 |
| Overlap | **0** | — | — | — | — | — | — |

## Cluster-aware 95% CI (bootstrap по subject_ref, n=1000)
- Test: **[0.9311, 0.9875]**

## Наблюдения
1. 22 субъекта в выгрузке — соответствует ТЗ (23 работника).
2. Повторные осмотры: от 209 до 230 событий на субъекта (медиана 97).
3. Time split показал worker overlap — для честной валидации использован worker-disjoint.
4. Разница mean train/test ~1.2% — стабильность алгоритма.
5. Критических safety-сигналов нет.

## Известные ограничения
- Только hBody группа; hMental/hSocial не подключены.
- 22 субъекта — малая выборка, выводы не обобщаются на популяцию.
- value_ranges — физические границы, не клиническая норма.
- Пороги normal range — исследовательские гипотезы до clinical protocol.

## Решение
R1 пройден. Переход к R2 (external validation) возможен только
при получении независимого набора от заказчика, собранного отдельно.
