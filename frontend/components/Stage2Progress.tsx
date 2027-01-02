"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import type { EditJob, EditStep, MediaRoots } from "@/lib/api";

const STATUS_TEXT: Record<string, string> = {
  queued: "기다리는 중",
  working: "진행 중",
  done: "완료",
  failed: "멈춤",
  cancelled: "멈춤(요청)",
};

const STATUS_COLOR: Record<string, string> = {
  queued: "bg-slate-600 text-white",
  working: "bg-[var(--accent)] text-black",
  done: "bg-[var(--ok)] text-black",
  failed: "bg-[var(--danger)] text-white",
  cancelled: "bg-amber-400 text-black",
};

/** 「75」나 「music」 같은 길이 설정을 「1분 15초」처럼 읽기 쉽게 바꿉니다. */
export function lengthText(value: unknown): string {
  const raw = String(value ?? "").trim();
  if (!raw || raw === "music") return "음악에 맞춤";
  const sec = Number(raw);
  if (!Number.isFinite(sec)) return raw;
  const m = Math.floor(sec / 60);
  const s = Math.round((sec - m * 60) * 1000) / 1000;
  if (m && s) return `${m}분 ${s}초`;
  if (m) return `${m}분`;
  return `${s}초`;
}

function timeText(iso?: string | null): string {
  if (!iso) return "-";
  const d = new Date(iso);
  return d.toLocaleString("ko-KR", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

function durationText(ms: number): string {
  const total = Math.max(0, Math.round(ms / 1000));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h) return `${h}시간 ${m}분`;
  if (m) return `${m}분 ${s}초`;
  return `${s}초`;
}

function StepIcon({ status }: { status: EditStep["status"] }) {
  if (status === "done") return <span className="text-[var(--ok)]">✓</span>;
  if (status === "running") return <span className="inline-block h-2.5 w-2.5 animate-pulse rounded-full bg-[var(--accent)]" />;
  if (status === "failed") return <span className="text-[var(--danger)]">✕</span>;
  if (status === "skipped") return <span className="text-slate-500">–</span>;
  return <span className="inline-block h-2.5 w-2.5 rounded-full border border-slate-500" />;
}

function StepRow({ step }: { step: EditStep }) {
  const hasCount = step.total != null && step.total > 0 && step.status !== "failed";
  const pct = hasCount ? Math.min(100, Math.round(((step.done || 0) * 100) / (step.total || 1))) : null;
  const dim = step.status === "pending" || step.status === "skipped";
  return (
    <li className={`flex gap-2 py-1.5 ${dim ? "opacity-60" : ""}`} data-step={step.id} data-status={step.status}>
      <span className="mt-0.5 flex w-4 shrink-0 justify-center">
        <StepIcon status={step.status} />
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-baseline justify-between gap-2">
          <span className={`font-medium ${step.status === "running" ? "text-[var(--accent)]" : ""}`}>{step.label}</span>
          {hasCount ? (
            <span className="shrink-0 text-xs tabular-nums text-slate-300">
              {step.done ?? 0}/{step.total} · {pct}%
            </span>
          ) : step.status === "skipped" ? (
            <span className="shrink-0 text-xs text-slate-400">건너뜀</span>
          ) : null}
        </div>
        {hasCount && step.status === "running" ? (
          <div className="mt-1 h-1 overflow-hidden rounded-full bg-[#0d1426]">
            <div className="h-full bg-[var(--accent)] transition-all" style={{ width: `${pct}%` }} />
          </div>
        ) : null}
        {step.detail ? (
          <p className={`mt-0.5 text-xs ${step.status === "failed" ? "text-[var(--danger)]" : "text-slate-400"}`}>{step.detail}</p>
        ) : null}
      </div>
    </li>
  );
}

type Props = {
  job: EditJob;
  live: boolean;
  roots?: MediaRoots | null;
  onJob?: (job: EditJob) => void;
  onRoots?: (roots: MediaRoots) => void;
};

export function Stage2Progress({ job, live, roots, onJob, onRoots }: Props) {
  const [now, setNow] = useState(() => Date.now());
  const [copied, setCopied] = useState("");
  const [rebuildRoot, setRebuildRoot] = useState("");
  const [rebuildBusy, setRebuildBusy] = useState(false);
  const [rebuildNote, setRebuildNote] = useState<{ ok: boolean; text: string } | null>(null);
  const running = job.status === "working" || job.status === "queued";

  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  const started = job.created_at ? new Date(job.created_at).getTime() : null;
  const ended = !running && job.updated_at ? new Date(job.updated_at).getTime() : now;
  const percent = job.percent ?? job.progress?.percent ?? 0;
  const steps = job.steps || [];
  const stopped = job.status === "failed" || job.status === "cancelled";
  const failMessage = stopped ? job.message || job.errors?.[job.errors.length - 1]?.message : "";
  const warnings = (job.errors || []).map((e) => e.message).filter((m) => m && m !== failMessage);
  const folderName = (job.source_folder || "").split("/").filter(Boolean).pop() || "-";
  const settings = job.settings || {};

  const timelines = (job.result?.files || []).filter((f) => f.timeline);
  const otherFiles = (job.result?.files || []).filter((f) => !f.timeline);
  const rootChoices = Array.from(new Set([roots?.default, roots?.last, ...(roots?.recent || [])].filter(Boolean) as string[]));

  async function rebuild() {
    const root = (rebuildRoot || roots?.last || roots?.default || "").trim();
    if (!root.startsWith("/")) {
      setRebuildNote({ ok: false, text: "원본 위치는 /Volumes/… 처럼 / 로 시작하는 맥 경로로 넣어 주세요." });
      return;
    }
    setRebuildBusy(true);
    setRebuildNote(null);
    try {
      const data = await api<{ made: { name: string; root: string }; job: EditJob }>(`/api/stage2/jobs/${job.id}/fcpxml`, {
        method: "POST",
        body: JSON.stringify({ media_root: root }),
      });
      onJob?.(data.job);
      setRebuildNote({ ok: true, text: `${data.made.name} 을(를) 만들었습니다. 원본 위치: ${data.made.root}` });
      api<MediaRoots>("/api/stage2/media-roots")
        .then((next) => onRoots?.(next))
        .catch(() => undefined);
    } catch (err) {
      setRebuildNote({ ok: false, text: err instanceof Error ? err.message : "FCPXML을 다시 만들지 못했습니다." });
    } finally {
      setRebuildBusy(false);
    }
  }

  async function copy(text: string) {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(text);
      window.setTimeout(() => setCopied(""), 1500);
    } catch {
      setCopied("");
    }
  }

  return (
    <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4" aria-label="자동편집 진행">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">자동편집 진행</h2>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${STATUS_COLOR[job.status] || "bg-slate-600"}`}>
          {STATUS_TEXT[job.status] || job.status}
        </span>
      </div>
      <p className="text-xs text-slate-400">
        {folderName} · 길이 {lengthText(settings.length)} · 음악 {settings.bgm_mode === "generate" ? "Lyria 생성" : "NAS"} · 시작{" "}
        {timeText(job.created_at)}
        {started ? ` · ${running ? "지난 시간" : "걸린 시간"} ${durationText(ended - started)}` : ""}
      </p>
      <div className="mt-3 flex items-center gap-2">
        <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-[#0d1426]">
          <div
            className={`h-full transition-all ${job.status === "failed" ? "bg-[var(--danger)]" : job.status === "cancelled" ? "bg-amber-400" : job.status === "done" ? "bg-[var(--ok)]" : "bg-[var(--accent)]"}`}
            style={{ width: `${percent}%` }}
          />
        </div>
        <span className="w-10 text-right text-sm tabular-nums">{percent}%</span>
      </div>
      {running ? (
        <p className="mt-2 text-sm">
          <span className="text-slate-400">지금 하는 일: </span>
          {job.message || "준비 중"}
        </p>
      ) : null}
      {running && !live ? (
        <p className="mt-1 text-xs text-amber-300">서버와 연결이 잠시 끊겨 다시 확인하는 중입니다. 자동편집은 서버에서 계속 돌고 있습니다.</p>
      ) : null}

      {failMessage ? (
        <div
          className={`mt-3 rounded-lg border p-3 text-sm ${
            job.status === "cancelled"
              ? "border-amber-400/50 bg-amber-400/10 text-amber-200"
              : "border-[var(--danger)]/50 bg-[var(--danger)]/10 text-[var(--danger)]"
          }`}
        >
          <p className="font-semibold">{job.status === "cancelled" ? "멈춘 이유" : "자동편집이 멈췄습니다"}</p>
          <p className="mt-1 text-[13px] leading-relaxed">{failMessage}</p>
        </div>
      ) : null}

      {steps.length ? (
        <ol className="mt-3 divide-y divide-[var(--line)] text-sm">
          {steps.map((step) => (
            <StepRow key={step.id} step={step} />
          ))}
        </ol>
      ) : (
        <p className="mt-3 text-xs text-slate-400">
          이 작업은 단계별 기록이 생기기 전에 시작해 단계 목록이 없습니다.
          {stopped ? "" : ` 마지막 상태: ${job.progress?.message || job.message}`}
        </p>
      )}

      {job.status === "done" && job.result ? (
        <div className="mt-3 rounded-lg border border-[var(--ok)]/40 bg-[var(--ok)]/10 p-3 text-sm">
          <p className="font-semibold text-[var(--ok)]">결과 파일 위치</p>
          <p className="mt-1 break-all text-xs text-slate-300">폴더: {job.result.mac_folder || job.result.folder}</p>
          <ul className="mt-2 space-y-1.5">
            {[...timelines, ...otherFiles].map((file) => (
              <li key={file.path} className="flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-xs font-medium">
                    {file.label}
                    {file.exists ? "" : " (아직 없음)"}
                  </p>
                  <p className="break-all text-[11px] text-slate-400">{file.mac_path || file.path}</p>
                </div>
                <button
                  type="button"
                  className="shrink-0 rounded-md border border-[var(--line)] px-2 py-0.5 text-[11px]"
                  onClick={() => copy(file.mac_path || file.path)}
                >
                  {copied === (file.mac_path || file.path) ? "복사됨" : "경로 복사"}
                </button>
              </li>
            ))}
          </ul>
          <div className="mt-2 text-[11px] text-slate-300">
            <p>Final Cut Pro에서 파일 → 가져오기 → XML로 원본 위치에 맞는 파일을 엽니다.</p>
            <ul className="mt-1 list-disc pl-4">
              {timelines.map((file) => (
                <li key={file.path} className="break-all">
                  <span className="font-medium">{file.name || file.path.split("/").pop()}</span>
                  <span className="text-slate-400"> — 원본 위치 {file.media_root || roots?.default || "NAS"}</span>
                </li>
              ))}
            </ul>
          </div>
          <div className="mt-3 border-t border-[var(--line)] pt-3">
            <p className="text-xs font-semibold">다른 원본 위치용 FCPXML 다시 만들기</p>
            <p className="mt-0.5 text-[11px] text-slate-400">같은 편집을 그대로 두고 파일 주소의 앞부분만 바꿉니다. 다시 분석하지 않고 유료 서비스도 부르지 않습니다.</p>
            <input
              value={rebuildRoot}
              onChange={(e) => setRebuildRoot(e.target.value)}
              placeholder={roots?.last || "/Volumes/Extreme SSD/MOVIE"}
              className="mt-2 w-full rounded-lg bg-[#0d1426] px-3 py-1.5 text-xs"
              aria-label="다시 만들 원본 위치"
            />
            {rootChoices.length ? (
              <div className="mt-1.5 flex flex-wrap gap-1.5">
                {rootChoices.map((item) => (
                  <button
                    key={item}
                    type="button"
                    onClick={() => setRebuildRoot(item)}
                    className="rounded-md border border-[var(--line)] px-2 py-0.5 text-[11px]"
                  >
                    {item === roots?.default ? `NAS (${item})` : item}
                  </button>
                ))}
              </div>
            ) : null}
            <button
              type="button"
              disabled={rebuildBusy}
              onClick={rebuild}
              className="mt-2 rounded-lg bg-[var(--accent)] px-3 py-1.5 text-xs font-semibold text-black disabled:opacity-60"
            >
              {rebuildBusy ? "만드는 중..." : "이 위치용 FCPXML 만들기"}
            </button>
            {rebuildNote ? (
              <p className={`mt-1.5 break-all text-[11px] ${rebuildNote.ok ? "text-[var(--ok)]" : "text-[var(--danger)]"}`}>{rebuildNote.text}</p>
            ) : null}
          </div>
        </div>
      ) : null}

      {warnings.length ? (
        <details className="mt-3 text-xs text-amber-300">
          <summary className="cursor-pointer">알림 {warnings.length}개 (빼고 진행한 항목)</summary>
          <ul className="mt-1 list-disc space-y-0.5 pl-5">
            {warnings.slice(-20).map((m, i) => (
              <li key={i}>{m}</li>
            ))}
          </ul>
        </details>
      ) : null}

      {job.bgm?.length ? (
        <div className="mt-3 text-sm">
          <p className="mb-1 text-xs text-slate-400">배경음악 후보</p>
          <ul className="list-disc pl-5">
            {job.bgm.map((item) => (
              <li key={item.id}>
                {item.title} {item.selected ? "(고름)" : ""}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
