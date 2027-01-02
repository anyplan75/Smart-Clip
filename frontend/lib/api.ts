export type NasStatus = {
  configured: boolean;
  connected: boolean;
  writable: boolean;
  free_bytes: number | null;
  path: string | null;
  entered_path?: string | null;
  folder_rule?: string;
  error: string | null;
};

export type SystemStatus = {
  ready: boolean;
  nas: NasStatus;
  gemini: { configured: boolean; error: string | null };
  openai?: { configured: boolean; error: string | null };
  anthropic?: { configured: boolean; error: string | null };
  errors: string[];
  max_veo_photos?: number;
  public_server_url?: string | null;
};

export type FolderScan = {
  path: string;
  kind: string;
  video_count: number;
  photo_count: number;
  skipped_clips: number;
  has_photos: boolean;
  style_card?: Record<string, unknown> | null;
  style_card_sections?: StyleCardSections | null;
  clips_meta?: { path: string; role: string; reason?: string; score?: number }[] | null;
};

export type NasFolder = {
  name: string;
  path: string;
  video_count: number | null;
  photo_count: number | null;
  kind: string;
};

export type EditJob = {
  id: string;
  status: string;
  source_folder: string | null;
  output_dir: string | null;
  message: string | null;
  scan: FolderScan;
  settings: Record<string, unknown>;
  errors: { message: string }[];
  progress: { percent: number; message: string; stage: string } | null;
  bgm: { id: string; path: string; title: string; selected: number }[];
  steps?: EditStep[];
  percent?: number;
  result?: {
    folder: string;
    mac_folder: string;
    files: {
      label: string;
      path: string;
      mac_path: string;
      name?: string;
      exists: boolean;
      timeline?: boolean;
      media_root?: string;
    }[];
  };
  created_at?: string;
  updated_at?: string;
};

/** Final Cut Pro가 원본을 여는 위치(NAS 기본, 외장 SSD 등). */
export type MediaRoots = {
  default: string;
  last: string;
  recent: string[];
};

export type EditStep = {
  id: string;
  label: string;
  status: "pending" | "running" | "done" | "skipped" | "failed";
  done: number | null;
  total: number | null;
  detail: string;
  started_at: string | null;
  finished_at: string | null;
};

export type Preset = {
  id: string;
  name: string;
  criteria: string;
  keep_notes?: string;
  avoid_notes?: string;
  mood_notes?: string;
  people_notes?: string;
  scene_notes?: string;
  length_notes?: string;
  edit_keep?: string;
  edit_avoid?: string;
  edit_mood?: string;
  edit_people?: string;
  edit_scenes?: string;
  edit_length?: string;
  edit_style?: string;
  mode: string;
  min_len: number | null;
  max_len: number | null;
  pad_before: number;
  pad_after: number;
  max_clips: string;
  auto_save: number;
  auto_score: number;
};

export type Candidate = {
  id: string;
  start_sec: number;
  end_sec: number;
  score: number;
  reason: string;
  captions: string;
  thumb_name: string | null;
  selected: number;
  role?: string;
  video_title: string;
  youtube_id: string | null;
  video_duration: number | null;
};

export type StyleCardSectionRow = {
  key: string;
  label: string;
  value: string;
  applies: boolean;
  reference_only: boolean;
};

export type StyleCardSections = {
  extract: StyleCardSectionRow[];
  edit: StyleCardSectionRow[];
};

export type StyleCardAnalyzeResult = {
  style_card_id: string;
  style_card: Record<string, unknown>;
  sections: StyleCardSections;
  source: string;
  cached: boolean;
  fingerprint: string;
  reference_max_duration_sec: number;
};

export type Job = {
  id: string;
  status: string;
  title: string | null;
  message: string | null;
  output_dir: string | null;
  settings?: Record<string, unknown>;
  urls?: string[];
  created_at?: string;
  videos: { id: string; title: string; status: string; error: string | null; error_short?: string }[];
  candidates: Candidate[];
  errors: { message: string; message_short?: string }[];
  progress: { percent: number; message: string; stage: string; video_row_id?: string | null } | null;
  excluded_count?: number;
};

export type JobSummary = {
  id: string;
  status: string;
  title: string | null;
  message: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  video_count: number;
  done_count: number;
  failed_count: number;
  waiting_count: number;
  skipped_count?: number;
};

export type StudioCard = {
  id: string;
  kind: string;
  source_type?: string;
  title: string;
  scene_title?: string;
  filename?: string;
  shot?: string;
  shot_label?: string;
  place?: string;
  color?: string;
  emotion?: string;
  energy?: number | null;
  reason?: string;
  duration?: number;
  start?: number;
  path?: string;
  act?: string;
  act_label?: string;
  excluded?: boolean;
  motion?: string;
  thumb_name?: string | null;
  captions?: string;
  url?: string;
};

export type StudioJob = {
  id: string;
  status: string;
  message: string | null;
  output_dir: string | null;
  settings: Record<string, unknown>;
  scan: {
    cards?: StudioCard[];
    bgm?: { id: string; path: string; title: string; selected: number }[];
    notes?: string[];
    meta_note?: string;
    hq_download?: boolean;
    report?: Record<string, unknown>;
  };
  errors: { message: string }[];
  progress: { percent: number; message: string; stage: string } | null;
  percent?: number;
  summary?: {
    clip_count: number;
    total_duration: number;
    ratio: string;
    resolution: string;
    bgm_title: string;
    fcpxml: string;
  };
  result?: {
    folder: string;
    mac_folder: string;
    finder_mac_only?: boolean;
    files: { label: string; path: string; mac_path: string; name?: string; exists: boolean }[];
  };
};

