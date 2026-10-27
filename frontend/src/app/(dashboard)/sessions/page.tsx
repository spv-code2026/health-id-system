"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2, Search } from "lucide-react";
import { apiFetch, Session } from "@/lib/api";
import { STATUS_COLORS, STATUS_RU, reasonRu } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export default function SessionsPage() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState<string>("");

  async function load() {
    setLoading(true);
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (statusFilter) params.set("status", statusFilter);
    try {
      const res = await apiFetch<{ items: Session[]; total: number }>(
        `/api/v1/ui/sessions?${params}`
      );
      setSessions(res.items);
      setTotal(res.total);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [statusFilter]);

  return (
    <div className="p-8 space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight text-white">
          Сессии верификации
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Всего: {total}
        </p>
      </div>

      <div className="flex flex-wrap items-center gap-3">
        <div className="relative flex-1 min-w-[240px] max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-500" />
          <input
            type="text"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && load()}
            placeholder="Поиск по ID сессии…"
            className="w-full pl-10 pr-4 py-2.5 rounded-lg bg-slate-950 border border-slate-800 focus:border-blue-500 focus:outline-none text-sm text-white"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-4 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white"
        >
          <option value="">Все статусы</option>
          <option value="verified">Подтверждено</option>
          <option value="manual_review">Ручная проверка</option>
          <option value="not_verified">Не подтверждено</option>
          <option value="not_evaluable">Не оценено</option>
        </select>
        <button
          onClick={load}
          className="px-4 py-2.5 rounded-lg bg-blue-500 text-white text-sm font-medium hover:bg-blue-600"
        >
          Применить
        </button>
      </div>

      <div className="glass rounded-xl overflow-hidden">
        {loading ? (
          <div className="p-12 flex justify-center">
            <Loader2 className="w-6 h-6 animate-spin text-slate-400" />
          </div>
        ) : sessions.length === 0 ? (
          <div className="p-12 text-center text-slate-400">
            Нет сессий. Загрузите демо на Панели.
          </div>
        ) : (
          <table className="w-full">
            <thead>
              <tr className="border-b border-slate-800 text-xs uppercase tracking-wider text-slate-500">
                <th className="text-left p-4">ID сессии</th>
                <th className="text-left p-4">Статус</th>
                <th className="text-left p-4">Причины</th>
                <th className="text-right p-4">Совпадение</th>
                <th className="text-left p-4">Создана</th>
                <th className="p-4"></th>
              </tr>
            </thead>
            <tbody>
              {sessions.map((s) => (
                <tr
                  key={s.verification_session_id}
                  className="border-b border-slate-800/50 hover:bg-slate-800/30 transition"
                >
                  <td className="p-4 font-mono text-xs text-slate-300">
                    {s.verification_session_id.slice(0, 16)}…
                  </td>
                  <td className="p-4">
                    <span
                      className={cn(
                        "px-2.5 py-1 rounded-md border text-xs font-medium",
                        STATUS_COLORS[s.status] || ""
                      )}
                    >
                      {STATUS_RU[s.status] || s.status}
                    </span>
                  </td>
                  <td className="p-4 text-xs text-slate-400">
                    {s.reason_codes.length > 0
                      ? s.reason_codes.map(reasonRu).join(", ")
                      : "—"}
                  </td>
                  <td className="p-4 text-right font-mono text-sm text-white">
                    {s.match_score != null ? s.match_score.toFixed(3) : "—"}
                  </td>
                  <td className="p-4 text-xs text-slate-400">
                    {new Date(s.created_at).toLocaleString("ru-RU")}
                  </td>
                  <td className="p-4 text-right">
                    <Link
                      href={`/sessions/${s.verification_session_id}`}
                      className="text-xs text-blue-400 hover:underline"
                    >
                      Открыть →
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>
    </div>
  );
}
