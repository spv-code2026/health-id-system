# R0 Validation Report — HEALTH ID descriptive_v0

## Метаданные
- Algorithm version: descriptive_v0.1.0
- Config snapshot: configs/algorithms/descriptive_v0.yaml
- Code commit: <git rev-parse HEAD>
- Environment: synthetic (локально, Linux)
- Reviewer: <наставник>
- Date: <YYYY-MM-DD>

## Цель R0
Проверить формулы, схемы, воспроизводимость и отсутствие утечек
будущих данных (anti-leak) на фиксированном наборе synthetic fixtures.

## Данные
- Fixture: data/synthetic/event_basic.json
- 5 измерений: heart_rate, BP sys/dia, temperature, spo2
- Все units и confidence в допустимых границах

## Проверки

| # | Проверка | Метод | Результат |
|---|----------|-------|-----------|
| 1 | Схема валидна | HealthEvent.model_validate | pass |
| 2 | Нормализация в [0,1] | unit-тесты normalization | pass |
| 3 | Completeness = 1.0 | engine.calculate | pass |
| 4 | Детерминизм (two runs) | test_r0_determinism | pass |
| 5 | Anti-leak (current/future не в baseline) | test_r0_determinism | pass |
| 6 | Evidence без sensitive | test_r0_determinism | pass |
| 7 | Safety override | test_engine | pass |
| 8 | not_evaluable при неполноте | test_engine | pass |

## Метрики
- 100% deterministic tests на fixture
- JSON diff двух прогонов: пусто

## Известные ограничения
- hMental / hSocial не подключены
- Пороги MAD=3 — исследовательская гипотеза
- value_ranges — физические границы, не клиническая норма

## Решение
R0 пройден. Переход к R1 (internal retrospective) возможен
только на approved деперсонализированном датасете.
