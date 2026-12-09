"use client";

import { Suspense, useCallback, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { ArrowLeft, Loader2, Fingerprint, Camera, Clock, Send } from "lucide-react";
import { apiFetch } from "@/lib/api";
import {
  STATUS_COLORS,
  STATUS_RU,
  QUALITY_NAMES_RU,
  reasonRu,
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

type Evidence = {
  session_id: string;
  available: boolean;
  expired: boolean;
  reference_preview: string | null;
  video_preview: string | null;
  expires_at: string | null;
};

function SessionDetailContent() {
  const params = useParams();
  const router = useRouter();
  const sid = String(params.id);

  const [data, setData] = useState<Detail | null>(null);
  const [evidence, setEvidence] = useState<Evidence | null>(null);
  const [ukz14, setUkz14] = useState<Record<string, any> | null>(null);
  const [comment, setComment] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [reviewError, setReviewError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const detail = await apiFetch<Detail>(`/api/v1/verification/sessions/${sid}`);
      setData(detail);

      const [evRes, u14Res] = await Promise.allSettled([
        apiFetch<Evidence>(`/api/v1/ui/sessions/${sid}/evidence`),
        detail.result
          ? apiFetch<Record<string, any>>(`/api/v1/ui/sessions/${sid}/ukz14`)
          : Promise.resolve(null),
      ]);
      if (evRes.status === "fulfilled") setEvidence(evRes.value);
      if (u14Res.status === "fulfilled" && u14Res.value) setUkz14(u14Res.value);
    } finally {
      setLoading(false);
    }
  }, [sid]);

  useEffect(() => {
    load();
  }, [load]);

  const submitReview = useCallback(
    async (decision: string) => {
      setSubmitting(true);
      setReviewError("");
      try {
        await apiFetch(`/api/v1/ui/sessions/${sid}/review`, {
          method: "POST",
          body: JSON.stringify({ decision, comment: comment.trim() || null }),
        });
        setComment("");
        await load();
      } catch (e: any) {
        setReviewError(e.message || "Ошибка отправки решения");
      } finally {
        setSubmitting(false);
      }
    },
    [sid, comment, load]
  );

  const canReview =
    data?.status === "manual_review" || data?.status === "not_evaluable";

  useEffect(() => {
    if (!canReview || submitting) return;
    function onKeyDown(e: KeyboardEvent) {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return;
      if (e.key === "1") submitReview("confirmed_same");
      else if (e.key === "2") submitReview("confirmed_different");
      else if (e.key === "3") submitReview("retry_required");
      else if (e.key === "4") submitReview("unable_to_decide");
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [canReview, submitting, submitReview]);

  if (loading) {
    return (
      <div className="p-8 flex items-center gap-3 text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin" />
        Загрузка…
      </div>
    );
  }
  if (!data) return <div className="p-8 text-slate-400">Не найдено</div>;

  const r = data.result || {};
  const match = r.match || {};
  const liveness = r.liveness || {};
  const quality = r.quality_checks || [];
  const reasons: string[] = r.decision_reason_codes || [];
  const score = match.score ?? 0;
  const threshold = 0.45;

  return (
    <div className="p-8 space-y-6 max-w-6xl">
      <button
        onClick={() => router.back()}
        className="flex items-center gap-2 text-sm text-slate-400 hover:text-white"
      >
        <ArrowLeft className="w-4 h-4" /> Назад
      </button>

      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight font-mono text-white">
            {data.verification_session_id}
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Создана: {new Date(data.created_at).toLocaleString("ru-RU")}
            {reasons.length > 0 && ` · Причины: ${reasons.map(reasonRu).join(", ")}`}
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

      {evidence && (
        <div className="glass rounded-xl p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-semibold text-white">
              Временный буфер разбора (24ч TTL)
            </h3>
            <span className="text-xs text-slate-400 flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5" />
              {evidence.available && evidence.expires_at
                ? `Доступно до ${new Date(evidence.expires_at).toLocaleString("ru-RU")}`
                : evidence.expired
                ? "Срок хранения истёк — превью удалены по политике 24ч"
                : "Превью кадров для этой сессии не сохранялись"}
            </span>
          </div>

          {evidence.available && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
                <div className="text-xs text-slate-400 mb-2">Эталон (Reference)</div>
                {evidence.reference_preview ? (
                  <img
                    src={`data:image/jpeg;base64,${evidence.reference_preview}`}
                    alt="Эталон"
                    className="w-full max-h-64 object-contain rounded bg-slate-950"
                  />
                ) : (
                  <div className="h-40 flex items-center justify-center text-slate-600 text-xs">
                    нет изображения
                  </div>
                )}
              </div>
              <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
                <div className="text-xs text-slate-400 mb-2">Кадр с камеры (bbox)</div>
                {evidence.video_preview ? (
                  <img
                    src={`data:image/jpeg;base64,${evidence.video_preview}`}
                    alt="Кадр с камеры"
                    className="w-full max-h-64 object-contain rounded bg-slate-950"
                  />
                ) : (
                  <div className="h-40 flex items-center justify-center text-slate-600 text-xs">
                    нет изображения
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="glass rounded-xl p-6 col-span-2">
          <h3 className="text-sm font-medium text-slate-400 mb-4">
            Степень совпадения (1:1)
          </h3>
          <div className="flex items-end gap-4">
            <div className="text-5xl font-bold text-white font-mono">
              {match.score != null ? score.toFixed(3) : "—"}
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
              style={{ width: `${Math.max(0, Math.min(1, score)) * 100}%` }}
            />
          </div>
          <div className="flex justify-between text-xs text-slate-500 mt-2">
            <span>0.0</span>
            <span>0.20</span>
            <span className="text-blue-400">0.45 (SFace EER)</span>
            <span>1.0</span>
          </div>
        </div>

        <div className="glass rounded-xl p-6">
          <h3 className="text-sm font-medium text-slate-400 mb-3">Liveness</h3>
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
                  {typeof c.value === "number" ? c.value.toFixed(2) : c.value ?? "—"}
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

      {canReview && (
        <div className="glass rounded-xl p-6 space-y-4">
          <div className="flex items-center justify-between">
            <h3 className="font-semibold text-white flex items-center gap-2">
              <Fingerprint className="w-4 h-4" /> Действия проверяющего
            </h3>
            <span className="text-xs text-slate-500">Горячие клавиши: 1–4</span>
          </div>
          <input
            type="text"
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Комментарий проверяющего (необязательно)…"
            className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white"
          />
          <div className="flex flex-wrap gap-3">
            <ReviewButton disabled={submitting} onClick={() => submitReview("confirmed_same")} color="emerald">
              [1] ✓ Это тот же человек
            </ReviewButton>
            <ReviewButton disabled={submitting} onClick={() => submitReview("confirmed_different")} color="red">
              [2] ✕ Разные люди
            </ReviewButton>
            <ReviewButton disabled={submitting} onClick={() => submitReview("retry_required")} color="amber">
              [3] ↻ Нужна перезапись
            </ReviewButton>
            <ReviewButton disabled={submitting} onClick={() => submitReview("unable_to_decide")} color="slate">
              [4] ? Не могу решить
            </ReviewButton>
          </div>
          {reviewError && (
            <div className="text-sm text-red-400">{reviewError}</div>
          )}
        </div>
      )}

      {ukz14 && (
        <div className="glass rounded-xl p-6">
          <h3 className="font-semibold text-white mb-3 flex items-center gap-2">
            <Send className="w-4 h-4 text-blue-400" />
            Payload интеграции УКЗ-14 (strict whitelist, без биометрии и медданных)
          </h3>
          <pre className="p-4 rounded-lg bg-slate-950 border border-slate-800 text-xs overflow-auto max-h-72 text-emerald-300">
            {JSON.stringify(ukz14, null, 2)}
          </pre>
        </div>
      )}

      <details className="glass rounded-xl p-6">
        <summary className="cursor-pointer font-semibold text-white">
          Полный ответ сессии (JSON)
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
  disabled,
}: {
  onClick: () => void;
  children: React.ReactNode;
  color: "emerald" | "red" | "amber" | "slate";
  disabled?: boolean;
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
      disabled={disabled}
      className={cn(
        "px-4 py-2 rounded-lg border text-sm font-medium transition disabled:opacity-50",
        c[color]
      )}
    >
      {children}
    </button>
  );
}
