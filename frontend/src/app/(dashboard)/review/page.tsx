"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { Loader2 } from "lucide-react";
import { apiFetch, Session } from "@/lib/api";
import { reasonRu } from "@/lib/i18n";

export default function ReviewQueuePage() {
  const [items, setItems] = useState<Session[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    (async () => {
      const [mr, ne] = await Promise.all([
        apiFetch<{ items: Session[] }>(
          "/api/v1/ui/sessions?status=manual_review"
        ),
        apiFetch<{ items: Session[] }>(
          "/api/v1/ui/sessions?status=not_evaluable"
        ),
      ]);
      setItems([...mr.items, ...ne.items]);
      setLoading(false);
    })();
  }, []);

  if (loading)
    return (
      <div className="p-8 flex items-center gap-3 text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin" />
        Загрузка…
      </div>
    );

  return (
    <div className="p-8 space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight text-white">
          Очередь ручной проверки
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          {items.length} сессий ожидают проверки
        </p>
      </div>

      {items.length === 0 ? (
        <div className="glass rounded-xl p-12 text-center text-slate-400">
          Очередь пуста — все сессии обработаны ✨
        </div>
      ) : (
        <div className="space-y-3">
          {items.map((s) => (
            <Link
              key={s.verification_session_id}
              href={`/sessions/${s.verification_session_id}`}
              className="glass rounded-xl p-5 flex items-center justify-between hover:bg-slate-800/30 transition"
            >
              <div className="flex items-center gap-4">
                <div
                  className={
                    s.status === "manual_review"
                      ? "w-2 h-2 rounded-full bg-amber-400"
                      : "w-2 h-2 rounded-full bg-slate-400"
                  }
                />
                <div>
                  <div className="font-mono text-sm text-white">
                    {s.verification_session_id.slice(0, 16)}…
                  </div>
                  <div className="text-xs text-slate-400 mt-1">
                    {s.reason_codes.map(reasonRu).join(", ") || "—"}
                  </div>
                </div>
              </div>
              <div className="flex items-center gap-6">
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
