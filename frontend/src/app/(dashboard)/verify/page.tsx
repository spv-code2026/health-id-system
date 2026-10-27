"use client";

import { useEffect, useRef, useState } from "react";
import {
  Loader2, CheckCircle2, XCircle, AlertCircle, Play,
  ShieldCheck, ShieldX, ShieldAlert, RefreshCw, Video,
  User, Calendar, Activity,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { QUALITY_NAMES_RU, REASON_RU } from "@/lib/i18n";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type Candidate = { subject_ref: string; score: number };

type Employee = {
  subject_ref: string;
  full_name: string;
  tabelny: string;
  gender: string;
  birth_date: string;
  organization: string;
  examinations_count: number;
  preview: string | null;
};

type IdentifyResult = {
  status: string;
  best_score: number;
  threshold: number;
  video_preview: string | null;
  candidates: Candidate[];
  employee: Employee | null;
  quality_checks: {
    name: string; value: number | null; threshold: number | null;
    unit: string; status: string;
  }[];
  video_id: string;
  exam_data?: {
    object_id: string;
    exam_date_ru: string;
    exam_time_ru: string;
    heart_rate: number | null;
    blood_pressure_systolic: number | null;
    blood_pressure_diastolic: number | null;
    temperature: number | null;
    alcohol: string | null;
    health_id: number | null;
    health_status: string;
    safety: string;
    result_auto: string;
    result_medic: string;
    exam_type: string;
  } | null;
};

type VideoItem = { video_id: string; exists: boolean; subject_ref?: string };

export default function VerifyPage() {
  const [tab, setTab] = useState<"archive" | "upload">("archive");
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [selectedVideo, setSelectedVideo] = useState<string | null>(null);
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadUrl, setUploadUrl] = useState("");
  const [search, setSearch] = useState("");
  const [result, setResult] = useState<IdentifyResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [progress, setProgress] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    (async () => {
      const token = localStorage.getItem("ukz17_token");
      const res = await fetch(`${API_URL}/api/v1/ui/real/videos`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      const data = await res.json();
      setVideos(data.items || []);
    })();
  }, []);

  useEffect(() => {
    if (!uploadFile) { setUploadUrl(""); return; }
    const url = URL.createObjectURL(uploadFile);
    setUploadUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [uploadFile]);

  async function identifyArchive() {
    if (!selectedVideo) return;
    setLoading(true);
    setError("");
    setResult(null);
    setProgress("Загрузка видео…");
    try {
      const token = localStorage.getItem("ukz17_token");
      const res = await fetch(`${API_URL}/api/v1/ui/real/identify`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ video_id: selectedVideo }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || "Ошибка");
      }
      setResult(await res.json());
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
      setProgress("");
    }
  }

  async function identifyUpload() {
    if (!uploadFile) return;
    setLoading(true);
    setError("");
    setResult(null);
    setProgress("Загрузка файла…");
    try {
      const token = localStorage.getItem("ukz17_token");
      const fd = new FormData();
      fd.append("video", uploadFile);
      setProgress("Обработка видео… (5-30 сек)");
      const res = await fetch(`${API_URL}/api/v1/ui/verify/upload`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || "Ошибка");
      }
      setResult(await res.json());
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
      setProgress("");
    }
  }

  function reset() {
    setSelectedVideo(null);
    setUploadFile(null);
    setResult(null);
    setError("");
  }

  const filteredVideos = videos
    .filter((v) => v.video_id.toLowerCase().includes(search.toLowerCase()))
    .slice(0, 100);

  return (
    <div className="p-8 max-w-6xl space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">
            Проверка личности
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Загрузите видео с камеры — система определит, кто это
          </p>
        </div>
        {(selectedVideo || uploadFile || result) && (
          <button
            onClick={reset}
            className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-sm text-slate-300 flex items-center gap-2"
          >
            <RefreshCw className="w-4 h-4" /> Начать заново
          </button>
        )}
      </div>

      {!result && (
        <>
          <div className="flex gap-2 border-b border-slate-800 pb-2">
            <button
              onClick={() => setTab("archive")}
              className={cn(
                "px-4 py-2 rounded-lg text-sm font-medium transition",
                tab === "archive"
                  ? "bg-blue-500/10 text-blue-400 border border-blue-500/20"
                  : "text-slate-400 hover:text-white"
              )}
            >
              Видео из архива
            </button>
            <button
              onClick={() => setTab("upload")}
              className={cn(
                "px-4 py-2 rounded-lg text-sm font-medium transition",
                tab === "upload"
                  ? "bg-blue-500/10 text-blue-400 border border-blue-500/20"
                  : "text-slate-400 hover:text-white"
              )}
            >
              Загрузить своё
            </button>
          </div>

          {tab === "archive" && (
            <div className="glass rounded-xl p-6">
              <h3 className="font-semibold text-white mb-4 flex items-center gap-2">
                <Video className="w-5 h-5 text-blue-400" />
                Выберите видео с камеры ({videos.length})
              </h3>
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Поиск по ID видео…"
                className="w-full px-4 py-2.5 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white mb-4"
              />
              <div className="max-h-96 overflow-y-auto border border-slate-800 rounded-lg">
                {filteredVideos.map((v) => (
                  <button
                    key={v.video_id}
                    onClick={() => setSelectedVideo(v.video_id)}
                    className={cn(
                      "w-full text-left px-4 py-3 border-b border-slate-800/50 hover:bg-slate-800/50 transition text-sm",
                      selectedVideo === v.video_id
                        ? "bg-blue-500/10 text-blue-400"
                        : "text-white"
                    )}
                  >
                    <div className="font-mono truncate">{v.video_id}</div>
                  </button>
                ))}
              </div>
            </div>
          )}

          {tab === "upload" && (
            <div className="glass rounded-xl p-6">
              <h3 className="font-semibold text-white mb-4 flex items-center gap-2">
                <Video className="w-5 h-5 text-blue-400" />
                Загрузите видео с камеры
              </h3>
              <label className="flex items-center gap-3 px-6 py-8 rounded-xl border-2 border-dashed border-slate-700 hover:border-blue-500/50 hover:bg-blue-500/5 cursor-pointer transition">
                <Video className="w-8 h-8 text-blue-400" />
                <div className="flex-1">
                  <div className="text-sm text-white">
                    {uploadFile ? uploadFile.name : "Нажмите, чтобы выбрать видео (mp4/mov)"}
                  </div>
                  {uploadFile && (
                    <div className="text-xs text-emerald-400 mt-1">
                      ✓ {Math.round(uploadFile.size / 1024)} KB
                    </div>
                  )}
                </div>
                <input
                  type="file"
                  accept="video/*"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                  className="hidden"
                />
              </label>
              {uploadUrl && (
                <video
                  src={uploadUrl}
                  controls
                  className="mt-4 w-full max-h-80 rounded-lg border border-slate-800 bg-black"
                />
              )}
            </div>
          )}

          <div className="flex items-center gap-3">
            <button
              onClick={tab === "archive" ? identifyArchive : identifyUpload}
              disabled={loading || (tab === "archive" ? !selectedVideo : !uploadFile)}
              className="px-6 py-3 rounded-lg bg-blue-500 text-white font-medium hover:bg-blue-600 disabled:opacity-40 flex items-center gap-2"
            >
              {loading ? (
                <Loader2 className="w-5 h-5 animate-spin" />
              ) : (
                <Play className="w-5 h-5" />
              )}
              {loading ? progress : "Проверить"}
            </button>
          </div>

          {error && (
            <div className="px-4 py-3 rounded-lg bg-red-500/10 border border-red-500/30 text-sm text-red-400">
              {error}
            </div>
          )}
        </>
      )}

      {result && <IdentifyResultView result={result} />}
    </div>
  );
}