export type YoutubeSaveJob = {
  id: string;
  status: string;
  kind: "video" | "audio" | string;
  message: string | null;
  output_dir: string | null;
  percent?: number;
  progress?: { percent: number; message: string; stage: string } | null;
  result?: {
    folder: string;
    mac_folder: string;
    audio_note?: string | null;
    files: { title?: string; path: string; mac_path: string; name?: string; ext?: string; note?: string; exists: boolean }[];
  };
};

export const SERVER_URL_KEY = "[Smart-Clip]_serverUrl";

export function jobStatusLabel(status: string): string {
  if (status === "queued") return "대기";
  if (status === "expanding") return "목록 읽는 중";
  if (status === "analyzing") return "분석 중";
  if (status === "extracting") return "저장 중";
  if (status === "review") return "검토";
  if (status === "done") return "완료";
  if (status === "failed") return "실패";
  if (status === "cancelled") return "중단";
  return status;
}

export function summariesFromJobs(jobs: Job[], summaries?: JobSummary[]): JobSummary[] {
  if (summaries?.length) return summaries;
  return jobs.map((job) => {
    const videos = job.videos || [];
    return {
      id: job.id,
      status: job.status,
      title: job.title,
      message: job.message,
      created_at: job.created_at,
      video_count: videos.length,
      done_count: videos.filter((item) => item.status === "analyzed" || item.status === "saved").length,
      failed_count: videos.filter((item) => item.status === "failed" || item.status === "cancelled").length,
      waiting_count: videos.filter((item) => ["queued", "retry", "running"].includes(item.status)).length,
      skipped_count: videos.filter((item) => item.status === "skipped").length,
    };
  });
}

export function isNativeApp(): boolean {
  if (typeof window === "undefined") return false;
  const cap = (window as Window & { Capacitor?: { isNativePlatform?: () => boolean } }).Capacitor;
  if (cap?.isNativePlatform?.()) return true;
  const protocol = window.location.protocol;
  if (protocol === "capacitor:" || protocol === "ionic:") return true;
  // 웹은 43130번에서 /api 중계를 쓰고, 앱 안의 화면은 서버 주소가 필요합니다.
  return window.location.port !== "43130";
}

/** 아이폰·아이패드에서는 끌어다 놓기를 쓰지 않습니다. */
export function isIosLike(): boolean {
  if (typeof window === "undefined") return false;
  if (isNativeApp()) return true;
  const ua = navigator.userAgent || "";
  if (/iPad|iPhone|iPod/.test(ua)) return true;
  // 아이패드는 데스크톱 맥처럼 보이기도 해서 터치 여부도 봅니다.
  return navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1;
}

/** 끌어다 놓기는 컴퓨터 웹 화면에서만 씁니다. */
export function canUseDesktopDrop(): boolean {
  if (typeof window === "undefined") return false;
  if (isIosLike()) return false;
  return window.matchMedia("(hover: hover) and (pointer: fine)").matches;
}

export function getServerUrl(): string {
  if (typeof window === "undefined") return "";
  return (localStorage.getItem(SERVER_URL_KEY) || "").replace(/\/$/, "");
}

export function setServerUrl(url: string) {
  localStorage.setItem(SERVER_URL_KEY, url.trim().replace(/\/$/, ""));
}

/** Tailscale 이름, 100.x 주소, 또는 전체 주소를 서버 주소로 바꿉니다. */
export function normalizeServerUrl(raw: string): string {
  let text = raw.trim().replace(/\/$/, "");
  if (!text) return "";
  if (!/^https?:\/\//i.test(text)) text = `http://${text}`;
  try {
    const url = new URL(text);
    if (!url.port) url.port = "43100";
    return url.origin;
  } catch {
    return "";
  }
}

export function apiUrl(path: string): string {
  const base = getServerUrl();
  if (base) return `${base}${path}`;
  return path;
}

async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return data.detail.map((d: { msg?: string }) => d.msg).join(" ");
  } catch {
    /* 본문이 JSON이 아니면 아래 기본 문구를 씁니다. */
  }
  return "요청을 처리하지 못했습니다. 잠시 뒤 다시 해 주세요.";
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(apiUrl(path), {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!res.ok) throw new Error(await readError(res));
  return res.json() as Promise<T>;
}

export async function apiUpload<T>(path: string, file: File): Promise<T> {
  const body = new FormData();
  body.append("file", file);
  const res = await fetch(apiUrl(path), { method: "POST", body });
  if (!res.ok) throw new Error(await readError(res));
  return res.json() as Promise<T>;
}

export function formatBytes(bytes: number | null): string {
  if (bytes == null) return "-";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let value = bytes;
  let idx = 0;
  while (value >= 1024 && idx < units.length - 1) {
    value /= 1024;
    idx += 1;
  }
  return `${value.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

export function formatTime(sec: number): string {
  const total = Math.max(0, Math.round(sec));
  const m = Math.floor(total / 60);
  const s = total % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}
