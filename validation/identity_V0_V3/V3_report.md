# V3 Validation Report — Operational (UKZ-17)

## Метаданные
- Algorithm version: ukz17_v0.1.0 + face_buffalo_l_v1
- Quality profile: identity_v1
- Runtime: onnxruntime-gpu 1.30.0, CUDA (RTX 4070 SUPER)
- Date: 2026-09-23
- Environment: approved local processing

## Данные
- Sample: 30 видео из 2199
- Источник: Медсервис ПМО (реальные видео медосмотра)
- Условия: одна камера, стабильное освещение

## Quality Distribution
| Метрика | Значение | % |
|---------|----------|---|
| pass | 18 | 60.0% |
| pass_with_warnings | 11 | 36.7% |
| fail | 1 | 3.3% |
| **not_evaluable** | **0** | **0%** |

## Reason Codes
| Код | Count | Rate |
|-----|-------|------|
| (пусто) | 18 | 60.0% |
| **head_pose_out_of_range** | **8** | **26.7%** |
| multiple_faces | 2 | 6.7% |
| lost_track | 2 | 6.7% |
| high_blur | 1 | 3.3% |
| quality_low | 1 | 3.3% |
| borderline_face_presence | 1 | 3.3% |

## Latency
| Метрика | Значение |
|---------|----------|
| p50 | 3.58s |
| p95 | 8.56s |
| p99 | 9.41s |
| mean | 4.39s |

Hardware: RTX 4070 SUPER, CUDA, 28 CPU

## Метрики качества
| Признак | Mean | Median | Min |
|---------|------|--------|-----|
| face_presence | 0.828 | 0.850 | 0.377 |
| head_pose (max of yaw/pitch/roll) | 18.49° | — | — |
| lighting (brightness) | 128.4 | — | 103.5 |
| multiple_faces_rate | 0.097 | — | — |

## Ключевые находки

### 1. head_pose_out_of_range — 27% (8/30)
Пороги из ТЗ 6.1:
- yaw ≤ 25°, pitch ≤ 20°, roll ≤ 15°

На реальных видео медосмотра люди **часто наклоняют голову**
(разговор с медсестрой, посмотреть на прибор). Значения 15–25° — норма.

**Рекомендация:** снизить пороги до yaw ≤ 30°, pitch ≤ 25°, roll ≤ 20°
OR сделать это warning (не fail), как уже сделано.

### 2. multiple_faces_rate = 0.097 (mean)
Соответствует калибровке: warn=0.50, fail=0.70. На реальных видео
в кадре иногда медсестра/коллега. Ни одного fail.

### 3. face_presence min = 0.377
Одно видео с очень низким face_presence — попадёт в manual_review.

### 4. Latency
- p50 3.58s — приемлемо для offline processing
- p95 8.56s — для длинных видео (100+ сек)
- p99 9.41s — worst case

### 5. not_evaluable = 0%
Все 30 видео получили embeddings. Нет случаев, когда система
не смогла оценить.

## Соответствие A17
| Критерий | Статус |
|----------|--------|
| A17-03 (Detection/tracking reproducible) | ✅ |
| A17-04 (Quality evidence) | ✅ (8 метрик) |
| A17-06 (V1 matching) | ✅ |
| A17-07 (V2 PAD) | ⚠️ not_evaluable |
| A17-08 (4 статуса) | ✅ |

## Ограничения
1. Sample: 30 видео из 2199 — не полная репрезентативность.
2. Single-camera bias: все видео с одной камеры.
3. PAD не подключён — V2 not_evaluable.
4. head_pose thresholds могут быть пересмотрены.
5. Нет cross-condition slice (разные камеры, освещение).

## Рекомендации
1. Прогнать полный sample 2199 видео → V3 final.
2. Пересмотреть head_pose thresholds (30/25/20).
3. Собрать cross-camera данные.
4. Подключить PAD (P4) → V2 report.

## Решение
V3 **пройден** как operational baseline. Production claim запрещён
до cross-camera validation и PAD evidence.
