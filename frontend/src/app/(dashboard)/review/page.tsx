"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2, RefreshCw } from "lucide-react";
import { apiFetch, Session } from "@/lib/api";
import { STATUS_COLORS, STATUS_RU, pluralRu, reasonRu } from "@/lib/i18n";
import { cn } from "@/lib/utils";

export default function ReviewQueuePage() {
  const [items, setItems] = useState<Session[]>([]);
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const [mr, ne] = await Promise.all([
        apiFetch<{ items: Session[] }>("/api/v1/ui/sessions?status=manual_review"),
        apiFetch<{ items: Session[] }>("/api/v1/ui/sessions?status=not_evaluable"),
      ]);
      setItems([...mr.items, ...ne.items]);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  if (loading) {
    return (
      <div className="p-8 flex items-center gap-3 text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin" />
        Загрузка…
      </div>
    );
  }

  return (
    <div className="p-8 space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">
            Очередь ручной проверки
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            {items.length}{" "}
            {pluralRu(items.length, "сессия ожидает", "сессии ожидают", "сессий ожидают")}{" "}
            проверки
          </p>
        </div>
        <button
          onClick={load}
          className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-sm text-slate-300 flex items-center gap-2"
        >
          <RefreshCw className="w-4 h-4" /> Обновить
        </button>
      </div>

      {items.length === 0 ? (
        <div className="glass rounded-xl p-12 text-center text-slate-400">
          Очередь пуста — все сессии обработаны
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((s) => (
            <Link
              key={s.verification_session_id}
              href={`/sessions/${s.verification_session_id}`}
              className="glass rounded-xl p-5 flex items-center justify-between gap-4 hover:bg-slate-800/30 transition"
            >
              <div className="flex items-center gap-4 min-w-0">
                <div
                  className={cn(
                    "w-2.5 h-2.5 rounded-full shrink-0",
                    s.status === "manual_review" ? "bg-amber-400" : "bg-slate-400"
                  )}
                />
                <div className="min-w-0">
                  <div className="flex items-center gap-2.5">
                    <span className="font-mono text-sm text-white">
                      {s.verification_session_id.slice(0, 16)}…
                    </span>
                    <span
                      className={cn(
                        "px-2 py-0.5 rounded border text-xs",
                        STATUS_COLORS[s.status] || ""
                      )}
                    >
                      {STATUS_RU[s.status] || s.status}
                    </span>
                  </div>
                  <div className="text-xs text-slate-400 mt-1 truncate">
                    {s.reason_codes.map(reasonRu).join(", ") || "—"} ·{" "}
                    {new Date(s.created_at).toLocaleString("ru-RU")}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-6 shrink-0">
                <div className="text-right">
                  <div className="text-xs text-slate-500">Совпадение</div>
                  <div className="font-mono text-sm text-white">
                    {s.match_score?.toFixed(3) ?? "—"}
                  </div>
                </div>
                <span className="text-blue-400 text-sm">Открыть →</span>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
