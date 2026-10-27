"use client";

import { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  AlertCircle,
  XCircle,
  Loader2,
} from "lucide-react";
import { apiFetch, DashboardStats } from "@/lib/api";
import {
  STATUS_PIE_COLORS,
  STATUS_RU,
  reasonRu,
} from "@/lib/i18n";
import {
  PieChart,
  Pie,
  Cell,
  ResponsiveContainer,
  Tooltip,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
} from "recharts";

export default function DashboardPage() {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [seeding, setSeeding] = useState(false);

  async function load() {
    try {
      const s = await apiFetch<DashboardStats>("/api/v1/ui/dashboard");
      setStats(s);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function seedDemo() {
    setSeeding(true);
    try {
      await apiFetch("/api/v1/ui/seed-demo", { method: "POST" });
      await load();
    } finally {
      setSeeding(false);
    }
  }

  if (loading) {
    return (
      <div className="p-8 flex items-center gap-3 text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin" />
        Загрузка…
      </div>
    );
  }

  if (error) {
    return <div className="p-8 text-red-400">Ошибка: {error}</div>;
  }

  if (!stats) return null;

  const pieData = Object.entries(stats.by_status).map(([k, v]) => ({
    name: STATUS_RU[k] || k,
    value: v,
    color: STATUS_PIE_COLORS[k] || "#888",
  }));

  const barData = stats.top_reason_codes.map((r) => ({
    ...r,
    label: reasonRu(r.code),
  }));

  return (
    <div className="p-8 space-y-8">
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">
            Панель управления
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Обзор сессий верификации · всего {stats.total_sessions}
          </p>
        </div>
        <button
          onClick={seedDemo}
          disabled={seeding}
          className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 transition text-sm text-slate-300 disabled:opacity-50"
        >
          {seeding ? "Загрузка…" : "Загрузить демо-данные"}
        </button>
      </div>

      {stats.total_sessions === 0 && (
        <div className="glass rounded-xl p-12 text-center">
          <p className="text-slate-400 mb-4">Нет данных для отображения</p>
          <button
            onClick={seedDemo}
            disabled={seeding}
            className="px-4 py-2 rounded-lg bg-blue-500 text-white font-medium hover:bg-blue-600 transition"
          >
            Загрузить демо-данные
          </button>
        </div>
      )}

      {stats.total_sessions > 0 && (
        <>
          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
            <KpiCard
              icon={Activity}
              label="Всего сессий"
              value={stats.total_sessions.toString()}
              hint="сессий верификации"
            />
            <KpiCard
              icon={CheckCircle2}
              label="Доля подтверждённых"
              value={`${(stats.pass_rate * 100).toFixed(1)}%`}
              hint={`${stats.by_status.verified || 0} подтверждено`}
              color="text-emerald-400"
            />
            <KpiCard
              icon={AlertCircle}
              label="Ручная проверка"
              value={`${(stats.manual_review_rate * 100).toFixed(1)}%`}
              hint={`${stats.by_status.manual_review || 0} в очереди`}
              color="text-amber-400"
            />
            <KpiCard
              icon={XCircle}
              label="Не оценено"
              value={`${(stats.not_evaluable_rate * 100).toFixed(1)}%`}
              hint={`${stats.by_status.not_evaluable || 0} сессий`}
              color="text-slate-400"
            />
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="glass rounded-xl p-6">
              <h3 className="font-semibold text-white mb-4">
                Распределение статусов
              </h3>
              <ResponsiveContainer width="100%" height={280}>
                <PieChart>
                  <Pie
                    data={pieData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={60}
                    outerRadius={100}
                    paddingAngle={2}
                  >
                    {pieData.map((e, i) => (
                      <Cell key={i} fill={e.color} />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      background: "#0f172a",
                      border: "1px solid #1e293b",
                      borderRadius: 8,
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>

            <div className="glass rounded-xl p-6">
              <h3 className="font-semibold text-white mb-4">
                Топ причин
              </h3>
              {barData.length === 0 ? (
                <p className="text-slate-400 text-sm text-center pt-16">
                  Нет причин
                </p>
              ) : (
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={barData} layout="vertical">
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis type="number" stroke="#64748b" />
                    <YAxis
                      dataKey="label"
                      type="category"
                      width={180}
                      stroke="#64748b"
                      fontSize={11}
                    />
                    <Tooltip
                      contentStyle={{
                        background: "#0f172a",
                        border: "1px solid #1e293b",
                        borderRadius: 8,
                      }}
                    />
                    <Bar
                      dataKey="count"
                      fill="#60a5fa"
                      radius={[0, 6, 6, 0]}
                    />
                  </BarChart>
                </ResponsiveContainer>
              )}
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function KpiCard({
  icon: Icon,
  label,
  value,
  hint,
  color = "text-white",
}: {
  icon: any;
  label: string;
  value: string;
  hint: string;
  color?: string;
}) {
  return (
    <div className="glass rounded-xl p-6">
      <div className="flex items-center justify-between mb-3">
        <span className="text-xs uppercase tracking-wider text-slate-500">
          {label}
        </span>
        <Icon className={`w-4 h-4 ${color}`} />
      </div>
      <div className={`text-3xl font-bold ${color}`}>{value}</div>
      <div className="text-xs text-slate-500 mt-2">{hint}</div>
    </div>
  );
}
