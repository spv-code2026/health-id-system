"""Streamlit demo для HEALTH ID Research MVP.

Запуск: streamlit run demo/app.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# Корень проекта в sys.path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.api.schemas.event import HealthEvent
from app.contours.research.engine import HealthIdEngine
from app.contours.research.quality import QualityEngine

DATA_ROOT = Path.home() / "Стажировка" / "datasets" / "health_id"
DEID = DATA_ROOT / "deidentified" / "events"
PARQUET = DATA_ROOT / "deidentified" / "embeddings.parquet"
V1_JSON = DATA_ROOT / "deidentified" / "v1_calibration.json"

st.set_page_config(
    page_title="HEALTH ID Research MVP",
    page_icon="🩺",
    layout="wide",
)

st.title("🩺 HEALTH ID — Research MVP")
st.caption(
    "Исследовательский прототип. Не ставит диагноз, не влияет на допуск к работе."
)

tab1, tab2, tab3, tab4 = st.tabs(
    ["📊 Обзор", "🩸 HEALTH ID", "👤 Face Matching", "📈 Отчёты"]
)

# ============ TAB 1: ОБЗОР ============
with tab1:
    st.header("Что это")

    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Событий здоровья", "2 147")
    col2.metric("Видео", "2 199")
    col3.metric("Субъектов", "22")
    col4.metric("Тестов", "51 ✅")

    st.markdown("---")
    st.subheader("Два независимых контура")

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("### 🩸 HEALTH ID (Модуль B)")
        st.markdown("""
        - Приём health events (Pydantic-схемы)
        - Quality engine (6 проверок)
        - Расчёт descriptive_v0
        - Baseline (median + MAD)
        - Research flags, safety override
        """)
    with c2:
        st.markdown("### 👤 Face Matching (Модуль A)")
        st.markdown("""
        - 1:1 verification (InsightFace buffalo_l)
        - Детекция лиц на GPU (RTX 4070)
        - Quality checks (resolution, face_presence, blur)
        - FAR/FRR калибровка
        - Порог 0.31 (EER 0.48%)
        """)

    st.markdown("---")
    st.subheader("Ключевые результаты")

    st.markdown("""
    | Метрика | Значение |
    |---------|----------|
    | Health ID mean | **0.9704** |
    | 95% CI (cluster bootstrap) | **[0.9311, 0.9875]** |
    | Face matching EER | **0.48%** |
    | TAR@FAR=1e-2 | **99.53%** |
    | Рекомендуемый порог | **0.31** |
    """)

    st.info(
        "⚠️ Production claim запрещён. Single-camera bias. "
        "PAD (P4) — not_evaluable: нет attack set."
    )

# ============ TAB 2: HEALTH ID ============
with tab2:
    st.header("🩸 Расчёт HEALTH ID")

    st.markdown("### Вариант 1: случайное событие из датасета")
    if st.button("🎲 Взять случайное событие"):
        if DEID.exists():
            files = list(DEID.glob("*.json"))
            if files:
                p = random.choice(files)
                raw = json.loads(p.read_text(encoding="utf-8"))
                st.session_state["event"] = raw

    st.markdown("### Вариант 2: свои значения")

    with st.form("manual_event"):
        c1, c2, c3 = st.columns(3)
        hr = c1.number_input("Пульс (bpm)", 30, 200, 72)
        bp_sys = c2.number_input("Давление систолическое (mmHg)", 60, 250, 120)
        bp_dia = c3.number_input("Давление диастолическое (mmHg)", 40, 150, 80)

        c4, c5 = st.columns(2)
        temp = c4.number_input("Температура (°C)", 34.0, 42.0, 36.6, step=0.1)
        spo2 = c5.number_input("SpO2 (%)", 70, 100, 98)

        submitted = st.form_submit_button("🔬 Рассчитать")

        if submitted:
            st.session_state["event"] = {
                "event_id": "11111111-1111-1111-1111-111111111111",
                "event_type": "manual",
                "subject_ref": "demo-subject",
                "event_timestamp": "2026-09-22T12:00:00Z",
                "source": {
                    "system": "demo",
                    "transmission_id": "22222222-2222-2222-2222-222222222222",
                    "schema_version": "1.0",
                },
                "measurements": [
                    {"name": "heart_rate", "value": hr, "unit": "bpm",
                     "protocol_version": "demo", "measured_at": "2026-09-22T12:00:00Z",
                     "quality": {"confidence": 0.95, "artifact_ratio": 0.02}},
                    {"name": "blood_pressure_systolic", "value": bp_sys, "unit": "mmHg",
                     "protocol_version": "demo", "measured_at": "2026-09-22T12:00:00Z",
                     "quality": {"confidence": 0.95, "artifact_ratio": 0.02}},
                    {"name": "blood_pressure_diastolic", "value": bp_dia, "unit": "mmHg",
                     "protocol_version": "demo", "measured_at": "2026-09-22T12:00:00Z",
                     "quality": {"confidence": 0.95, "artifact_ratio": 0.02}},
                    {"name": "temperature", "value": temp, "unit": "celsius",
                     "protocol_version": "demo", "measured_at": "2026-09-22T12:00:00Z",
                     "quality": {"confidence": 0.95, "artifact_ratio": 0.02}},
                    {"name": "spo2", "value": spo2, "unit": "percent",
                     "protocol_version": "demo", "measured_at": "2026-09-22T12:00:00Z",
                     "quality": {"confidence": 0.95, "artifact_ratio": 0.02}},
                ],
            }

    if "event" in st.session_state:
        raw = st.session_state["event"]
        try:
            event = HealthEvent.model_validate(raw)

            qe = QualityEngine()
            he = HealthIdEngine()
            qr = qe.evaluate(event)
            result = he.calculate(event, history=[])

            st.markdown("---")
            st.subheader("Результат")

            c1, c2, c3 = st.columns(3)
            c1.metric("Quality", qr.overall)
            status_label = result.status
            c2.metric("Status", status_label)
            hid = result.health_id
            c3.metric("HEALTH ID", f"{hid:.4f}" if hid is not None else "N/A")

            # Gauge
            if hid is not None:
                fig = go.Figure(go.Indicator(
                    mode="gauge+number",
                    value=hid,
                    domain={"x": [0, 1], "y": [0, 1]},
                    title={"text": "HEALTH ID"},
                    gauge={
                        "axis": {"range": [0, 1]},
                        "bar": {"color": "darkblue"},
                        "steps": [
                            {"range": [0, 0.5], "color": "#ffcccc"},
                            {"range": [0.5, 0.8], "color": "#ffe6cc"},
                            {"range": [0.8, 1.0], "color": "#ccffcc"},
                        ],
                    },
                ))
                fig.update_layout(height=300)
                st.plotly_chart(fig, use_container_width=True)

            # Quality checks
            st.markdown("### Quality checks")
            qdf = pd.DataFrame([c.to_dict() for c in qr.checks])
            st.dataframe(qdf, use_container_width=True, hide_index=True)

            # Safety
            st.markdown("### Safety")
            if result.safety["status"] == "critical":
                st.error(f"⚠️ CRITICAL: {result.safety['flags']}")
            else:
                st.success(f"✅ {result.safety['status']}")

            # Measurements
            st.markdown("### Измерения")
            mdf = pd.DataFrame([
                {"name": m.name, "value": m.value, "unit": m.unit.value}
                for m in event.measurements
            ])
            st.dataframe(mdf, use_container_width=True, hide_index=True)

        except Exception as e:
            st.error(f"Ошибка: {type(e).__name__}: {e}")

# ============ TAB 3: FACE MATCHING ============
with tab3:
    st.header("👤 Face Matching 1:1")

    st.markdown("""
    **Что показывает:**
    - Система сравнивает два видео одного субъекта → **high score**
    - Два видео разных субъектов → **low score**
    - На основе реального датасета (22 субъекта, 2199 видео)
    """)

    if not PARQUET.exists():
        st.warning("Parquet с embeddings не найден. Запустите extract_embeddings.py")
    else:
        df = pd.read_parquet(PARQUET)
        df = df[df["embedding"].notna() & df["subject_ref"].notna()].copy()

        subjects = sorted(df["subject_ref"].unique())

        col1, col2 = st.columns(2)
        with col1:
            st.markdown("### 🟢 Genuine (один субъект)")
            s_genuine = st.selectbox(
                "Субъект", subjects,
                format_func=lambda x: x[:16] + "...",
                key="g_subj",
            )
            sub = df[df["subject_ref"] == s_genuine]
            if len(sub) >= 2 and st.button("Сравнить два видео (genuine)"):
                row1 = sub.sample(1, random_state=random.randint(0, 10000)).iloc[0]
                row2 = sub.drop(row1.name).sample(1, random_state=random.randint(0, 10000)).iloc[0]
                score = float(np.dot(row1["embedding"], row2["embedding"]) / (
                    np.linalg.norm(row1["embedding"]) * np.linalg.norm(row2["embedding"])
                ))
                st.metric("Match score", f"{score:.4f}")
                if score >= 0.31:
                    st.success("✅ verification_pass (порог 0.31)")
                elif score >= 0.20:
                    st.warning("⚠️ manual_review")
                else:
                    st.error("❌ fail")
                st.caption(f"video1: {row1['video_id']}")
                st.caption(f"video2: {row2['video_id']}")

        with col2:
            st.markdown("### 🔴 Impostor (разные субъекты)")
            s1 = st.selectbox("Субъект 1", subjects,
                              format_func=lambda x: x[:16] + "...", key="i1")
            s2 = st.selectbox("Субъект 2", [s for s in subjects if s != s1],
                              format_func=lambda x: x[:16] + "...", key="i2")
            if st.button("Сравнить два видео (impostor)"):
                row1 = df[df["subject_ref"] == s1].sample(1).iloc[0]
                row2 = df[df["subject_ref"] == s2].sample(1).iloc[0]
                score = float(np.dot(row1["embedding"], row2["embedding"]) / (
                    np.linalg.norm(row1["embedding"]) * np.linalg.norm(row2["embedding"])
                ))
                st.metric("Match score", f"{score:.4f}")
                if score >= 0.31:
                    st.error("❌ FALSE MATCH — должно быть ниже порога!")
                elif score >= 0.20:
                    st.warning("⚠️ manual_review")
                else:
                    st.success("✅ fail (правильно — разные люди)")

        st.markdown("---")
        st.markdown("### Распределение scores")
        st.caption("Реальные genuine/impostor scores из V1-калибровки")

        if V1_JSON.exists():
            v1 = json.loads(V1_JSON.read_text(encoding="utf-8"))
            g_mean = v1["genuine"]["mean"]
            i_mean = v1["impostor"]["mean"]

            fig = go.Figure()
            fig.add_trace(go.Bar(
                x=["Genuine", "Impostor"],
                y=[g_mean, i_mean],
                marker_color=["#2ecc71", "#e74c3c"],
                text=[f"{g_mean:.4f}", f"{i_mean:.4f}"],
                textposition="outside",
            ))
            fig.add_hline(
                y=v1["eer"]["threshold"], line_dash="dash",
                annotation_text=f"EER threshold = {v1['eer']['threshold']}",
            )
            fig.update_layout(
                title="Средние scores: Genuine vs Impostor",
                yaxis_title="Cosine similarity",
                height=400,
            )
            st.plotly_chart(fig, use_container_width=True)

# ============ TAB 4: ОТЧЁТЫ ============
with tab4:
    st.header("📈 Validation отчёты")

    st.markdown("### R1 — HEALTH ID на реальных данных")
    st.markdown("""
    | Метрика | Значение |
    |---------|----------|
    | Событий | 2 147 |
    | Субъектов | 22 |
    | Health ID mean | 0.9704 |
    | Median | 1.0000 |
    | Std | 0.0576 |
    | 95% CI | [0.9311, 0.9875] |
    | Critical safety | 0 |
    """)

    if DEID.exists():
        files = list(DEID.glob("*.json"))[:500]
        if files:
            he = HealthIdEngine()
            vals = []
            for p in files:
                try:
                    raw = json.loads(p.read_text(encoding="utf-8"))
                    event = HealthEvent.model_validate(raw)
                    r = he.calculate(event, history=[])
                    if r.health_id is not None:
                        vals.append(r.health_id)
                except Exception:
                    pass

            if vals:
                fig = px.histogram(
                    x=vals, nbins=30,
                    title=f"Распределение HEALTH ID (первые {len(files)} событий)",
                    labels={"x": "Health ID", "y": "Количество"},
                )
                fig.add_vline(x=0.9704, line_dash="dash",
                              annotation_text="mean = 0.9704")
                st.plotly_chart(fig, use_container_width=True)

    st.markdown("---")
    st.markdown("### V1 — Face Matching")

    if V1_JSON.exists():
        v1 = json.loads(V1_JSON.read_text(encoding="utf-8"))
        roc = pd.DataFrame(v1["roc"])

        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=roc["far"], y=roc["tar"],
            mode="lines+markers", name="ROC",
            line={"color": "#3498db", "width": 3},
        ))
        fig.update_layout(
            title="ROC — TAR vs FAR",
            xaxis_title="FAR (False Accept Rate)",
            yaxis_title="TAR (True Accept Rate)",
            xaxis_type="log",
            height=500,
        )
        st.plotly_chart(fig, use_container_width=True)

        st.markdown(f"""
        | Порог | FAR | FRR | TAR |
        |-------|-----|-----|-----|
        | FAR≤1e-1 | {v1['thresholds']['far_0.1']['far']:.4f} | {v1['thresholds']['far_0.1']['frr']:.4f} | {v1['thresholds']['far_0.1']['tar']:.4f} |
        | FAR≤1e-2 | {v1['thresholds']['far_0.01']['far']:.4f} | {v1['thresholds']['far_0.01']['frr']:.4f} | {v1['thresholds']['far_0.01']['tar']:.4f} |
        | FAR≤1e-3 | {v1['thresholds']['far_0.001']['far']:.4f} | {v1['thresholds']['far_0.001']['frr']:.4f} | {v1['thresholds']['far_0.001']['tar']:.4f} |

        **EER = {v1['eer']['far']:.4f} at threshold {v1['eer']['threshold']}**
        """)

    st.markdown("---")
    st.markdown("### Ограничения")

    st.warning("""
    **Честно о проекте:**
    - PAD (P4) — not_evaluable: нет attack set
    - Single-camera bias: все видео с одной камеры
    - 22 субъекта — не генеральная совокупность
    - Production claim запрещён без representative benchmark
    """)

