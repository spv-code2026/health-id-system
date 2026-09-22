# HEALTH ID System — Research MVP

## Что это
Исследовательский MVP комплекса HEALTH ID:
- приём health events (Pydantic-схемы, дедупликация)
- quality engine (6 проверок)
- расчёт HEALTH ID (descriptive_v0)
- baseline (median+MAD), research flags, safety override
- 1:1 face verification (InsightFace buffalo_l, CUDA)
- audit log с hash-chain

Не является медицинским изделием. Не ставит диагноз.
Не влияет на допуск к работе.

## Установка
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"

# CUDA libs (для GPU)
pip install --index-url https://pypi.nvidia.com \
  nvidia-cuda-runtime nvidia-cublas nvidia-cuda-nvrtc \
  nvidia-cufft nvidia-cudnn-cu13 nvidia-curand

## Запуск
uvicorn app.main:app --reload --port 8000
http://127.0.0.1:8000/docs

## Тесты
pytest -q

## Артефакты
- validation/health_R0_R4/R0_report.md
- validation/health_R0_R4/R1_report.md
- validation/identity_V0_V3/V0_report.md
- validation/identity_V0_V3/V1_report.md
- validation/identity_V0_V3/V2_report.md
- docs/algorithm_card.md
- docs/model_card.md
- docs/data_dictionary.md
- docs/architecture.md
- docs/threat_model.md
- docs/runbook.md
- docs/known_limitations.md

## Scripts
- scripts/deidentify.py — деперсонализация
- scripts/verify_deidentified.py — проверка на ПДн
- scripts/extract_embeddings.py — batch embeddings
- scripts/v1_calibration.py — FAR/FRR

## Ограничения
1. Synthetic-only в Replit.
2. Реальные данные — только в approved infra.
3. PAD не реализован (нет attack set).
4. Single-camera bias в V1.
5. Production claim запрещён.
