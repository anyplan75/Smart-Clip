"use client";

import { JobSummary, jobStatusLabel } from "@/lib/api";

type Props = {
  jobs: JobSummary[];
  openJobId: string | null;
  onOpen: (jobId: string) => void;
};

function whenLabel(value?: string | null) {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function SavedJobs({ jobs, openJobId, onOpen }: Props) {
  return (
    <section className="studio-card p-3">
      <h2 className="mb-1 text-sm font-semibold">저장된 작업</h2>
      <p className="mb-2 text-[11px] text-slate-400">목록만 보여 줍니다. 다시 열기를 눌러야 이전 작업이 화면에 나옵니다. 저장한 파일은 직접 폴더에서 지우면 됩니다.</p>
      {!jobs.length ? (
        <p className="text-xs text-slate-400">아직 저장된 작업이 없습니다.</p>
      ) : (
        <ul className="max-h-36 space-y-1 overflow-auto">
          {jobs.map((item) => {
            const open = item.id === openJobId;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => onOpen(item.id)}
                  className={`flex w-full items-center justify-between gap-2 rounded-lg px-2 py-1.5 text-left text-xs ${
                    open ? "bg-[var(--accent)] text-black" : "bg-[#0b0f17] text-slate-200"
                  }`}
                >
                  <span className="min-w-0 truncate">
                    {item.title || "이름 없는 작업"} · {jobStatusLabel(item.status)} · 영상 {item.video_count}개
                  </span>
                  <span className="shrink-0">{open ? "보는 중" : "다시 열기"}</span>
                </button>
                <p className={`px-2 text-[11px] ${open ? "text-slate-300" : "text-slate-500"}`}>
                  {whenLabel(item.created_at)}
                  {item.message ? ` · ${item.message}` : ""}
                </p>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
