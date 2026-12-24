export type NasStatus = {
  configured: boolean;
  connected: boolean;
  writable: boolean;
  free_bytes: number | null;
  path: string | null;
  error: string | null;
};

export type SystemStatus = {
  ready: boolean;
  nas: NasStatus;
  gemini: { configured: boolean; error: string | null };
  errors: string[];
};

export type Preset = {
  id: string;
  name: string;
  criteria: string;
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
  video_title: string;
  youtube_id: string | null;
  video_duration: number | null;
};

export type Job = {
  id: string;
  status: string;
  title: string | null;
  message: string | null;
  output_dir: string | null;
  videos: { id: string; title: string; status: string; error: string | null }[];
  candidates: Candidate[];
  errors: { message: string }[];
  progress: { percent: number; message: string; stage: string } | null;
};

async function readError(res: Response): Promise<string> {
  try {
    const data = await res.json();
    if (typeof data.detail === "string") return data.detail;
    if (Array.isArray(data.detail)) return data.detail.map((d: { msg?: string }) => d.msg).join(" ");
  } catch {
    /* 본문이 JSON이 아니면 아래 기본 문구를 씁니다. */
  }
  return "요청을 처리하지 못했습니다. 서버가 켜져 있는지 확인해 주세요.";
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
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
