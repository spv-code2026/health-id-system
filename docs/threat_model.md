# Threat model (MVP)

## Активы
- HealthEvent: медицинские данные
- Reference images и видео: биометрия (не в проекте)
- Audit log: целостность

## Угрозы и меры
| Угроза | Мера |
|--------|------|
| Утечка PII в logs | RedactionFilter, log scan |
| Replay POST | X-Idempotency-Key |
| Несанкционированный доступ к audit | RBAC (auditor/admin) |
| Изменение audit | Append-only + hash chain |
| Future-data leakage в baseline | only measured_at < current |
| Real data в Replit/Git | .gitignore, external_mount, startup check |

## Вне scope MVP
- OIDC/JWT (заглушка через X-Actor-Role)
- Шифрование at-rest (нет persistent storage)
- Rate limiting
- WORM storage для audit
