"""Review Console для identity reviewer (УКЗ-17).

Запуск: streamlit run demo/review_console.py --server.port 8502
"""
from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.contours.identity.session_store import store, VerificationSession
from app.contours.identity.router import DecisionRouter, RouterInput
from uuid import uuid4

st.set_page_config(
    page_title="Identity Review Console — УКЗ-17",
    page_icon="🛡️",
    layout="wide",
)

st.title("🛡️ Identity Review Console")
st.caption(
    "Ручная проверка спорных verification sessions. "
    "Технический результат, не медицинское решение."
)


def _seed_sessions() -> None:
    """Создаёт 4 демо-сессии с разными статусами."""
    store.clear()
    router = DecisionRouter()

    scenarios = [
        {
            "name": "Высокое совпадение",
            "match": 0.85, "pad": "pass", "ref": "ref-A",
            "quality": [{"name": "face_presence", "value": 0.92, "threshold": 0.7,
                         "unit": "ratio", "status": "pass", "calibration_ref": "v0"}],
        },
        {
            "name": "Пограничный match",
            "match": 0.25, "pad": "pass", "ref": "ref-B",
            "quality": [{"name": "face_presence", "value": 0.85, "threshold": 0.7,
                         "unit": "ratio", "status": "pass", "calibration_ref": "v0"}],
        },
        {
            "name": "PAD недоступен",
            "match": 0.85, "pad": "not_evaluable", "ref": "ref-C",
            "quality": [{"name": "face_presence", "value": 0.88, "threshold": 0.7,
                         "unit": "ratio", "status": "pass", "calibration_ref": "v0"}],
        },
        {
            "name": "Низкое качество",
            "match": 0.85, "pad": "pass", "ref": "ref-D",
            "quality": [{"name": "face_presence", "value": 0.30, "threshold": 0.7,
                         "unit": "ratio", "status": "fail", "calibration_ref": "v0"}],
        },
    ]

    for i, sc in enumerate(scenarios):
        s, _ = store.create(
            reference_image_ref=sc["ref"],
            consent_or_legal_basis_ref=f"consent-{i}",
            correlation_ref=f"ukz14-{i}",
            client_context={"device_class": "pak-terminal"},
            idempotency_key=f"demo-{i}",
        )
        routed = router.route(RouterInput(
            quality_checks=sc["quality"],
            match_score=sc["match"],
            pad_status=sc["pad"],
        ))
        # Пишем статус и result через complete()
        store.complete(s.verification_session_id, {
            "verification_session_id": s.verification_session_id,
            "status": routed.status,
            "decision_reason_codes": routed.reason_codes,
            "algorithm_version": "ukz17_v0.1.0",
            "config_snapshot_hash": "sha256:demo",
            "match": {"score": sc["match"], "status": "evaluated",
                      "threshold_profile": "identity_v1_0_31"},
            "liveness": {"status": sc["pad"], "method": "passive_pad_v0"},
            "review_required": routed.review_required,
        })


# Пересоздаём только по кнопке или в первый раз
if "seeded" not in st.session_state:
    _seed_sessions()
    st.session_state["seeded"] = True

st.markdown("---")

# --- Список сессий ---
all_sessions = list(store._by_id.values())

c1, c2, c3, c4 = st.columns(4)
by_status: dict[str, int] = {}
for s in all_sessions:
    by_status[s.status] = by_status.get(s.status, 0) + 1

c1.metric("Всего сессий", len(all_sessions))
c2.metric("manual_review", by_status.get("manual_review", 0))
c3.metric("verified", by_status.get("verified", 0))
c4.metric("not_evaluable", by_status.get("not_evaluable", 0))

if st.button("🔄 Сбросить демо"):
    _seed_sessions()
    st.rerun()

st.markdown("---")
st.subheader("Очередь на ручную проверку")

queue = [s for s in all_sessions if s.status in ("manual_review", "not_evaluable")]

if not queue:
    st.info("Очередь пуста. Все сессии в финальных статусах.")
else:
    for s in queue:
        result = s.result or {}
        reasons = result.get("decision_reason_codes", [])
        with st.expander(
            f"🔍 {s.verification_session_id[:16]}... | "
            f"status=`{s.status}` | reasons={reasons}"
        ):
            col_a, col_b = st.columns([2, 1])

            with col_a:
                st.markdown("**Данные сессии**")
                st.markdown(f"""
- Session ID: `{s.verification_session_id}`
- Статус: **`{s.status}`**
- Причины: `{reasons}`
- Reference: `{s.reference_image_ref}`
- Correlation: `{s.correlation_ref}`
- Created: `{s.created_at[:19]}`
- Completed: `{(s.completed_at or '')[:19]}`
                """)

                match = result.get("match") or {}
                liveness = result.get("liveness") or {}
                st.markdown("**Метрики (без raw media)**")
                st.markdown(f"""
- Match score: `{match.get('score', 'n/a')}`
- Threshold: `{match.get('threshold_profile', 'n/a')}`
- Liveness: `{liveness.get('status', 'n/a')}`
- Algorithm: `{result.get('algorithm_version', 'n/a')}`
- Config hash: `{result.get('config_snapshot_hash', 'n/a')}`
                """)

            with col_b:
                st.markdown("**Решение reviewer**")
                with st.form(f"review_{s.verification_session_id}"):
                    decision = st.selectbox(
                        "Decision",
                        ["confirmed_same", "confirmed_different",
                         "retry_required", "unable_to_decide"],
                        key=f"dec_{s.verification_session_id}",
                    )
                    comment = st.text_area(
                        "Комментарий",
                        key=f"com_{s.verification_session_id}",
                        height=80,
                    )
                    submitted = st.form_submit_button("✅ Применить")

                    if submitted:
                        mapping = {
                            "confirmed_same": "verified",
                            "confirmed_different": "not_verified",
                            "retry_required": "not_evaluable",
                            "unable_to_decide": "not_evaluable",
                        }
                        new_status = mapping[decision]
                        s.status = new_status
                        if s.result:
                            s.result["status"] = new_status
                            s.result["review"] = {
                                "decision": decision,
                                "comment": comment,
                            }
                        st.success(f"Решение: {decision} → `{new_status}`")
                        st.rerun()

st.markdown("---")
st.subheader("Полный список сессий")

import pandas as pd
rows = []
for s in all_sessions:
    r = s.result or {}
    rows.append({
        "session_id": s.verification_session_id[:20] + "...",
        "status": s.status,
        "reason_codes": ",".join(r.get("decision_reason_codes", [])),
        "match_score": (r.get("match") or {}).get("score"),
        "created": s.created_at[:19],
    })
st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

st.markdown("---")
st.caption(
    "⚠️ Решения reviewer — технические (technical verification). "
    "Не формируют медицинский допуск и не влияют на кадровые решения."
)
