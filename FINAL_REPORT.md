# HEALTH ID Research MVP — Финальный отчёт

**Автор:** <стажёр>
**Дата:** 2026-09-22
**Версия:** 0.2.0
**Статус:** MVP завершён; V2 (PAD) и R2-R4 — заблокированы

---

## 1. Что сделано

### Артефакты кода
| Пакет | Результат | Статус |
|-------|-----------|--------|
| P0 | Skeleton, /healthz, /ready, JSON-логи | ✅ |
| P1 | Pydantic-схемы, intake, дедупликация | ✅ |
| P2 | Quality engine (6 проверок) | ✅ |
| P3 | Face matching 1:1 + V1 report | ✅ |
| P4 | PAD adapter + V2 report | ⚠️ not_evaluable |
| P5 | HEALTH ID engine + baseline + flags | ✅ |
| P6 | API, RBAC, audit (hash-chain), redaction | ✅ |
| P7 | Validation, docs, governance | ✅ |

### Тесты
- **48 passed** (unit + integration + security + determinism)
- 0 failed, 0 errors

### Validation reports
| Отчёт | Статус | Ключевое |
|-------|--------|----------|
| R0 | ✅ Пройден | Детерминизм, anti-leak |
| R1 | ✅ Пройден | 2147 событий, 22 субъекта, mean=0.9704, CI [0.9311, 0.9875] |
| V0 | ✅ Пройден | Technical, без claim о надёжности |
| V1 | ✅ Пройден | EER=0.48%, TAR@FAR=1e-2=99.53% |
| V2 | ⚠️ not_evaluable | Нет attack test set |

### Governance
- Algorithm card (descriptive_v0.1.0)
- Model card (InsightFace buffalo_l)
- Data dictionary (events + video + mapping vault)

---

## 2. Ключевые находки

### R1 (Health ID на реальных данных)
- 2147 событий, 22 субъекта, период 2025-03 — 2026-03
- 100% coverage по 4 признакам (heart_rate, BP sys/dia, temperature)
- Health ID: mean=0.9704, median=1.0, std=0.0576
- Critical safety flags: 0
- Worker-disjoint split: overlap=0, mean train 0.9739 vs test 0.9623
- Cluster-aware 95% CI (bootstrap по subject_ref): [0.9311, 0.9875]

### V1 (Face matching на реальных видео)
- 2199 видео, 22 субъекта
- Quality: 93% pass, 6.6% warning, 0.4% fail
- Genuine pairs: 43 407, mean=0.8303
- Impostor pairs: 50 000, mean=0.0769
- **EER=0.48% at threshold 0.31**
- TAR@FAR=1e-2 = 99.53% (threshold 0.28)
- TAR@FAR=1e-3 = 83.10% (threshold 0.76)

### Важное открытие по порогу
ТЗ п.5.6 предлагает стартовый порог 0.62. На реальных данных:
- EER при **0.31**, не 0.62
- Порог 0.62 → высокий FRR (не оптимален)
- Рекомендуемый рабочий диапазон: **0.28–0.35**

### Single-camera bias
Все видео с одной камеры, стабильные условия. Это **inflates accuracy** —
модель может использовать не только лицо, но и контекст. V1 —
research baseline, не production.

---

## 3. Ограничения (честные)

1. **PAD (P4) не реализован** — нет attack set.
2. **Single-camera bias** в V1 — не representative benchmark.
3. **22 субъекта** — не генеральная совокупность.
4. **Нет reference images** — V1 = video-vs-video, не video-vs-photo.
5. **hMental/hSocial** не подключены.
6. **Normal ranges** — исследовательские гипотезы.
7. **In-memory store** — нет persistent storage.
8. **Auth** — через заголовки, не OIDC/JWT.

---

## 4. Что нужно от заказчика

1. **Attack-видео** (replay, print, 3D mask) для P4.
2. **Reference images** для реальной 1:1 (video-vs-photo).
3. **Cross-camera / cross-condition** данные для честного V1.
4. **Clinical protocol** для R2-R4.
5. **Approved infrastructure** для production-обработки.
6. **Письменное подтверждение** `consent_or_legal_basis_ref`.

---

## 5. Соответствие ТЗ

| Требование ТЗ | Выполнено |
|---------------|-----------|
| Pydantic-схемы + contract tests | ✅ |
| Idempotency | ✅ |
| Reason codes | ✅ |
| Quality engine (metric/value/threshold/unit/status) | ✅ |
| Baseline (median+MAD, anti-leak) | ✅ |
| Safety override | ✅ |
| not_evaluable ≠ mismatch | ✅ |
| 1:1 face matching | ✅ |
| FAR/FRR отчёт | ✅ |
| PAD | ⚠️ not_evaluable |
| Audit (actor/action/resource/result/timestamp/trace_id) | ✅ |
| RBAC | ✅ |
| Redaction | ✅ |
| Governance пакет | ✅ |
| Replit synthetic-only | ✅ |
| Real data — approved infra | ✅ |

---

## 6. Что дальше

### Ближайшие шаги (при наличии данных)
1. P4: подключить PAD модель + attack protocol → V2 report
2. V1+: cross-camera валидация → production threshold
3. R2: external validation на независимом наборе

### Долгосрочно
- OIDC/JWT вместо X-Actor-Role
- PostgreSQL + Alembic
- Rate limiting, SBOM, container scan
- Drift monitoring (schema/missingness/distribution)
- WORM storage для audit

---

## 7. Резюме

MVP реализован полностью для доступных данных.
V1 и R1 показывают **стабильные и воспроизводимые** результаты.
PAD и external validation — **заблокированы** до получения данных от заказчика.
**Production claim запрещён** — результаты research-only.
