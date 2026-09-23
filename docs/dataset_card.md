# Dataset Card — UKZ-17 (Верификация личности при ПрМО)

## Идентификация
- **Название:** Медсервис ПМО — выгрузка 2025–2026
- **Источник:** Заказчик (Google Drive, 7 ссылок)
- **Дата получения:** 2026-09-16
- **Объём:** 2147 событий, 2199 видео (1 GB)
- **Период:** 2025-03-25 — 2026-03-25

## Категории данных
| Категория | Есть | Объём | Заметки |
|-----------|------|-------|---------|
| Reference set | ❌ | 0 | Не предоставлено |
| Genuine pairs | ✅ | 43407 | Video-vs-video, один subject |
| Impostor pairs | ✅ | 50000 | Разные subjects |
| Operational conditions | ⚠️ | — | Только одна камера |
| PAD attacks | ❌ | 0 | Не предоставлено |
| Manual-review cases | ✅ | — | Из quality/routing |
| Device metadata | ⚠️ | Минимум | Только разрешение/кодек |

## Характеристики видео
- Разрешение: 480×640, 480×1080
- FPS: 30
- Длительность: 30–90 сек
- Кодек: H.264

## Разметка
| Поле | Источник | Качество |
|------|----------|----------|
| subject_ref | HMAC(табельный номер) | ✅ |
| object_id | Из имени файла | ✅ |
| pair_label | Автоматически (same/different) | ✅ |
| attack_type | — | ❌ |
| capture_condition | Ограниченно | ⚠️ |
| quality_label | Автоматически (quality engine) | ✅ |
| review_label | Ручной (MVP) | ⚠️ |

## Разделение
- **Worker-disjoint split:** 70/30 (seed=42)
- **Calibration/test:** V1 calibration в `v1_calibration.json`
- **Leakage:** Проверено, overlap = 0

## Ограничения
1. **Single-camera bias** — все видео с одной камеры.
2. **22 субъекта** — не генеральная совокупность.
3. **Нет reference images** — comparison video-vs-video.
4. **Нет PAD attacks** — невозможно V2.
5. **Нет cross-condition** — нет разных устройств.
6. **Только hBody группа** для HEALTH ID.

## Правовые и этические аспекты
- **Основание обработки:** consent_or_legal_basis_ref (требуется письменно)
- **Оператор данных:** Заказчик
- **Обработчик:** Стажёр (локально)
- **Хранение:** вне Git, ephemeral processing
- **Псевдонимизация:** HMAC-SHA256(табельный номер)
- **Mapping vault:** отдельно, chmod 600

## Privacy
- Реальные данные **НЕ** попадают в Git, Replit, обычные логи.
- **Не входят в репозиторий:** videos, mapping.csv, .hmac_key.
- **В репозитории:** только synthetic fixtures.

## Retention
| Данные | Срок |
|--------|------|
| Raw JSON | До завершения проекта |
| Videos | До завершения проекта |
| Embeddings | До завершения проекта |
| Mapping | До завершения проекта |
| Audit log | Append-only |

## Контакты
- **Владелец данных:** Заказчик
- **Ответственный:** <наставник>
