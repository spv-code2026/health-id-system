"use client";

import { useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { apiFetch, ConfigSnapshot } from "@/lib/api";

export default function SettingsPage() {
  const [cfg, setCfg] = useState<ConfigSnapshot | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    apiFetch<ConfigSnapshot>("/api/v1/ui/config")
      .then(setCfg)
      .finally(() => setLoading(false));
  }, []);

  if (loading)
    return (
      <div className="p-8 flex items-center gap-3 text-slate-400">
        <Loader2 className="w-5 h-5 animate-spin" />
        Загрузка…
      </div>
    );
  if (!cfg) return null;

  return (
    <div className="p-8 max-w-3xl space-y-6">
      <div>
        <h1 className="text-3xl font-bold tracking-tight text-white">
          Настройки
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Только для чтения. Изменение порогов создаёт новую версию конфигурации.
        </p>
      </div>

      <div className="glass rounded-xl divide-y divide-slate-800">
        <Row label="Версия алгоритма" value={cfg.algorithm_version} mono />
        <Row label="Профиль качества" value={cfg.quality_profile} mono />
        <Row label="Порог совпадения (EER)" value={cfg.match_threshold.toString()} mono />
        <Row label="face_presence — внимание" value={cfg.face_presence_warn.toString()} mono />
        <Row label="face_presence — провал" value={cfg.face_presence_fail.toString()} mono />
        <Row label="multiple_faces — внимание" value={cfg.multiple_faces_warn.toString()} mono />
        <Row label="multiple_faces — провал" value={cfg.multiple_faces_fail.toString()} mono />
        <Row label="Наклон головы — yaw max" value={`${cfg.head_pose_yaw_max}°`} mono />
        <Row label="Наклон головы — pitch max" value={`${cfg.head_pose_pitch_max}°`} mono />
        <Row label="Наклон головы — roll max" value={`${cfg.head_pose_roll_max}°`} mono />
        <Row label="Порог размытости (Laplacian)" value={cfg.blur_threshold.toString()} mono />
        <Row label="Освещение" value={`${cfg.lighting_min}–${cfg.lighting_max}`} mono />
        <Row label="Перекрытие лица max" value={cfg.occlusion_max.toString()} mono />
      </div>

      <p className="text-xs text-slate-500">
        Изменение любого параметра создаёт новую версию конфигурации и требует regression-тестирования.
      </p>
    </div>
  );
}

function Row({
  label,
  value,
  mono,
}: {
  label: string;
  value: string;
  mono?: boolean;
}) {
  return (
    <div className="flex items-center justify-between px-6 py-4">
      <span className="text-sm text-slate-400">{label}</span>
      <span className={`text-sm text-white ${mono ? "font-mono" : ""}`}>
        {value}
      </span>
    </div>
  );
}
