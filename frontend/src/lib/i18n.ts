export const STATUS_RU: Record<string, string> = {
  verified: "Подтверждено",
  manual_review: "Ручная проверка",
  not_verified: "Не подтверждено",
  not_evaluable: "Не оценено",
  created: "Создана",
};

export const STATUS_COLORS: Record<string, string> = {
  verified: "text-emerald-400 bg-emerald-500/10 border-emerald-500/20",
  manual_review: "text-amber-400 bg-amber-500/10 border-amber-500/20",
  not_verified: "text-red-400 bg-red-500/10 border-red-500/20",
  not_evaluable: "text-slate-400 bg-slate-500/10 border-slate-500/20",
  created: "text-slate-300 bg-slate-500/10 border-slate-500/20",
};

export const STATUS_PIE_COLORS: Record<string, string> = {
  verified: "#10b981",
  manual_review: "#f59e0b",
  not_verified: "#ef4444",
  not_evaluable: "#64748b",
  created: "#475569",
};

export const REASON_RU: Record<string, string> = {
  match_borderline: "Пограничный результат",
  match_below_threshold: "Ниже порога совпадения",
  pad_not_evaluable: "Liveness не проверен",
  quality_low: "Низкое качество видео",
  multiple_faces: "Несколько лиц в кадре",
  no_face: "Лицо не найдено",
  lost_track: "Потеря трека лица",
  reference_unavailable: "Эталон недоступен",
  media_invalid: "Видео повреждено",
  liveness_failed: "Обнаружена подмена (фото/экран)",
  static_photo_detected: "Подмена: статичное фото без мимики и моргания",
  print_or_screen_detected: "Подмена: плоское фото / рамка устройства",
  replay_screen_detected: "Подмена: экран с муаром и рамкой",
  spoof_detected: "Подмена: атака предъявления",
  ipd_too_small: "Малое межзрачковое расстояние (IPD)",
  landmark_geometry_borderline: "Нестабильные точки глаза/нос/рот",
  landmark_geometry_failed: "Нарушена геометрия (глаза/нос/рот)",
  geometry_mismatch: "Глаза, нос и рот не совпадают с эталоном",
  head_pose_out_of_range: "Наклон головы вне нормы",
  high_blur: "Размытость изображения",
  lighting_poor: "Плохое освещение",
  occlusion_high: "Перекрытие глаз/носа/рта",
  borderline_face_presence: "Мало кадров с лицом",
  low_resolution: "Низкое разрешение",
};

export const QUALITY_NAMES_RU: Record<string, string> = {
  resolution: "Разрешение",
  face_presence: "Наличие лица",
  interpupillary_distance: "Межзрачковое (IPD)",
  landmark_geometry: "Качество точек (глаза/нос/рот)",
  geometry_match: "1:1 сходство (глаза/нос/рот)",
  multiple_faces: "Несколько лиц",
  lost_track: "Потеря трека",
  blur: "Размытость",
  head_pose: "Наклон головы",
  lighting: "Освещение",
  occlusion: "Перекрытие",
};

export function reasonRu(code: string): string {
  return REASON_RU[code] || code;
}

export function statusRu(status: string): string {
  return STATUS_RU[status] || status;
}

export function pluralRu(n: number, one: string, few: string, many: string): string {
  const abs = Math.abs(n) % 100;
  const mod10 = abs % 10;
  if (abs >= 11 && abs <= 19) return many;
  if (mod10 === 1) return one;
  if (mod10 >= 2 && mod10 <= 4) return few;
  return many;
}
