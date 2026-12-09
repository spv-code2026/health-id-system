"use client";

import { useCallback, useEffect, useState } from "react";
import {
  FileText, Scale, Database, Shield, Trash2, History, Loader2, RefreshCw,
} from "lucide-react";
import { apiFetch, AuditEvent } from "@/lib/api";

type LiveConfig = {
  algorithm_version: string;
  quality_profile: string;
  config_snapshot_hash?: string;
  match_threshold: number;
  face_presence_warn: number;
  face_presence_fail: number;
  multiple_faces_warn: number;
  multiple_faces_fail: number;
  blur_threshold: number;
  lighting_min: number;
  lighting_max: number;
  occlusion_max: number;
};

type RetentionStatus = {
  total: number;
  deleted: number;
  by_class: Record<string, number>;
};

type ValidationReport = {
  path: string;
  name: string;
  group: string;
  content: string;
};

const ADRS = [
  {
    id: "ADR-001",
    title: "OpenCV YuNet (MIT) + SFace (Apache 2.0)",
    desc: "Выбор face matcher на основе EER 0.48% и открытой лицензии",
  },
  {
    id: "ADR-002",
    title: "Порог 0.45 для SFace (коммерчески чистый стек)",
    desc: "Откалибровано на реальном архиве ПрМО: чистый зазор между своим (min 0.55) и чужим (max 0.39)",
  },
  {
    id: "ADR-003",
    title: "Двухуровневый multiple_faces",
    desc: "На реальных видео 30–50% кадров с 2+ лицами, warn 0.50 / fail 0.70",
  },
  {
    id: "ADR-004",
    title: "PostgreSQL + Alembic (Audit Hash-Chain и 24ч TTL)",
    desc: "Сессии, append-only аудит (SHA-256 chain), retention и временный буфер 24ч хранятся в PostgreSQL",
  },
];

const SUMMARY_REPORTS = [
  { id: "V0", title: "Техническая", status: "pass", desc: "Детерминизм, anti-leak, contract tests" },
  { id: "V1", title: "Сопоставление", status: "pass", desc: "EER 0.48%, TAR@FAR=1e-2 99.53%" },
  { id: "V2", title: "PAD", status: "not_evaluable", desc: "Нет набора атак" },
  { id: "V3", title: "Эксплуатация", status: "pass", desc: "30 видео, latency p50 3.58s" },
];

