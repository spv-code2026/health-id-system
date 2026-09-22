# Architecture

## Контуры
- A Identity Verification (offline 1:1) — не реализован (нет данных).
- B HEALTH ID Research — реализован.
- C Governance — audit log, версии, конфиги.
- D Integration — adapter interfaces (placeholder).

## Поток B
1. POST /api/v1/intake/events
2. Валидация HealthEvent
3. Дедупликация по X-Idempotency-Key
4. POST /api/v1/research/calculations
5. QualityEngine + HealthIdEngine
6. AuditEvent записан
7. Ответ CalcResult + disclaimer

## Хранилище
- MVP: in-memory (`app/common/store.py`)
- Production: PostgreSQL 16 + Alembic (по ТЗ)
