# V2 Validation Report — PAD (P4)

## Статус
**NOT_EVALUABLE** — нет attack test set.

## Метаданные
- Date: 2026-09-21
- Environment: локальная машина
- Модель: не подключена

## Что нужно для V2
1. Attack-видео: replay (screen), print (photo), 3D mask.
2. Threat model с перечнем атак.
3. Attack protocol: количество, условия съёмки, освещение.
4. Approved infrastructure для обработки attack-материалов.
5. Bona fide набор (уже есть — 2199 видео).

## Запланированные атаки
| Атака | Тип | Статус |
|-------|-----|--------|
| Print photo | 2D | не тестировано |
| Replay screen | 2D | не тестировано |
| Replay video | 2D | не тестировано |
| 3D mask | 3D | не тестировано |
| Partial occlusion | 2D | не тестировано |

## Метрики (когда будут данные)
- APCER (Attack Presentation Classification Error Rate)
- BPCER (Bona Fide Presentation Classification Error Rate)
- ACER (Average)

## Интерфейс
`app/contours/identity/pad_adapter.py` — PadAdapter.
Возвращает PadResult со статусом, метриками и списком непротестированных атак.

## Решение
V2 не может быть закрыт без физического attack test set.
Production claim по PAD запрещён (ТЗ п.5.5).
