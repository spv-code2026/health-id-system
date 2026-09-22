# Data contracts

## HealthEvent (вход)
Поля: event_id, event_type, subject_ref, event_timestamp, source, measurements[].

## Measurement
Поля: name, value, unit, protocol_version, measured_at, quality.

## QualityReport (выход quality engine)
overall, checks[], actionable_flags[], exclusion_flags[], profile_version.

## CalcResult (выход HEALTH ID)
status, research_profile, algorithm_version, health_id,
completeness, safety, research_flags[], effective_weights, evidence,
disclaimer.

## Errors
{status:"rejected", reason_code, detail}

## Audit event
actor, action, resource, result, timestamp, trace_id, detail.
