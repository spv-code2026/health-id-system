"use client";

import { FileText, Scale, Database, Shield } from "lucide-react";

const ADRS = [
  {
    id: "ADR-001",
    title: "InsightFace buffalo_l",
    desc: "Выбор face matcher на основе EER 0.48% и открытой лицензии",
  },
  {
    id: "ADR-002",
    title: "Порог 0.31 (не 0.62)",
    desc: "Калибровка по V1: EER при 0.31, при 0.62 — высокий FRR",
  },
  {
    id: "ADR-003",
    title: "Двухуровневый multiple_faces",
    desc: "На реальных видео 30-50% кадров с 2+ лицами, warn 0.50 / fail 0.70",
  },
  {
    id: "ADR-004",
    title: "In-memory хранилище для MVP",
    desc: "В production → PostgreSQL + Alembic",
  },
];

const REPORTS = [
  {
    id: "V0",
    title: "Техническая",
    status: "pass",
    desc: "Детерминизм, anti-leak, contract tests",
  },
  {
    id: "V1",
    title: "Сопоставление",
    status: "pass",
    desc: "EER 0.48%, TAR@FAR=1e-2 99.53%",
  },
  {
    id: "V2",
    title: "PAD",
    status: "not_evaluable",
    desc: "Нет набора атак",
  },
  {
    id: "V3",
    title: "Эксплуатация",
    status: "pass",
    desc: "30 видео, latency p50 3.58s",
  },
];

export default function GovernancePage() {
  return (
    <div className="p-8 space-y-8 max-w-5xl">
      <div>
        <h1 className="text-3xl font-bold tracking-tight text-white">
          Документация и управление
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Решения, отчёты и карточки моделей
        </p>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card icon={Scale} title="Карточка алгоритма">
          <p><b>Версия:</b> ukz17_v0.1.0</p>
          <p><b>Назначение:</b> 1:1 верификация при ПрМО</p>
          <p><b>Вне scope:</b> 1:N, медицина, кадровые решения</p>
        </Card>

        <Card icon={Shield} title="Карточка модели">
          <p><b>Модель:</b> InsightFace buffalo_l</p>
          <p><b>Обучение:</b> публичные датасеты (MS1M, VGGFace2)</p>
          <p><b>Runtime:</b> onnxruntime-gpu 1.30, CUDA</p>
        </Card>

        <Card icon={Database} title="Карточка датасета">
          <p><b>Источник:</b> Медсервис ПМО (2025–2026)</p>
          <p><b>Объём:</b> 2147 событий, 2199 видео</p>
          <p><b>Ограничения:</b> одна камера, 22 субъекта</p>
        </Card>

        <Card icon={FileText} title="Отчёты валидации">
          <p>V0–V3 — см. ниже</p>
        </Card>
      </div>

      <div>
        <h2 className="text-xl font-semibold text-white mb-4">
          Архитектурные решения (ADR)
        </h2>
        <div className="space-y-3">
          {ADRS.map((a) => (
            <div key={a.id} className="glass rounded-xl p-5">
              <div className="text-xs text-blue-400 font-mono">{a.id}</div>
              <div className="font-semibold text-white mt-1">{a.title}</div>
              <div className="text-sm text-slate-400 mt-1">{a.desc}</div>
            </div>
          ))}
        </div>
      </div>

      <div>
        <h2 className="text-xl font-semibold text-white mb-4">
          Отчёты валидации
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {REPORTS.map((r) => (
            <div key={r.id} className="glass rounded-xl p-5">
              <div className="flex items-center justify-between mb-2">
                <div className="font-mono text-sm text-blue-400">{r.id}</div>
                <span
                  className={
                    r.status === "pass"
                      ? "px-2 py-0.5 rounded text-xs bg-emerald-500/10 text-emerald-400"
                      : "px-2 py-0.5 rounded text-xs bg-slate-500/10 text-slate-400"
                  }
                >
                  {r.status === "pass" ? "пройден" : "не оценён"}
                </span>
              </div>
              <div className="font-semibold text-white">{r.title}</div>
              <div className="text-xs text-slate-400 mt-1">{r.desc}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function Card({
  icon: Icon,
  title,
  children,
}: {
  icon: any;
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="glass rounded-xl p-5">
      <div className="flex items-center gap-2 mb-3">
        <Icon className="w-4 h-4 text-blue-400" />
        <h3 className="font-semibold text-white">{title}</h3>
      </div>
      <div className="text-sm text-slate-400 space-y-1">{children}</div>
    </div>
  );
}
