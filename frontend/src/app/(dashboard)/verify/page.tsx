"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import {
  Loader2, AlertCircle, Play, ShieldCheck, ShieldX, ShieldAlert,
  RefreshCw, Video, User, Image as ImageIcon, ExternalLink, Clock, Calendar,
  Camera, Square, RotateCcw, Database, Sparkles,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { QUALITY_NAMES_RU, reasonRu } from "@/lib/i18n";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type EmployeeItem = {
  subject_ref: string;
  full_name: string;
  tabelny: string;
  organization: string;
  preview: string | null;
};

type VideoItem = {
  video_id: string;
  subject_ref?: string;
};

type VerifyResult = {
  verification_session_id: string;
  status: string;
  reason_codes: string[];
  match_score: number | null;
  threshold: number;
  geometry_match?: {
    score: number | null;
    status: string;
    eye_score: number | null;
    nose_score: number | null;
    mouth_score: number | null;
    mismatched_parts?: string[];
  };
  liveness: {
    status: string;
    score?: number | null;
    method?: string;
    reason?: string;
    signals?: Record<string, number | null>;
  };
  quality_checks: {
    name: string;
    value: number | null;
    threshold: number | null;
    unit: string;
    status: string;
  }[];
  reference_quality_summary?: { status: string; issues: string[] };
  reference_preview: string | null;
  video_preview: string | null;
  latency_s: number;
  algorithm_version: string;
  subject_ref?: string | null;
  video_id?: string | null;
  employee?: {
    subject_ref: string;
    full_name: string;
    tabelny: string;
    organization: string;
    examinations_count?: number;
  } | null;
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

export default function VerifyPage() {
  const [tab, setTab] = useState<"archive" | "upload">("archive");
  const [employees, setEmployees] = useState<EmployeeItem[]>([]);
  const [videos, setVideos] = useState<VideoItem[]>([]);

  const [selectedSubject, setSelectedSubject] = useState<string>("");
  const [selectedVideo, setSelectedVideo] = useState<string>("");
  const [onlySubjectVideos, setOnlySubjectVideos] = useState(false);
  const [empSearch, setEmpSearch] = useState("");
  const [vidSearch, setVidSearch] = useState("");

  const [uploadVideo, setUploadVideo] = useState<File | null>(null);
  const [uploadVideoUrl, setUploadVideoUrl] = useState("");
  const [uploadRef, setUploadRef] = useState<File | null>(null);
  const [uploadRefUrl, setUploadRefUrl] = useState("");
  const [uploadSubjectRef, setUploadSubjectRef] = useState<string>("");

  const [videoInputMode, setVideoInputMode] = useState<"file" | "camera" | "dataset">("file");
  const [uploadVideoId, setUploadVideoId] = useState<string>("");
  const [datasetVideoUrl, setDatasetVideoUrl] = useState<string>("");
  const [datasetVideoLoading, setDatasetVideoLoading] = useState(false);
  const [uploadVidSearch, setUploadVidSearch] = useState("");

  const [refInputMode, setRefInputMode] = useState<"file" | "camera" | "dataset">("file");
  const [uploadRefSearch, setUploadRefSearch] = useState("");
  const [refCameraOpen, setRefCameraOpen] = useState(false);
  const [refCameraError, setRefCameraError] = useState("");
  const refVideoRef = useRef<HTMLVideoElement | null>(null);
  const refStreamRef = useRef<MediaStream | null>(null);

  const [cameraOpen, setCameraOpen] = useState(false);
  const [recording, setRecording] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [cameraError, setCameraError] = useState("");
  const liveVideoRef = useRef<HTMLVideoElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  const [result, setResult] = useState<VerifyResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const token = localStorage.getItem("ukz17_token");
    const headers = { Authorization: `Bearer ${token}` };
    Promise.all([
      fetch(`${API_URL}/api/v1/ui/real/employees`, { headers }).then((r) => r.json()),
      fetch(`${API_URL}/api/v1/ui/real/videos`, { headers }).then((r) => r.json()),
    ])
      .then(([empData, vidData]) => {
        setEmployees(empData.employees || []);
        setVideos(vidData.items || []);
      })
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!uploadVideo) { setUploadVideoUrl(""); return; }
    const url = URL.createObjectURL(uploadVideo);
    setUploadVideoUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [uploadVideo]);

  useEffect(() => {
    if (!uploadRef) { setUploadRefUrl(""); return; }
    const url = URL.createObjectURL(uploadRef);
    setUploadRefUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [uploadRef]);

  useEffect(() => {
    if (cameraOpen && liveVideoRef.current && streamRef.current) {
      liveVideoRef.current.srcObject = streamRef.current;
    }
  }, [cameraOpen]);

  useEffect(() => {
    if (refCameraOpen && refVideoRef.current && refStreamRef.current) {
      refVideoRef.current.srcObject = refStreamRef.current;
    }
  }, [refCameraOpen]);

  useEffect(() => {
    if (videoInputMode !== "dataset" || !uploadVideoId) {
      setDatasetVideoUrl("");
      setDatasetVideoLoading(false);
      return;
    }
    const ctrl = new AbortController();
    let objectUrl = "";
    setDatasetVideoLoading(true);
    const token = localStorage.getItem("ukz17_token");
    fetch(`${API_URL}/api/v1/ui/real/video/${encodeURIComponent(uploadVideoId)}`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: ctrl.signal,
    })
      .then((r) => {
        if (!r.ok) throw new Error("Не удалось загрузить видео");
        return r.blob();
      })
      .then((blob) => {
        objectUrl = URL.createObjectURL(blob);
        setDatasetVideoUrl(objectUrl);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setDatasetVideoUrl("");
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setDatasetVideoLoading(false);
      });
    return () => {
      ctrl.abort();
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [videoInputMode, uploadVideoId]);

  useEffect(() => {
    return () => {
      if (timerRef.current) clearInterval(timerRef.current);
      if (recorderRef.current && recorderRef.current.state !== "inactive") {
        try { recorderRef.current.stop(); } catch {}
      }
      if (streamRef.current) {
        streamRef.current.getTracks().forEach((t) => t.stop());
        streamRef.current = null;
      }
      if (refStreamRef.current) {
        refStreamRef.current.getTracks().forEach((t) => t.stop());
        refStreamRef.current = null;
      }
    };
  }, []);

  function stopCameraStream() {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      try { recorderRef.current.stop(); } catch {}
    }
    recorderRef.current = null;
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    setRecording(false);
    setCameraOpen(false);
    setRecordSeconds(0);
  }

  function stopRefCameraStream() {
    if (refStreamRef.current) {
      refStreamRef.current.getTracks().forEach((t) => t.stop());
      refStreamRef.current = null;
    }
    setRefCameraOpen(false);
  }

  async function startRefCamera() {
    setRefCameraError("");
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setRefCameraError("Браузер не поддерживает доступ к камере.");
      return;
    }
    try {
      stopCameraStream();
      stopRefCameraStream();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      refStreamRef.current = stream;
      setRefInputMode("camera");
      setRefCameraOpen(true);
    } catch {
      setRefCameraError("Нет доступа к камере для снимка эталона.");
    }
  }

  function captureRefSnapshot() {
    const vid = refVideoRef.current;
    if (!vid || vid.videoWidth === 0) return;
    const canvas = document.createElement("canvas");
    canvas.width = vid.videoWidth;
    canvas.height = vid.videoHeight;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(vid, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      if (!blob) return;
      const file = new File([blob], `ref_${Date.now()}.jpg`, { type: "image/jpeg" });
      setUploadRef(file);
      setUploadSubjectRef("");
      stopRefCameraStream();
      setRefInputMode("file");
    }, "image/jpeg", 0.92);
  }

  function applyDemoPair(samePerson: boolean) {
    stopCameraStream();
    stopRefCameraStream();
    const withVideo = employees.find((e) => videos.some((v) => v.subject_ref === e.subject_ref));
    if (!withVideo) return;
    const ownVideo = videos.find((v) => v.subject_ref === withVideo.subject_ref);
    const otherVideo = videos.find((v) => v.subject_ref && v.subject_ref !== withVideo.subject_ref);
    const chosenVid = samePerson ? ownVideo : (otherVideo || ownVideo);
    setUploadRef(null);
    setUploadVideo(null);
    setUploadSubjectRef(withVideo.subject_ref);
    setRefInputMode("dataset");
    if (chosenVid) {
      setUploadVideoId(chosenVid.video_id);
      setVideoInputMode("dataset");
    }
  }

  async function startCamera() {
    stopRefCameraStream();
    setCameraError("");
    if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
      setCameraError("Браузер не поддерживает доступ к камере (требуется HTTPS или localhost).");
      return;
    }
    if (typeof MediaRecorder === "undefined") {
      setCameraError("Запись видео (MediaRecorder) не поддерживается этим браузером.");
      return;
    }
    try {
      stopCameraStream();
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: "user", width: { ideal: 640 }, height: { ideal: 480 } },
        audio: false,
      });
      streamRef.current = stream;
      setVideoInputMode("camera");
      setCameraOpen(true);
    } catch {
      setCameraError("Не удалось получить доступ к камере. Проверьте разрешения браузера или загрузите файл.");
    }
  }

  function stopRecording() {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    if (recorderRef.current && recorderRef.current.state !== "inactive") {
      recorderRef.current.stop();
    }
  }

  function startRecording() {
    const stream = streamRef.current;
    if (!stream || recording) return;
    setCameraError("");
    const mimeCandidates = [
      "video/webm;codecs=vp9",
      "video/webm;codecs=vp8",
      "video/webm",
      "video/mp4",
    ];
    const chosenMime = mimeCandidates.find((m) => MediaRecorder.isTypeSupported(m)) || "";
    const recorder = chosenMime ? new MediaRecorder(stream, { mimeType: chosenMime }) : new MediaRecorder(stream);
    chunksRef.current = [];
    recorder.ondataavailable = (ev) => {
      if (ev.data && ev.data.size > 0) chunksRef.current.push(ev.data);
    };
    recorder.onstop = () => {
      const mime = recorder.mimeType || chosenMime || "video/webm";
      const blob = new Blob(chunksRef.current, { type: mime });
      const ext = mime.includes("mp4") ? "mp4" : "webm";
      const file = new File([blob], `camera_${Date.now()}.${ext}`, { type: mime });
      setUploadVideo(file);
      stopCameraStream();
      setVideoInputMode("file");
    };
    recorderRef.current = recorder;
    recorder.start(200);
    setRecording(true);
    setRecordSeconds(0);
    const startedAt = Date.now();
    timerRef.current = setInterval(() => {
      const elapsed = (Date.now() - startedAt) / 1000;
      setRecordSeconds(elapsed);
      if (elapsed >= 4.0) {
        stopRecording();
      }
    }, 100);
  }

  async function runArchiveVerify() {
    if (!selectedSubject || !selectedVideo) return;
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const token = localStorage.getItem("ukz17_token");
      const res = await fetch(`${API_URL}/api/v1/ui/real/verify`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          subject_ref: selectedSubject,
          video_id: selectedVideo,
        }),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || "Ошибка верификации");
      }
      setResult(await res.json());
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  async function runUploadVerify() {
    const hasVideo = videoInputMode === "dataset" ? Boolean(uploadVideoId) : Boolean(uploadVideo);
    const hasRef = Boolean(uploadRef || uploadSubjectRef);
    if (!hasVideo || !hasRef) return;
    setLoading(true);
    setError("");
    setResult(null);
    try {
      const token = localStorage.getItem("ukz17_token");
      const fd = new FormData();
      if (videoInputMode === "dataset" && uploadVideoId) {
        fd.append("video_id", uploadVideoId);
      } else if (uploadVideo) {
        fd.append("video", uploadVideo);
      }
      if (uploadRef) {
        fd.append("reference", uploadRef);
      } else if (uploadSubjectRef) {
        fd.append("subject_ref", uploadSubjectRef);
      }
      const res = await fetch(`${API_URL}/api/v1/ui/verify/upload`, {
        method: "POST",
        headers: { Authorization: `Bearer ${token}` },
        body: fd,
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({ detail: res.statusText }));
        throw new Error(err.detail || "Ошибка верификации");
      }
      setResult(await res.json());
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  function reset() {
    stopCameraStream();
    stopRefCameraStream();
    setResult(null);
    setError("");
  }

  const filteredEmployees = employees.filter((e) => {
    const q = empSearch.toLowerCase();
    return (
      e.full_name.toLowerCase().includes(q) ||
      e.tabelny.toLowerCase().includes(q) ||
      e.subject_ref.toLowerCase().includes(q)
    );
  });

  const filteredVideos = videos
    .filter((v) => {
      if (onlySubjectVideos && selectedSubject && v.subject_ref !== selectedSubject) {
        return false;
      }
      return v.video_id.toLowerCase().includes(vidSearch.toLowerCase());
    })
    .slice(0, 100);

  const selectedEmpObj = employees.find((e) => e.subject_ref === selectedSubject);

  return (
    <div className="p-8 max-w-6xl space-y-6">
      <div className="flex items-start justify-between">
        <div>
          <h1 className="text-3xl font-bold tracking-tight text-white">
            Верификация личности (1:1)
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Сравнение видео с камеры против конкретного эталонного фото по ТЗ УКЗ-17
          </p>
        </div>
        {result && (
          <button
            onClick={reset}
            className="px-4 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-sm text-slate-300 flex items-center gap-2"
          >
            <RefreshCw className="w-4 h-4" /> Новая проверка
          </button>
        )}
      </div>

      {!result && (
        <>
          <div className="flex gap-2 border-b border-slate-800 pb-2">
            <button
              onClick={() => { stopCameraStream(); stopRefCameraStream(); setTab("archive"); }}
              className={cn(
                "px-4 py-2 rounded-lg text-sm font-medium transition",
                tab === "archive"
                  ? "bg-blue-500/10 text-blue-400 border border-blue-500/20"
                  : "text-slate-400 hover:text-white"
              )}
            >
              Из архива (1:1)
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
              Загрузка / Камера (1:1)
            </button>
          </div>

          {tab === "archive" && (
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="glass rounded-xl p-6 space-y-4">
                <h3 className="font-semibold text-white flex items-center gap-2">
                  <User className="w-5 h-5 text-blue-400" />
                  1. Эталон субъекта ({employees.length})
                </h3>
                <input
                  type="text"
                  value={empSearch}
                  onChange={(e) => setEmpSearch(e.target.value)}
                  placeholder="Поиск по ФИО, табельному или ref…"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white"
                />
                <div className="max-h-72 overflow-y-auto border border-slate-800 rounded-lg divide-y divide-slate-800/50">
                  {filteredEmployees.map((e) => (
                    <button
                      key={e.subject_ref}
                      onClick={() => setSelectedSubject(e.subject_ref)}
                      className={cn(
                        "w-full text-left px-3 py-2.5 flex items-center gap-3 hover:bg-slate-800/50 transition text-sm",
                        selectedSubject === e.subject_ref
                          ? "bg-blue-500/10 text-blue-400"
                          : "text-white"
                      )}
                    >
                      {e.preview ? (
                        <img
                          src={`data:image/jpeg;base64,${e.preview}`}
                          alt={e.full_name}
                          className="w-10 h-10 rounded object-cover border border-slate-700 shrink-0"
                        />
                      ) : (
                        <div className="w-10 h-10 rounded bg-slate-800 shrink-0" />
                      )}
                      <div className="min-w-0">
                        <div className="font-medium truncate">{e.full_name}</div>
                        <div className="text-xs text-slate-400 font-mono truncate">
                          Таб. {e.tabelny} · {e.subject_ref.slice(0, 12)}…
                        </div>
                      </div>
                    </button>
                  ))}
                </div>
                {selectedEmpObj && (
                  <div className="text-xs text-emerald-400">
                    Выбран эталон: {selectedEmpObj.full_name} ({selectedEmpObj.tabelny})
                  </div>
                )}
              </div>

              <div className="glass rounded-xl p-6 space-y-4">
                <div className="flex items-center justify-between">
                  <h3 className="font-semibold text-white flex items-center gap-2">
                    <Video className="w-5 h-5 text-blue-400" />
                    2. Видео с камеры ({videos.length})
                  </h3>
                  <label className="flex items-center gap-2 text-xs text-slate-400 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={onlySubjectVideos}
                      onChange={(e) => setOnlySubjectVideos(e.target.checked)}
                      className="rounded border-slate-700"
                    />
                    Только выбранного субъекта
                  </label>
                </div>
                <input
                  type="text"
                  value={vidSearch}
                  onChange={(e) => setVidSearch(e.target.value)}
                  placeholder="Поиск по ID видео…"
                  className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white"
                />
                <div className="max-h-72 overflow-y-auto border border-slate-800 rounded-lg divide-y divide-slate-800/50">
                  {filteredVideos.map((v) => (
                    <button
                      key={v.video_id}
                      onClick={() => setSelectedVideo(v.video_id)}
                      className={cn(
                        "w-full text-left px-3 py-2.5 hover:bg-slate-800/50 transition text-sm",
                        selectedVideo === v.video_id
                          ? "bg-blue-500/10 text-blue-400"
                          : "text-white"
                      )}
                    >
                      <div className="font-mono text-xs truncate">{v.video_id}</div>
                      {v.subject_ref && (
                        <div className="text-[11px] text-slate-500 font-mono">
                          субъект: {v.subject_ref.slice(0, 14)}…
                        </div>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {tab === "upload" && (
            <div className="space-y-4">
              {employees.length > 0 && videos.length > 0 && (
                <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 rounded-xl bg-slate-900/60 border border-slate-800">
                  <div className="text-xs text-slate-400 flex items-center gap-2">
                    <Sparkles className="w-4 h-4 text-blue-400 shrink-0" />
                    <span>Быстрая подстановка для демонстрации ({employees.length} эталонов · {videos.length} видео):</span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => applyDemoPair(true)}
                      className="px-3 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 hover:bg-emerald-500/20 text-xs text-emerald-300 font-medium transition"
                    >
                      Демо: Совпадение (1:1)
                    </button>
                    <button
                      type="button"
                      onClick={() => applyDemoPair(false)}
                      className="px-3 py-1.5 rounded-lg bg-red-500/10 border border-red-500/30 hover:bg-red-500/20 text-xs text-red-300 font-medium transition"
                    >
                      Демо: Другой человек
                    </button>
                  </div>
                </div>
              )}

              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="glass rounded-xl p-6 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="font-semibold text-white flex items-center gap-2">
                      <Video className="w-5 h-5 text-blue-400" />
                      1. Видео с камеры
                    </h3>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => { stopCameraStream(); setVideoInputMode("file"); }}
                        className={cn(
                          "px-2.5 py-1 rounded-md text-xs font-medium border transition",
                          videoInputMode === "file"
                            ? "bg-blue-500/15 border-blue-500/40 text-blue-300"
                            : "border-slate-800 text-slate-400 hover:text-white"
                        )}
                      >
                        Файл
                      </button>
                      <button
                        type="button"
                        onClick={startCamera}
                        className={cn(
                          "px-2.5 py-1 rounded-md text-xs font-medium border transition flex items-center gap-1.5",
                          videoInputMode === "camera"
                            ? "bg-red-500/15 border-red-500/40 text-red-300"
                            : "border-slate-800 text-slate-300 hover:border-blue-500/40 hover:text-white"
                        )}
                      >
                        <Camera className="w-3.5 h-3.5" />
                        Записать с камеры
                      </button>
                      {videos.length > 0 && (
                        <button
                          type="button"
                          onClick={() => { stopCameraStream(); setVideoInputMode("dataset"); }}
                          className={cn(
                            "px-2.5 py-1 rounded-md text-xs font-medium border transition flex items-center gap-1.5",
                            videoInputMode === "dataset"
                              ? "bg-blue-500/15 border-blue-500/40 text-blue-300"
                              : "border-slate-800 text-slate-300 hover:border-blue-500/40 hover:text-white"
                          )}
                        >
                          <Database className="w-3.5 h-3.5" />
                          Из датасета ({videos.length})
                        </button>
                      )}
                    </div>
                  </div>

                  {cameraError && (
                    <div className="px-3 py-2 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
                      {cameraError}
                    </div>
                  )}

                  {videoInputMode === "camera" && cameraOpen ? (
                    <div className="space-y-3">
                      <div className="relative rounded-xl overflow-hidden border border-slate-700 bg-black aspect-video flex items-center justify-center">
                        <video
                          ref={liveVideoRef}
                          autoPlay
                          muted
                          playsInline
                          className="w-full h-full object-cover scale-x-[-1]"
                        />
                        <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                          <div className={cn(
                            "w-36 h-48 rounded-[50%] border-2 border-dashed transition-colors",
                            recording ? "border-red-400/90 shadow-[0_0_24px_rgba(248,113,113,0.35)]" : "border-blue-400/70"
                          )} />
                        </div>
                        <div className="pointer-events-none absolute bottom-2 left-2 right-2 text-center">
                          <span className="inline-block px-2.5 py-1 rounded-md bg-slate-950/80 text-[11px] text-slate-200 border border-slate-800">
                            {recording
                              ? `Запись ${recordSeconds.toFixed(1)} / 4.0 с — смотрите прямо и моргните`
                              : "Поместите лицо в овал и нажмите «Начать запись»"}
                          </span>
                        </div>
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        {!recording ? (
                          <button
                            type="button"
                            onClick={startRecording}
                            className="px-4 py-2 rounded-lg bg-red-600 hover:bg-red-500 text-white text-xs font-medium flex items-center gap-1.5"
                          >
                            <Camera className="w-4 h-4" /> Начать запись (4 с)
                          </button>
                        ) : (
                          <button
                            type="button"
                            onClick={stopRecording}
                            disabled={recordSeconds < 1.0}
                            className="px-4 py-2 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-white text-xs font-medium flex items-center gap-1.5 border border-red-500/40"
                          >
                            <Square className="w-3.5 h-3.5 fill-red-400 text-red-400" /> Остановить ({recordSeconds.toFixed(1)} с)
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => { stopCameraStream(); setVideoInputMode("file"); }}
                          className="px-3 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs text-slate-300"
                        >
                          Отмена
                        </button>
                      </div>
                    </div>
                  ) : videoInputMode === "dataset" ? (
                    <div className="space-y-3">
                      <input
                        type="text"
                        value={uploadVidSearch}
                        onChange={(e) => setUploadVidSearch(e.target.value)}
                        placeholder="Поиск видео по ID или ref…"
                        className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white"
                      />
                      <div className="max-h-48 overflow-y-auto border border-slate-800 rounded-lg divide-y divide-slate-800/50">
                        {videos
                          .filter((v) => {
                            const q = uploadVidSearch.toLowerCase();
                            return v.video_id.toLowerCase().includes(q) || (v.subject_ref || "").toLowerCase().includes(q);
                          })
                          .slice(0, 60)
                          .map((v) => (
                            <button
                              key={v.video_id}
                              type="button"
                              onClick={() => { setUploadVideoId(v.video_id); setUploadVideo(null); }}
                              className={cn(
                                "w-full text-left px-3 py-2 hover:bg-slate-800/50 transition text-xs",
                                uploadVideoId === v.video_id ? "bg-blue-500/10 text-blue-300" : "text-white"
                              )}
                            >
                              <div className="font-mono truncate">{v.video_id}</div>
                              {v.subject_ref && (
                                <div className="text-[11px] text-slate-500 font-mono">
                                  субъект: {v.subject_ref.slice(0, 14)}…
                                </div>
                              )}
                            </button>
                          ))}
                      </div>
                      {datasetVideoLoading && (
                        <div className="text-xs text-slate-400 flex items-center gap-2">
                          <Loader2 className="w-3.5 h-3.5 animate-spin" /> Загрузка превью видео…
                        </div>
                      )}
                      {datasetVideoUrl && (
                        <video
                          src={datasetVideoUrl}
                          controls
                          className="w-full max-h-56 rounded-lg border border-slate-800 bg-black"
                        />
                      )}
                    </div>
                  ) : (
                    <>
                      <label className="flex items-center gap-3 px-4 py-6 rounded-xl border-2 border-dashed border-slate-700 hover:border-blue-500/50 cursor-pointer transition">
                        <Video className="w-7 h-7 text-blue-400 shrink-0" />
                        <div className="min-w-0">
                          <div className="text-sm text-white truncate">
                            {uploadVideo ? uploadVideo.name : "Выбрать видео (mp4/mov/webm)"}
                          </div>
                          {uploadVideo && (
                            <div className="text-xs text-emerald-400 mt-1">
                              ✓ {Math.round(uploadVideo.size / 1024)} KB
                            </div>
                          )}
                        </div>
                        <input
                          type="file"
                          accept="video/*"
                          onChange={(e) => { setUploadVideo(e.target.files?.[0] || null); setUploadVideoId(""); }}
                          className="hidden"
                        />
                      </label>
                      {uploadVideoUrl && (
                        <div className="space-y-2">
                          <video
                            src={uploadVideoUrl}
                            controls
                            className="w-full max-h-60 rounded-lg border border-slate-800 bg-black"
                          />
                          <button
                            type="button"
                            onClick={startCamera}
                            className="px-3 py-1.5 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs text-slate-300 inline-flex items-center gap-1.5"
                          >
                            <RotateCcw className="w-3.5 h-3.5" /> Переснять с камеры
                          </button>
                        </div>
                      )}
                    </>
                  )}
                </div>

                <div className="glass rounded-xl p-6 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h3 className="font-semibold text-white flex items-center gap-2">
                      <ImageIcon className="w-5 h-5 text-blue-400" />
                      2. Эталонное фото (1:1)
                    </h3>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <button
                        type="button"
                        onClick={() => { stopRefCameraStream(); setRefInputMode("file"); }}
                        className={cn(
                          "px-2.5 py-1 rounded-md text-xs font-medium border transition",
                          refInputMode === "file"
                            ? "bg-blue-500/15 border-blue-500/40 text-blue-300"
                            : "border-slate-800 text-slate-400 hover:text-white"
                        )}
                      >
                        Файл
                      </button>
                      <button
                        type="button"
                        onClick={startRefCamera}
                        className={cn(
                          "px-2.5 py-1 rounded-md text-xs font-medium border transition flex items-center gap-1.5",
                          refInputMode === "camera"
                            ? "bg-blue-500/15 border-blue-500/40 text-blue-300"
                            : "border-slate-800 text-slate-300 hover:border-blue-500/40 hover:text-white"
                        )}
                      >
                        <Camera className="w-3.5 h-3.5" />
                        Снять фото
                      </button>
                      {employees.length > 0 && (
                        <button
                          type="button"
                          onClick={() => { stopRefCameraStream(); setRefInputMode("dataset"); }}
                          className={cn(
                            "px-2.5 py-1 rounded-md text-xs font-medium border transition flex items-center gap-1.5",
                            refInputMode === "dataset"
                              ? "bg-blue-500/15 border-blue-500/40 text-blue-300"
                              : "border-slate-800 text-slate-300 hover:border-blue-500/40 hover:text-white"
                          )}
                        >
                          <Database className="w-3.5 h-3.5" />
                          Из датасета ({employees.length})
                        </button>
                      )}
                    </div>
                  </div>

                  {refCameraError && (
                    <div className="px-3 py-2 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
                      {refCameraError}
                    </div>
                  )}

                  {refInputMode === "camera" && refCameraOpen ? (
                    <div className="space-y-3">
                      <div className="relative rounded-xl overflow-hidden border border-slate-700 bg-black aspect-video flex items-center justify-center">
                        <video
                          ref={refVideoRef}
                          autoPlay
                          muted
                          playsInline
                          className="w-full h-full object-cover scale-x-[-1]"
                        />
                      </div>
                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={captureRefSnapshot}
                          className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium flex items-center gap-1.5"
                        >
                          <Camera className="w-4 h-4" /> Сделать снимок эталона
                        </button>
                        <button
                          type="button"
                          onClick={() => { stopRefCameraStream(); setRefInputMode("file"); }}
                          className="px-3 py-2 rounded-lg border border-slate-700 hover:bg-slate-800 text-xs text-slate-300"
                        >
                          Отмена
                        </button>
                      </div>
                    </div>
                  ) : refInputMode === "dataset" ? (
                    <div className="space-y-3">
                      <input
                        type="text"
                        value={uploadRefSearch}
                        onChange={(e) => setUploadRefSearch(e.target.value)}
                        placeholder="Поиск эталона по ФИО, табельному…"
                        className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-800 text-sm text-white"
                      />
                      <div className="max-h-48 overflow-y-auto border border-slate-800 rounded-lg divide-y divide-slate-800/50">
                        {employees
                          .filter((e) => {
                            const q = uploadRefSearch.toLowerCase();
                            return (
                              e.full_name.toLowerCase().includes(q) ||
                              e.tabelny.toLowerCase().includes(q) ||
                              e.subject_ref.toLowerCase().includes(q)
                            );
                          })
                          .map((e) => (
                            <button
                              key={e.subject_ref}
                              type="button"
                              onClick={() => { setUploadSubjectRef(e.subject_ref); setUploadRef(null); }}
                              className={cn(
                                "w-full text-left px-3 py-2 flex items-center gap-3 hover:bg-slate-800/50 transition text-xs",
                                uploadSubjectRef === e.subject_ref ? "bg-blue-500/10 text-blue-300" : "text-white"
                              )}
                            >
                              {e.preview ? (
                                <img
                                  src={`data:image/jpeg;base64,${e.preview}`}
                                  alt={e.full_name}
                                  className="w-9 h-9 rounded object-cover border border-slate-700 shrink-0"
                                />
                              ) : (
                                <div className="w-9 h-9 rounded bg-slate-800 shrink-0" />
                              )}
                              <div className="min-w-0">
                                <div className="font-medium truncate">{e.full_name}</div>
                                <div className="text-[11px] text-slate-400 font-mono truncate">
                                  Таб. {e.tabelny} · {e.subject_ref.slice(0, 12)}…
                                </div>
                              </div>
                            </button>
                          ))}
                      </div>
                      {(() => {
                        const picked = employees.find((e) => e.subject_ref === uploadSubjectRef);
                        if (!picked) return null;
                        return (
                          <div className="flex items-center gap-3 p-2.5 rounded-lg bg-slate-950 border border-slate-800">
                            {picked.preview && (
                              <img
                                src={`data:image/jpeg;base64,${picked.preview}`}
                                alt={picked.full_name}
                                className="w-16 h-16 rounded object-cover border border-slate-700 shrink-0"
                              />
                            )}
                            <div className="min-w-0 text-xs">
                              <div className="font-semibold text-emerald-400 truncate">Выбран эталон: {picked.full_name}</div>
                              <div className="text-slate-400 font-mono">Таб. {picked.tabelny}</div>
                            </div>
                          </div>
                        );
                      })()}
                    </div>
                  ) : (
                    <>
                      <label className="flex items-center gap-3 px-4 py-6 rounded-xl border-2 border-dashed border-slate-700 hover:border-blue-500/50 cursor-pointer transition">
                        <ImageIcon className="w-7 h-7 text-blue-400 shrink-0" />
                        <div className="min-w-0">
                          <div className="text-sm text-white truncate">
                            {uploadRef ? uploadRef.name : "Загрузить эталонное фото (jpg/png)"}
                          </div>
                          {uploadRef && (
                            <div className="text-xs text-emerald-400 mt-1">
                              ✓ {Math.round(uploadRef.size / 1024)} KB
                            </div>
                          )}
                        </div>
                        <input
                          type="file"
                          accept="image/*"
                          onChange={(e) => {
                            setUploadRef(e.target.files?.[0] || null);
                            setUploadSubjectRef("");
                          }}
                          className="hidden"
                        />
                      </label>
                      {uploadRefUrl && (
                        <img
                          src={uploadRefUrl}
                          alt="Эталон"
                          className="max-h-48 rounded-lg border border-slate-800 object-contain"
                        />
                      )}
                    </>
                  )}
                </div>
              </div>
            </div>
          )}

          <div className="flex items-center gap-3">
            <button
              onClick={tab === "archive" ? runArchiveVerify : runUploadVerify}
              disabled={
                loading ||
                (tab === "archive"
                  ? !selectedSubject || !selectedVideo
                  : (videoInputMode === "dataset" ? !uploadVideoId : !uploadVideo) || (!uploadRef && !uploadSubjectRef))
              }
              className="px-6 py-3 rounded-lg bg-blue-500 text-white font-medium hover:bg-blue-600 disabled:opacity-40 flex items-center gap-2"
            >
              {loading ? (
                <Loader2 className="w-5 h-5 animate-spin" />
              ) : (
                <Play className="w-5 h-5" />
              )}
              {loading ? "Выполняется 1:1 верификация…" : "Проверить 1:1"}
            </button>
          </div>

          {error && (
            <div className="px-4 py-3 rounded-lg bg-red-500/10 border border-red-500/30 text-sm text-red-400">
              {error}
            </div>
          )}
        </>
      )}

      {result && <VerifyResultView result={result} />}
    </div>
  );
}

function VerifyResultView({ result }: { result: VerifyResult }) {
  const score = result.match_score ?? 0;
  const threshold = result.threshold ?? 0.31;

  let title = "НЕ ОЦЕНИВАЕТСЯ";
  let sub = "Недостаточно данных или сбой проверки качества";
  let Icon = AlertCircle;
  let color = "text-slate-300";
  let bg = "bg-slate-500/10 border-slate-500/30";

  if (result.status === "verified") {
    title = "ЛИЧНОСТЬ ПОДТВЕРЖДЕНА";
    sub = "1:1 совпадение выше порога, качество и liveness в норме";
    Icon = ShieldCheck;
    color = "text-emerald-400";
    bg = "bg-emerald-500/10 border-emerald-500/30";
  } else if (result.status === "manual_review") {
    title = "ТРЕБУЕТСЯ РУЧНАЯ ПРОВЕРКА";
    sub = "Сессия направлена в очередь оператора";
    Icon = ShieldAlert;
    color = "text-amber-400";
    bg = "bg-amber-500/10 border-amber-500/30";
  } else if (result.status === "not_verified") {
    title = "ЛИЧНОСТЬ НЕ ПОДТВЕРЖДЕНА";
    sub = "1:1 совпадение ниже допустимого порога или liveness не пройден";
    Icon = ShieldX;
    color = "text-red-400";
    bg = "bg-red-500/10 border-red-500/30";
  }

  return (
    <div className="space-y-4">
      <div className={cn("rounded-xl border p-6 flex flex-wrap items-center justify-between gap-4", bg)}>
        <div className="flex items-center gap-4">
          <Icon className={cn("w-11 h-11 shrink-0", color)} />
          <div>
            <div className={cn("text-2xl font-bold", color)}>{title}</div>
            <div className="text-sm text-slate-400 mt-1">{sub}</div>
          </div>
        </div>
        <Link
          href={`/sessions/${result.verification_session_id}`}
          className="px-4 py-2 rounded-lg bg-slate-900 border border-slate-700 hover:bg-slate-800 text-sm text-white flex items-center gap-2"
        >
          Открыть сессию и УКЗ-14 <ExternalLink className="w-4 h-4" />
        </Link>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="glass rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">Эталонное фото (1:1)</h3>
          {result.reference_preview ? (
            <img
              src={`data:image/jpeg;base64,${result.reference_preview}`}
              alt="Эталон"
              className="w-full max-h-72 object-contain rounded-lg border border-slate-800 bg-slate-950"
            />
          ) : (
            <div className="h-56 bg-slate-900 rounded-lg flex items-center justify-center text-slate-600 text-sm">
              нет превью
            </div>
          )}
          {result.employee && (
            <div className="mt-3 text-xs text-slate-400 space-y-0.5">
              <div className="text-sm font-semibold text-white">{result.employee.full_name}</div>
              <div>Табельный: <span className="font-mono text-slate-200">{result.employee.tabelny}</span> · {result.employee.organization}</div>
            </div>
          )}
          {result.reference_quality_summary && result.reference_quality_summary.status !== "pass" && (
            <div className={cn(
              "mt-2 px-2.5 py-1.5 rounded-lg border text-[11px]",
              result.reference_quality_summary.status === "fail"
                ? "bg-red-500/10 border-red-500/30 text-red-300"
                : "bg-amber-500/10 border-amber-500/30 text-amber-300"
            )}>
              Качество эталона: {result.reference_quality_summary.issues.map(reasonRu).join(", ") || "снижено"} — рекомендуется обновить фото
            </div>
          )}
        </div>

        <div className="glass rounded-xl p-4">
          <h3 className="text-sm font-semibold text-white mb-3">Кадр с камеры (bbox)</h3>
          {result.video_preview ? (
            <img
              src={`data:image/jpeg;base64,${result.video_preview}`}
              alt="Кадр с камеры"
              className="w-full max-h-72 object-contain rounded-lg border border-slate-800 bg-slate-950"
            />
          ) : (
            <div className="h-56 bg-slate-900 rounded-lg flex items-center justify-center text-slate-600 text-sm">
              нет кадра
            </div>
          )}
          <div className="mt-3 flex items-center justify-between text-xs text-slate-400">
            <span className="flex items-center gap-1">
              <Clock className="w-3.5 h-3.5" /> Время: {result.latency_s} с
            </span>
            <span className="font-mono">ID: {result.verification_session_id.slice(0, 12)}…</span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
        {(() => {
          const ipd = result.quality_checks.find((q) => q.name === "interpupillary_distance");
          const geom = result.quality_checks.find((q) => q.name === "landmark_geometry");
          const gm = result.geometry_match;
          const gmCheck = result.quality_checks.find((q) => q.name === "geometry_match");
          const gmStatus = gm?.status || gmCheck?.status;
          const gmScore = gm?.score ?? gmCheck?.value ?? null;
          const s1fail = geom?.status === "fail" || ipd?.status === "fail" || gmStatus === "fail";
          const s1warn = !s1fail && (geom?.status === "warning" || ipd?.status === "warning" || gmStatus === "warning");
          const partMap: Record<string, string> = { eyes: "глаза", nose: "нос", mouth: "рот" };
          const badParts = (gm?.mismatched_parts || []).map((p) => partMap[p] || p);
          return (
            <div className={cn(
              "rounded-lg border px-4 py-2.5 space-y-1",
              s1fail ? "border-red-500/30 bg-red-500/10 text-red-300" : s1warn ? "border-amber-500/30 bg-amber-500/10 text-amber-300" : "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
            )}>
              <div className="flex items-center justify-between">
                <span>1. Глаза, нос, рот (1:1)</span>
                <span className="font-mono font-semibold">
                  {gmScore != null ? `${gmScore.toFixed(2)}` : "—"}
                  {ipd?.value != null ? ` · IPD ${ipd.value.toFixed(0)}px` : ""}
                </span>
              </div>
              {gm && (gm.eye_score != null || gm.nose_score != null || gm.mouth_score != null) && (
                <div className="text-[11px] opacity-85 font-mono flex flex-wrap gap-x-2">
                  {gm.eye_score != null && <span>глаза:{gm.eye_score.toFixed(2)}</span>}
                  {gm.nose_score != null && <span>нос:{gm.nose_score.toFixed(2)}</span>}
                  {gm.mouth_score != null && <span>рот:{gm.mouth_score.toFixed(2)}</span>}
                  {s1fail && badParts.length > 0 && <span>· не совп: {badParts.join(", ")}</span>}
                </div>
              )}
            </div>
          );
        })()}
        <div className={cn(
          "rounded-lg border px-4 py-2.5 flex items-center justify-between",
          score >= threshold ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300" : score >= 0.20 ? "border-amber-500/30 bg-amber-500/10 text-amber-300" : "border-red-500/30 bg-red-500/10 text-red-300"
        )}>
          <span>2. Идентификация 1:1 лица</span>
          <span className="font-mono font-semibold">{result.match_score !== null ? score.toFixed(3) : "—"}</span>
        </div>
        <div className={cn(
          "rounded-lg border px-4 py-2.5 flex items-center justify-between",
          result.liveness?.status === "pass" ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300" : result.liveness?.status === "fail" ? "border-red-500/30 bg-red-500/10 text-red-300" : "border-amber-500/30 bg-amber-500/10 text-amber-300"
        )}>
          <span>3. Антиспуфинг (не фото/экран)</span>
          <span className="font-mono font-semibold">
            {result.liveness?.status === "pass" ? "ЖИВОЙ" : result.liveness?.status === "fail" ? "ПОДМЕНА" : "Н/Д"}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="glass rounded-xl p-5">
          <div className="text-xs text-slate-400 mb-1">1:1 Совпадение</div>
          <div className="text-3xl font-bold text-white font-mono">
            {result.match_score !== null ? score.toFixed(3) : "—"}
          </div>
          <div className="text-xs text-slate-500 mt-1">порог {threshold}</div>
          <div className="h-2 rounded-full bg-slate-800 overflow-hidden mt-3">
            <div
              className={cn(
                "h-full",
                score >= threshold ? "bg-emerald-500" : score >= 0.20 ? "bg-amber-500" : "bg-red-500"
              )}
              style={{ width: `${Math.max(0, Math.min(1, score)) * 100}%` }}
            />
          </div>
        </div>

        <div className="glass rounded-xl p-5">
          <div className="text-xs text-slate-400 mb-1">Этап 3 · Liveness (антиспуфинг)</div>
          <div className={cn(
            "text-2xl font-semibold",
            result.liveness?.status === "pass"
              ? "text-emerald-400"
              : result.liveness?.status === "fail"
              ? "text-red-400"
              : "text-amber-400"
          )}>
            {result.liveness?.status === "pass"
              ? "Живой человек"
              : result.liveness?.status === "fail"
              ? "ПОДМЕНА (фото/экран)"
              : "Не оценён"}
          </div>
          <div className="text-xs text-slate-400 mt-1 font-mono">
            {result.liveness?.score != null ? `PAD score: ${result.liveness.score.toFixed(3)}` : "нет оценки"}
          </div>
          {result.liveness?.signals && (
            <div className="text-[11px] text-slate-500 mt-1.5 flex flex-wrap gap-x-3 gap-y-0.5 font-mono">
              {result.liveness.signals.motion_score != null && <span>динамика: {result.liveness.signals.motion_score.toFixed(2)}</span>}
              {result.liveness.signals.screen_moire_score != null && <span>спектр: {result.liveness.signals.screen_moire_score.toFixed(2)}</span>}
              {result.liveness.signals.bezel_score != null && <span>рамка: {result.liveness.signals.bezel_score.toFixed(2)}</span>}
            </div>
          )}
          <div className="text-[11px] text-slate-500 mt-1">
            метод: {result.liveness?.method || "—"}
          </div>
        </div>

        <div className="glass rounded-xl p-5">
          <div className="text-xs text-slate-400 mb-2">Коды причин</div>
          {result.reason_codes.length === 0 ? (
            <div className="text-sm text-emerald-400">Отклонений не выявлено</div>
          ) : (
            <div className="flex flex-wrap gap-1.5">
              {result.reason_codes.map((c) => (
                <span
                  key={c}
                  className="px-2 py-0.5 rounded bg-slate-800 text-xs text-slate-200"
                >
                  {reasonRu(c)}
                </span>
              ))}
            </div>
          )}
        </div>
      </div>


      {result.exam_data && (
        <div className="glass rounded-xl p-5">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Calendar className="w-4 h-4 text-blue-400" />
              Данные медосмотра (архив ПрМО) · {result.exam_data.exam_date_ru} {result.exam_data.exam_time_ru}
            </h3>
            <span className="text-[11px] text-slate-500">
              Справочно по видео · не передаётся в УКЗ-14
            </span>
          </div>

          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
              <div className="text-xs text-slate-500 mb-1">Пульс</div>
              <div className="text-lg font-bold text-white font-mono">
                {result.exam_data.heart_rate ?? "—"}
                <span className="text-xs text-slate-500 ml-1">уд/мин</span>
              </div>
            </div>

            <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
              <div className="text-xs text-slate-500 mb-1">Давление</div>
              <div className="text-lg font-bold text-white font-mono">
                {result.exam_data.blood_pressure_systolic ?? "—"}/{result.exam_data.blood_pressure_diastolic ?? "—"}
                <span className="text-xs text-slate-500 ml-1">мм</span>
              </div>
            </div>

            <div className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
              <div className="text-xs text-slate-500 mb-1">Температура</div>
              <div className="text-lg font-bold text-white font-mono">
                {result.exam_data.temperature != null ? result.exam_data.temperature.toFixed(1) : "—"}
                <span className="text-xs text-slate-500 ml-1">°C</span>
              </div>
            </div>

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
                {result.exam_data.health_id != null ? result.exam_data.health_id.toFixed(3) : "—"}
              </div>
            </div>
          </div>

          <div className="mt-3 flex flex-wrap gap-2 text-xs">
            {result.exam_data.exam_type && (
              <span className="px-2 py-1 rounded bg-slate-800 text-slate-300">
                Тип: {result.exam_data.exam_type}
              </span>
            )}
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

      {result.quality_checks.length > 0 && (
        <div className="glass rounded-xl p-5">
          <h3 className="text-sm font-semibold text-white mb-3">Проверки качества</h3>
          <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
            {result.quality_checks.map((q) => (
              <div key={q.name} className="p-3 rounded-lg bg-slate-900/50 border border-slate-800">
                <div className="text-xs text-slate-400">{QUALITY_NAMES_RU[q.name] || q.name}</div>
                <div className="font-mono text-sm text-white mt-0.5">
                  {q.value != null ? q.value.toFixed(2) : "—"}
                </div>
                <div className={cn(
                  "text-[11px] mt-1 inline-block px-1.5 py-0.5 rounded",
                  q.status === "pass" ? "bg-emerald-500/10 text-emerald-400"
                    : q.status === "warning" ? "bg-amber-500/10 text-amber-400"
                    : q.status === "fail" ? "bg-red-500/10 text-red-400"
                    : "bg-slate-500/10 text-slate-400"
                )}>
                  {q.status === "pass" ? "норма" : q.status === "warning" ? "внимание" : q.status === "fail" ? "провал" : "н/д"}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
