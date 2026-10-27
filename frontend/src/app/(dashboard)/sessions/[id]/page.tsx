"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Loader2, Fingerprint, Camera } from "lucide-react";
import { apiFetch } from "@/lib/api";
import {
  STATUS_COLORS,
  STATUS_RU,
  reasonRu,
  QUALITY_NAMES_RU,
} from "@/lib/i18n";
import { cn } from "@/lib/utils";

type Detail = {
  verification_session_id: string;
  status: string;
  result: any;
  review_id: string | null;
  created_at: string;
  completed_at: string | null;
  trace_id: string;
};

function SessionDetailContent() {
  const params = useParams();
  const router = useRouter();
  const sid = String(params.id);
  const [data, setData] = useState<Detail | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<Detail>(`/api/v1/verification/sessions/${sid}`)
      .then(setData)
      .finally(() => setLoading(false));
  }, [sid]);

  async function review(decision: string) {
    await apiFetch(`/api/v1/ui/sessions/${sid}/review`, {
      method: "POST",
      body: JSON.stringify({ decision, comment: "" }),
    });
    window.location.reload();
  }

  if (loading)
    return (
      <div className="p-8 flex items-center gap-3 text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin" />
        Загрузка…
      </div>
    );
  if (!data) return <div className="p-8 text-slate-400">Не найдено</div>;

  const r = data.result || {};
  const match = r.match || {};
  const liveness = r.liveness || {};
  const quality = r.quality_checks || [];
  const score = match.score ?? 0;
  const threshold = 0.31;

  return (
    <div className="p-8 space-y-6 max-w-6xl">
      <button
        onClick={() => router.back()}
        className="flex items-center gap-2 text-sm text-slate-400 hover:text-white"
      >
        <ArrowLeft className="w-4 h-4" /> Назад
      </button>

      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight font-mono text-white">
            {data.verification_session_id.slice(0, 20)}…
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Создана: {new Date(data.created_at).toLocaleString("ru-RU")}
          </p>
        </div>
        <span
          className={cn(
            "px-3 py-1.5 rounded-lg border text-sm font-medium",
            STATUS_COLORS[data.status] || ""
          )}
        >
          {STATUS_RU[data.status] || data.status}
        </span>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="glass rounded-xl p-6 col-span-2">
          <h3 className="text-sm font-medium text-slate-400 mb-4">
            Степень совпадения
          </h3>
          <div className="flex items-end gap-4">
            <div className="text-5xl font-bold text-white">
              {score.toFixed(3)}
            </div>
            <div className="text-sm text-slate-400 mb-2">
              / порог {threshold}
            </div>
          </div>
          <div className="mt-4 h-2 rounded-full bg-slate-800 overflow-hidden">
            <div
              className={cn(
                "h-full transition-all",
                score >= threshold
                  ? "bg-emerald-500"
                  : score >= 0.20
                  ? "bg-amber-500"
                  : "bg-red-500"
              )}
              style={{ width: `${Math.max(0, score) * 100}%` }}
            />
          </div>
          <div className="flex justify-between text-xs text-slate-500 mt-2">
            <span>0.0</span>
            <span>0.20</span>
            <span className="text-blue-400">0.31 (EER)</span>
            <span>1.0</span>
          </div>
        </div>

        <div className="glass rounded-xl p-6">
          <h3 className="text-sm font-medium text-slate-400 mb-3">
            Liveness
          </h3>
          <div className="text-2xl font-semibold text-white">
            {liveness.status === "pass"
              ? "Пройден"
              : liveness.status === "fail"
              ? "Не пройден"
              : "Не оценён"}
          </div>
          <p className="text-xs text-slate-500 mt-2">
            метод: {liveness.method || "—"}
          </p>
        </div>
      </div>

      <div className="glass rounded-xl p-6">
        <h3 className="font-semibold text-white mb-4 flex items-center gap-2">
          <Camera className="w-4 h-4" /> Проверки качества ({quality.length})
        </h3>
        {quality.length === 0 ? (
          <p className="text-sm text-slate-400">Нет данных о качестве</p>
        ) : (
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {quality.map((c: any) => (
              <div
                key={c.name}
                className="p-3 rounded-lg bg-slate-900/50 border border-slate-800"
              >
                <div className="text-xs text-slate-400 mb-1">
                  {QUALITY_NAMES_RU[c.name] || c.name}
                </div>
                <div className="font-mono text-sm text-white">
                  {c.value ?? "—"}
                </div>
                <div
                  className={cn(
                    "text-xs mt-1 px-2 py-0.5 rounded inline-block",
                    c.status === "pass"
                      ? "bg-emerald-500/10 text-emerald-400"
                      : c.status === "warning"
                      ? "bg-amber-500/10 text-amber-400"
                      : c.status === "fail"
                      ? "bg-red-500/10 text-red-400"
                      : "bg-slate-500/10 text-slate-400"
                  )}
                >
                  {c.status === "pass"
                    ? "норма"
                    : c.status === "warning"
                    ? "внимание"
                    : c.status === "fail"
                    ? "провал"
                    : "н/д"}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {(data.status === "manual_review" || data.status === "not_evaluable") && (
        <div className="glass rounded-xl p-6">
          <h3 className="font-semibold text-white mb-3 flex items-center gap-2">
            <Fingerprint className="w-4 h-4" /> Действия проверяющего
          </h3>
          <div className="flex flex-wrap gap-3">
            <ReviewButton onClick={() => review("confirmed_same")} color="emerald">
              ✓ Это тот же человек
            </ReviewButton>
            <ReviewButton
              onClick={() => review("confirmed_different")}
              color="red"
            >
              ✕ Разные люди
            </ReviewButton>
            <ReviewButton onClick={() => review("retry_required")} color="amber">
              ↻ Нужна перезапись
            </ReviewButton>
            <ReviewButton
              onClick={() => review("unable_to_decide")}
              color="slate"
            >
              ? Не могу решить
            </ReviewButton>
          </div>
        </div>
      )}

      <details className="glass rounded-xl p-6">
        <summary className="cursor-pointer font-semibold text-white">
          Полный ответ (JSON)
        </summary>
        <pre className="mt-4 p-4 rounded-lg bg-slate-950 border border-slate-800 text-xs overflow-auto max-h-96 text-slate-300">
          {JSON.stringify(data, null, 2)}
        </pre>
      </details>
    </div>
  );
}

export default function SessionDetailPage() {
  return (
    <Suspense
      fallback={
        <div className="p-8 flex items-center gap-3 text-slate-400">
          <Loader2 className="w-5 h-5 animate-spin" />
          Загрузка…
        </div>
      }
    >
      <SessionDetailContent />
    </Suspense>
  );
}

function ReviewButton({
  onClick,
  children,
  color,
}: {
  onClick: () => void;
  children: React.ReactNode;
  color: "emerald" | "red" | "amber" | "slate";
}) {
  const c: Record<string, string> = {
    emerald: "border-emerald-500/30 text-emerald-400 hover:bg-emerald-500/10",
    red: "border-red-500/30 text-red-400 hover:bg-red-500/10",
    amber: "border-amber-500/30 text-amber-400 hover:bg-amber-500/10",
    slate: "border-slate-500/30 text-slate-400 hover:bg-slate-500/10",
  };
  return (
    <button
      onClick={onClick}
      className={cn(
        "px-4 py-2 rounded-lg border text-sm font-medium transition",
        c[color]
      )}
    >
      {children}
    </button>
  );
}
