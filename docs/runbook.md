# Runbook

## Локальный запуск
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
Открыть http://127.0.0.1:8000/docs

## Тесты
pytest -q

## Проверка health
curl http://127.0.0.1:8000/healthz
curl http://127.0.0.1:8000/ready

## Intake + расчёт
curl -X POST http://127.0.0.1:8000/api/v1/intake/events \
  -H "Content-Type: application/json" \
  -H "X-Idempotency-Key: k1" \
  -H "X-Actor-Id: u1" \
  -d @data/synthetic/event_basic.json

curl -X POST http://127.0.0.1:8000/api/v1/research/calculations \
  -H "Content-Type: application/json" \
  -H "X-Actor-Role: researcher" \
  -d '{"event_id":"11111111-1111-1111-1111-111111111111"}'

## Audit
curl http://127.0.0.1:8000/api/v1/audit-events \
  -H "X-Actor-Role: auditor"

## Replit
Synthetic-only. Реальные данные не загружать.
