# Data Dictionary — HEALTH ID Research MVP

## Источники
| Источник | Тип | Объём | Класс |
|----------|-----|-------|-------|
| Events | Медицинские | 2147 | Средний |
| Videos | Биометрия | 2199 | Высокий |

## Health Event (деперсонализированный)
| Поле | Тип | Sensitivity |
|------|-----|-------------|
| event_id | UUID | Низкая |
| event_type | str | Низкая |
| subject_ref | str(32) | Псевдоним (HMAC) |
| event_timestamp | ISO-8601 | Средняя |
| source.system | str | Низкая |
| measurements | list | Медицинские |

## Measurement
| Поле | Тип | Unit |
|------|-----|------|
| name | str | — |
| value | float | — |
| unit | enum | bpm/mmHg/celsius/percent |
| protocol_version | str | — |
| measured_at | ISO-8601 | — |
| quality.confidence | float | ratio |
| quality.artifact_ratio | float | ratio |

## Video (вне research-слоя)
| Поле | Тип | Sensitivity |
|------|-----|-------------|
| video_id | str | Высокая |
| object_id | str | Средняя |
| subject_ref | str | Псевдоним |
| embedding | list[float] | Биометрия |
| overall_quality | str | — |

## Mapping vault (НЕ в research)
| Файл | Права |
|------|-------|
| mapping.csv | 600 |
| .hmac_key | 600 |

В git не попадают.

## Retention
- Raw JSON: до завершения проекта
- Videos: ephemeral, до завершения проекта
- Embeddings: до завершения проекта
- Audit log: append-only
