# V0 Technical Report — Identity Verification

## Метаданные
- Algorithm version: не зафиксирована (нет reference images)
- Environment: synthetic-only
- Reviewer: <наставник>
- Date: <YYYY-MM-DD>

## Цель V0
Проверить декодирование, quality checks, API и воспроизводимость
без заявления о надёжности.

## Данные
- Representative benchmark для 1:1 face matching: **отсутствует**
- Reference images: **не предоставлены**
- PAD attack protocol: **не предоставлен**

## Результат
- V1 (Matching): **not_evaluable** — нет reference images.
- V2 (PAD): **not_evaluable** — нет attack-видео и протокола.
- V3 (Operational): **not_evaluable** — нет approval на реальные данные.

## Получены от заказчика (см. datasets/health_id/)
- 2147 объектов ПМО, 2197 видео (без reference images)
- Метаданные: object_id, video_filename, status, page_url
- Нет: subject_ref, timestamp, измерений

## Что нужно для V1/V2
1. Reference images для части videos (эталон — видео).
2. Attack-видео (replay, presentation attack) для PAD.
3. Письменное основание обработки (consent_or_legal_basis_ref).
4. Approved infrastructure для обработки реальных данных.

## Решение
V0 закрыт как технический. V1/V2/V3 — заблокированы до
получения reference images и consent.
