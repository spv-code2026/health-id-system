const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = typeof window !== "undefined"
    ? localStorage.getItem("ukz17_token")
    : null;

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...((options.headers as Record<string, string>) || {}),
  };
  if (token) headers["Authorization"] = `Bearer ${token}`;

  const res = await fetch(`${API_URL}${path}`, { ...options, headers });
  if (!res.ok) {
    if (
      res.status === 401 &&
      typeof window !== "undefined" &&
      !path.includes("/login")
    ) {
      localStorage.removeItem("ukz17_token");
      localStorage.removeItem("ukz17_role");
      window.location.href = "/login";
    }
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export type Session = {
  verification_session_id: string;
  status: string;
  reason_codes: string[];
  match_score: number | null;
  algorithm_version: string;
  created_at: string;
  completed_at: string | null;
};

export type DashboardStats = {
  total_sessions: number;
  by_status: Record<string, number>;
  pass_rate: number;
  manual_review_rate: number;
  not_evaluable_rate: number;
  avg_latency_s: number | null;
  top_reason_codes: { code: string; count: number }[];
};

export type AuditEvent = {
  actor: string;
  action: string;
  resource: string;
  result: string;
  timestamp: string;
  trace_id: string;
};

export type ConfigSnapshot = {
  algorithm_version: string;
  quality_profile: string;
  match_threshold: number;
  face_presence_warn: number;
  face_presence_fail: number;
  multiple_faces_warn: number;
  multiple_faces_fail: number;
  head_pose_yaw_max: number;
  head_pose_pitch_max: number;
  head_pose_roll_max: number;
  blur_threshold: number;
  lighting_min: number;
  lighting_max: number;
  occlusion_max: number;
};