function IdentifyResultView({ result }: { result: IdentifyResult }) {
  const score = result.best_score ?? 0;
  const threshold = result.threshold ?? 0.31;

  let title = "НЕ ОПРЕДЕЛЕНО";
  let sub = "Система не смогла определить сотрудника";
  let Icon = AlertCircle;
  let color = "text-slate-400";
  let bg = "bg-slate-500/10 border-slate-500/30";

  if (result.status === "identified") {
    title = "✓ ЛИЧНОСТЬ ОПРЕДЕЛЕНА";
    sub = "Система уверена в совпадении";
    Icon = ShieldCheck;
    color = "text-emerald-400";
    bg = "bg-emerald-500/10 border-emerald-500/30";
  } else if (result.status === "manual_review") {
    title = "⚠ ТРЕБУЕТСЯ РУЧНАЯ ПРОВЕРКА";
    sub = "Пограничный результат — нужен оператор";
    Icon = ShieldAlert;
    color = "text-amber-400";
    bg = "bg-amber-500/10 border-amber-500/30";
  } else if (result.status === "not_identified") {
    title = "✗ ЛИЧНОСТЬ НЕ ОПРЕДЕЛЕНА";
    sub = "Сотрудник не найден в базе";
    Icon = ShieldX;
    color = "text-red-400";
    bg = "bg-red-500/10 border-red-500/30";
  }

  return (
    <div className="space-y-4">
      <div className={cn("rounded-xl border p-6", bg)}>
        <div className="flex items-center gap-4">
          <Icon className={cn("w-12 h-12", color)} />
          <div>
            <div className={cn("text-2xl font-bold", color)}>{title}</div>
            <div className="text-sm text-slate-400 mt-1">{sub}</div>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Видео/кадр */}
        <div className="lg:col-span-1 space-y-3">
          <div className="glass rounded-xl p-4">
            <h3 className="text-sm font-semibold text-white mb-3">Кадр с камеры</h3>
            {result.video_preview ? (
              <img
                src={`data:image/jpeg;base64,${result.video_preview}`}
                className="w-full rounded-lg border border-slate-800"
              />
            ) : (
              <div className="aspect-video bg-slate-900 rounded-lg flex items-center justify-center text-slate-600">
                нет кадра
              </div>
            )}
          </div>

          <div className="glass rounded-xl p-4">
            <h3 className="text-sm font-semibold text-white mb-2">Степень совпадения</h3>
            <div className="text-4xl font-bold text-white font-mono">
              {score.toFixed(3)}
            </div>
            <div className="text-xs text-slate-500 mt-2">
              порог {threshold}
            </div>
            <div className="h-2 rounded-full bg-slate-800 overflow-hidden mt-3">
              <div
                className={cn(
                  "h-full",
                  score >= threshold ? "bg-emerald-500"
                    : score >= 0.20 ? "bg-amber-500"
                    : "bg-red-500"
                )}
                style={{ width: `${Math.max(0, Math.min(1, score)) * 100}%` }}
              />
            </div>
          </div>
        </div>

        {/* Кандидат */}
        <div className="lg:col-span-2 space-y-3">
          {result.employee ? (
            <div className="glass rounded-xl p-5">
              <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                <User className="w-4 h-4 text-blue-400" />
                Определён сотрудник
              </h3>

              <div className="flex gap-4">
                {result.employee.preview && (
                  <img
                    src={`data:image/jpeg;base64,${result.employee.preview}`}
                    className="w-32 h-40 object-cover rounded-lg border border-slate-800"
                  />
                )}
                <div className="flex-1 space-y-2">
                  <div className="text-lg font-bold text-white">
                    {result.employee.full_name}
                  </div>
                  <div className="text-sm text-slate-400">
                    Табельный: <span className="text-white font-mono">{result.employee.tabelny}</span>
                  </div>
                  <div className="text-sm text-slate-400">
                    Пол: {result.employee.gender}
                  </div>
                  <div className="text-sm text-slate-400">
                    Дата рождения: {result.employee.birth_date}
                  </div>
                  <div className="text-sm text-slate-400">
                    Организация: {result.employee.organization}
                  </div>
                  <div className="text-xs text-slate-500 mt-2">
                    Всего осмотров: {result.employee.examinations_count}
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="glass rounded-xl p-6 text-center text-slate-400">
              Сотрудник не найден в базе
            </div>
          )}

          {/* Данные осмотра */}
          {result.exam_data && (
            <div className="glass rounded-xl p-5">
              <h3 className="text-sm font-semibold text-white mb-4 flex items-center gap-2">
                <Calendar className="w-4 h-4 text-blue-400" />
                Данные осмотра · {result.exam_data.exam_date_ru} {result.exam_data.exam_time_ru}
              </h3>

              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                {/* Пульс */}
                <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
                  <div className="text-xs text-slate-500 mb-1">Пульс</div>
                  <div className="text-lg font-bold text-white font-mono">
                    {result.exam_data.heart_rate ?? "—"}
                    <span className="text-xs text-slate-500 ml-1">уд/мин</span>
                  </div>
                </div>

                {/* Давление */}
                <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
                  <div className="text-xs text-slate-500 mb-1">Давление</div>
                  <div className="text-lg font-bold text-white font-mono">
                    {result.exam_data.blood_pressure_systolic ?? "—"}/{result.exam_data.blood_pressure_diastolic ?? "—"}
                    <span className="text-xs text-slate-500 ml-1">мм</span>
                  </div>
                </div>

                {/* Температура */}
                <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
                  <div className="text-xs text-slate-500 mb-1">Температура</div>
                  <div className="text-lg font-bold text-white font-mono">
                    {result.exam_data.temperature?.toFixed(1) ?? "—"}
                    <span className="text-xs text-slate-500 ml-1">°C</span>
                  </div>
                </div>

                {/* HEALTH ID */}
                <div className={cn(
                  "p-3 rounded-lg border",
                  result.exam_data.health_id == null ? "bg-slate-900/50 border-slate-800"
                    : result.exam_data.health_id >= 0.8 ? "bg-emerald-500/10 border-emerald-500/30"
                    : result.exam_data.health_id >= 0.5 ? "bg-amber-500/10 border-amber-500/30"
                    : "bg-red-500/10 border-red-500/30"
                )}>
                  <div className="text-xs text-slate-500 mb-1">HEALTH ID</div>
                  <div className={cn(
                    "text-lg font-bold font-mono",
                    result.exam_data.health_id == null ? "text-slate-400"
                      : result.exam_data.health_id >= 0.8 ? "text-emerald-400"
                      : result.exam_data.health_id >= 0.5 ? "text-amber-400"
                      : "text-red-400"
                  )}>
                    {result.exam_data.health_id?.toFixed(3) ?? "—"}
                  </div>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap gap-2 text-xs">
                {result.exam_data.alcohol && (
                  <span className="px-2 py-1 rounded bg-slate-800 text-slate-300">
                    Алкоголь: {result.exam_data.alcohol}
                  </span>
                )}
                {result.exam_data.safety === "critical" && (
                  <span className="px-2 py-1 rounded bg-red-500/20 text-red-400 border border-red-500/30 font-medium">
                    ⚠ КРИТИЧЕСКИЙ СИГНАЛ
                  </span>
                )}
                {result.exam_data.result_auto && (
                  <span className="px-2 py-1 rounded bg-slate-800 text-slate-300">
                    Авто: {result.exam_data.result_auto}
                  </span>
                )}
                {result.exam_data.result_medic && (
                  <span className="px-2 py-1 rounded bg-emerald-500/10 text-emerald-400">
                    Медик: {result.exam_data.result_medic}
                  </span>
                )}
              </div>
            </div>
          )}

          {/* Top-3 кандидаты */}
          {result.candidates.length > 1 && (
            <div className="glass rounded-xl p-4">
              <h3 className="text-sm font-semibold text-white mb-3">
                Альтернативные кандидаты
              </h3>
              <div className="space-y-2">
                {result.candidates.map((c, i) => (
                  <div
                    key={c.subject_ref}
                    className="flex items-center justify-between px-3 py-2 rounded-lg bg-slate-900/50 text-sm"
                  >
                    <span className="text-slate-400">
                      #{i + 1} {c.subject_ref.slice(0, 16)}…
                    </span>
                    <span
                      className={cn(
                        "font-mono",
                        c.score >= threshold ? "text-emerald-400" : "text-slate-500"
                      )}
                    >
                      {c.score.toFixed(3)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Quality checks */}
          {result.quality_checks.length > 0 && (
            <div className="glass rounded-xl p-4">
              <h3 className="text-sm font-semibold text-white mb-3">
                Качество видео
              </h3>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2">
                {result.quality_checks.map((q) => (
                  <div
                    key={q.name}
                    className="p-2 rounded bg-slate-900/50 text-xs"
                  >
                    <div className="text-slate-500">
                      {QUALITY_NAMES_RU[q.name] || q.name}
                    </div>
                    <div className="font-mono text-white text-sm">
                      {q.value != null ? q.value.toFixed(2) : "—"}
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
