# ADR-001: InsightFace buffalo_l как Face Matcher

## Status
Accepted

## Date
2026-09-21

## Context
Для 1:1 verification нужен face matcher adapter. Требования:
- Работа на GPU (RTX 4070 SUPER)
- Промышленная точность
- Открытая лицензия для research
- Поддержка ONNX Runtime

## Decision
Использовать **InsightFace buffalo_l**:
- det_10g.onnx — детекция
- w600k_r50.onnx — recognition (ArcFace, 512-d)
- 1k3d68.onnx / 2d106det.onnx — landmarks
- genderage.onnx — атрибуты

Runtime: onnxruntime-gpu 1.30, CUDA provider.

## Consequences
**Положительные:**
- EER 0.48% на V1 (43 407 genuine, 50 000 impostor)
- ~4.4 сек/видео на GPU
- Открытая лицензия (MIT для research)
- 5-point landmarks для head_pose

**Отрицательные:**
- Single-camera bias в V1
- Не обучалась на данных Медсервис ПМО
- Размер моделей 330 МБ

## Alternatives considered
- ArcFace standalone — требует отдельной детекции
- RetinaFace + ArcFace — сложнее pipeline
- FaceNet — устаревшая
