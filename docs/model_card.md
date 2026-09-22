# Model Card — Face Matcher (P3)

## Идентификация
- Model family: InsightFace
- Model name: buffalo_l
- Library: insightface 2.0
- Runtime: onnxruntime-gpu 1.30.0
- Date: 2026-09-21

## Компоненты
| Модель | Назначение |
|--------|------------|
| det_10g.onnx | Детекция лиц |
| w600k_r50.onnx | Recognition (ArcFace, 512-d) |
| 1k3d68.onnx | 3D landmarks |
| 2d106det.onnx | 2D landmarks |
| genderage.onnx | Пол / возраст |

## Intended use
1:1 verification. НЕ 1:N identification.

## Training data
Публичные датасеты InsightFace. Не обучалась на данных заказчика.

## Evaluation
- V1 report: validation/identity_V0_V3/V1_report.md
- 2199 видео, 22 субъекта
- EER=0.48% at threshold 0.31

## Known failure modes
1. Низкое разрешение (< 480 px короткая сторона)
2. Размытие (Laplacian < 60)
3. Face presence < 0.50
4. Наклон головы

## Deployment constraints
- Не production claim без representative benchmark
- Embeddings не хранятся в MVP
- Raw video ephemeral

## Ограничения
1. Порог 0.31 — research, не production
2. Single-camera bias в V1
3. PAD (P4) не подключён
