# ADR-004: In-memory store для MVP

## Status
Accepted

## Date
2026-09-21

## Context
MVP требует persistent storage для sessions, audit, retention.
Production — PostgreSQL 16 + Alembic (ТЗ 11.1).

## Decision
MVP использует **in-memory store**:
- `SessionStore` — verification sessions
- `AuditLog` — append-only с hash chain
- `RetentionStore` — retention items

## Consequences
**Положительные:**
- Быстрый MVP без миграций
- Детерминированные тесты
- Нет зависимости от БД

**Отрицательные:**
- Данные теряются при рестарте
- Не подходит для production
- Ограничение на горизонтальное масштабирование

## Migration path
1. Заменить `SessionStore` на SQLAlchemy + PostgreSQL.
2. Alembic миграции.
3. `RetentionStore` → таблица с индексами.
4. `AuditLog` → append-only таблица с hash chain.

## Alternatives
- SQLite — не подходит для concurrent access.
- Redis — не append-only для audit.