export default function GovernancePage() {
  const [role, setRole] = useState("");
  const [cfg, setCfg] = useState<LiveConfig | null>(null);
  const [retention, setRetention] = useState<RetentionStatus | null>(null);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [reports, setReports] = useState<ValidationReport[]>([]);
  const [cleanupMsg, setCleanupMsg] = useState("");
  const [cleaning, setCleaning] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    const currentRole =
      typeof window !== "undefined" ? localStorage.getItem("ukz17_role") || "" : "";
    setRole(currentRole);

    const [cfgRes, repRes, retRes, audRes] = await Promise.allSettled([
      apiFetch<LiveConfig>("/api/v1/ui/config"),
      apiFetch<{ reports: ValidationReport[] }>("/api/v1/ui/reports"),
      apiFetch<RetentionStatus>("/api/v1/ui/retention"),
      ["admin", "auditor", "identity_reviewer"].includes(currentRole)
        ? apiFetch<AuditEvent[]>("/api/v1/ui/audit?limit=25")
        : Promise.resolve([]),
    ]);

    if (cfgRes.status === "fulfilled") setCfg(cfgRes.value);
    if (repRes.status === "fulfilled") setReports(repRes.value.reports || []);
    if (retRes.status === "fulfilled") setRetention(retRes.value);
    if (audRes.status === "fulfilled") setAuditEvents(audRes.value || []);
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function runCleanup() {
    setCleaning(true);
    setCleanupMsg("");
    try {
      const res = await apiFetch<{ deleted_count: number; checked_count: number }>(
        "/api/v1/ui/retention/cleanup",
        { method: "POST" }
      );
      setCleanupMsg(`Проверено: ${res.checked_count}, удалено просроченных: ${res.deleted_count}`);
      await load();
    } catch (e: any) {
      setCleanupMsg(`Ошибка: ${e.message}`);
    } finally {
      setCleaning(false);
    }
  }

  return (
    <div className="p-8 space-y-8 max-w-6xl">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">
            Документация и управление
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Конфигурация порогов, политика хранения (retention), аудит и отчёты валидации
          </p>
        </div>
        <button
          onClick={load}
          className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-sm text-slate-300 flex items-center gap-2"
        >
          <RefreshCw className="w-4 h-4" /> Обновить
        </button>
      </div>

      {loading && (
        <div className="flex items-center gap-2 text-sm text-slate-400">
          <Loader2 className="w-4 h-4 animate-spin" /> Загрузка live-конфигурации…
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <Card icon={Scale} title="Карточка алгоритма (live)">
          <p><b>Версия:</b> {cfg?.algorithm_version || "face_yunet_sface_v1"}</p>
          <p><b>Профиль качества:</b> {cfg?.quality_profile || "identity_v1"}</p>
          <p><b>Порог 1:1 (EER):</b> {cfg?.match_threshold ?? 0.45}</p>
          {cfg?.config_snapshot_hash && (
            <p className="font-mono text-xs text-slate-500 pt-1">
              Hash: {cfg.config_snapshot_hash.slice(0, 16)}…
            </p>
          )}
        </Card>

        <Card icon={Shield} title="Карточка модели">
          <p><b>Модель:</b> OpenCV YuNet (MIT) + SFace (Apache 2.0)</p>
          <p><b>Режим:</b> строго 1:1 верификация (1:N отключён по ТЗ §1.3)</p>
          <p><b>Runtime:</b> OpenCV DNN 5.0 (Apache 2.0, коммерческое использование без ограничений)</p>
        </Card>

        <Card icon={Database} title="Политика хранения (Retention)">
          <p><b>Raw video / embeddings:</b> 0 часов (удаляются сразу)</p>
          <p><b>Буфер ручного разбора:</b> 24 часа (только JPEG-превью)</p>
          <p><b>Audit log:</b> append-only SHA-256 hash-chain</p>
          {retention && (
            <div className="pt-2 flex flex-wrap items-center gap-2 text-xs">
              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200">
                Всего записей: {retention.total}
              </span>
              <span className="px-2 py-0.5 rounded bg-slate-800 text-slate-200">
                Удалено: {retention.deleted}
              </span>
              {Object.entries(retention.by_class).map(([cls, cnt]) => (
                <span key={cls} className="px-2 py-0.5 rounded bg-blue-500/10 text-blue-300 font-mono">
                  {cls}: {cnt}
                </span>
              ))}
            </div>
          )}
          {role === "admin" && (
            <div className="pt-3 flex items-center gap-3">
              <button
                onClick={runCleanup}
                disabled={cleaning}
                className="px-3 py-1.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 hover:bg-red-500/20 text-xs font-medium flex items-center gap-1.5 disabled:opacity-50"
              >
                <Trash2 className="w-3.5 h-3.5" />
                {cleaning ? "Очистка…" : "Очистить просроченные (TTL)"}
              </button>
              {cleanupMsg && <span className="text-xs text-emerald-400">{cleanupMsg}</span>}
            </div>
          )}
        </Card>

        <Card icon={FileText} title="Параметры качества (live)">
          {cfg ? (
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
              <span>Face presence: warn {cfg.face_presence_warn} / fail {cfg.face_presence_fail}</span>
              <span>Multi-faces: warn {cfg.multiple_faces_warn} / fail {cfg.multiple_faces_fail}</span>
              <span>Blur min: {cfg.blur_threshold}</span>
              <span>Occlusion max: {cfg.occlusion_max}</span>
              <span>Lighting: {cfg.lighting_min}–{cfg.lighting_max}</span>
            </div>
          ) : (
            <p>Загружается…</p>
          )}
        </Card>
      </div>

      <div>
        <h2 className="text-xl font-semibold text-white mb-4">
          Архитектурные решения (ADR)
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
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
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mb-4">
          {SUMMARY_REPORTS.map((r) => (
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
        {reports.length > 0 && (
          <div className="space-y-2">
            {reports.map((rep) => (
              <details key={rep.path} className="glass rounded-xl p-4">
                <summary className="cursor-pointer text-sm font-medium text-white">
                  {rep.group}/{rep.name}.md
                </summary>
                <pre className="mt-3 p-3 rounded bg-slate-950 border border-slate-800 text-xs text-slate-300 overflow-auto max-h-72 whitespace-pre-wrap">
                  {rep.content}
                </pre>
              </details>
            ))}
          </div>
        )}
      </div>

      {auditEvents.length > 0 && (
        <div>
          <h2 className="text-xl font-semibold text-white mb-4 flex items-center gap-2">
            <History className="w-5 h-5 text-blue-400" />
            Журнал аудита (PostgreSQL, последние {auditEvents.length})
          </h2>
          <div className="glass rounded-xl overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-900/80 text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="px-4 py-3">Время</th>
                    <th className="px-4 py-3">Актор</th>
                    <th className="px-4 py-3">Действие</th>
                    <th className="px-4 py-3">Ресурс</th>
                    <th className="px-4 py-3">Результат</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/60">
                  {auditEvents.map((ev, idx) => (
                    <tr key={`${ev.trace_id}-${idx}`} className="hover:bg-slate-800/30">
                      <td className="px-4 py-2.5 text-slate-400 whitespace-nowrap">
                        {new Date(ev.timestamp).toLocaleString("ru-RU")}
                      </td>
                      <td className="px-4 py-2.5 font-mono text-slate-200">{ev.actor}</td>
                      <td className="px-4 py-2.5 font-mono text-blue-300">{ev.action}</td>
                      <td className="px-4 py-2.5 font-mono text-slate-400">{ev.resource}</td>
                      <td className="px-4 py-2.5 text-emerald-400">{ev.result}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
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
