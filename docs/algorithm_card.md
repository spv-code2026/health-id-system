# Algorithm Card — descriptive_v0.1.0

## Идентификация
- Algorithm version: descriptive_v0.1.0
- Profile: descriptive_v0
- Status: research
- Date: 2026-09-21

## Intended use
Исследовательский расчёт HEALTH ID. Не диагноз, не допуск.

## Out of scope
- Медицинский диагноз
- Прогноз риска
- Решение о допуске
- 1:N identification

## Формула
candidate_health_id = 0.60*hBody + 0.25*hMental + 0.15*hSocial
В descriptive_v0 — только hBody.

## Features
| Признак | Unit | Normal range | Physical bounds |
|---------|------|--------------|-----------------|
| heart_rate | bpm | 60-100 | 20-250 |
| blood_pressure_systolic | mmHg | 90-130 | 40-300 |
| blood_pressure_diastolic | mmHg | 60-85 | 20-200 |
| temperature | celsius | 36.0-37.2 | 30.0-45.0 |
| spo2 | percent | 95-100 | 50-100 |

Normal range — исследовательская гипотеза.

## Normalization
- Внутри [low, high] -> 1.0
- Вне [valid_min, valid_max] -> None

## Missing rules
Completeness < 0.70 -> not_evaluable.

## Safety override
Critical flags -> operational_status = not_allowed_for_automation.

## Baseline
median + MAD, окно 90 дней, минимум 5 точек, zero MAD -> unavailable.

## Validation
| Этап | Статус |
|------|--------|
| R0 | Пройден |
| R1 | Пройден |
| R2 | Не начат |
| R3 | Не начат |
| R4 | Не начат |

## Ограничения
1. hMental/hSocial не подключены
2. Normal ranges — гипотезы
3. 22 субъекта — не генеральная совокупность
