"use client";

import { useEffect, useMemo, useState } from "react";
import { NasPathSettings } from "@/components/NasPathSettings";
import { YoutubeCookieSettings } from "@/components/YoutubeCookieSettings";
import { NativeBridge } from "@/components/NativeBridge";
import { ServerSettings } from "@/components/ServerSettings";
import { Stage2Panel } from "@/components/Stage2Panel";
import { UrlDropZone } from "@/components/UrlDropZone";
import {
  api,
  apiUrl,
  Candidate,
  formatBytes,
  formatTime,
  getServerUrl,
  isNativeApp,
  Job,
  Preset,
  SystemStatus,
} from "@/lib/api";
import { extractYoutubeUrls, NO_YOUTUBE_ERROR } from "@/lib/urls";

const MODES = [
  { id: "speech", label: "말 중심" },
  { id: "screen", label: "화면 중심" },
  { id: "mix", label: "혼합" },
] as const;

export default function HomePage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [urls, setUrls] = useState("");
  const [criteria, setCriteria] = useState("핵심만 골라 주세요.");
  const [mode, setMode] = useState<(typeof MODES)[number]["id"]>("speech");
  const [padBefore, setPadBefore] = useState(3);
  const [padAfter, setPadAfter] = useState(3);
  const [minLen, setMinLen] = useState("");
  const [maxLen, setMaxLen] = useState("");
  const [maxClips, setMaxClips] = useState("5");
  const [snap, setSnap] = useState(true);
  const [merge, setMerge] = useState(true);
  const [skipIntro, setSkipIntro] = useState(true);
  const [autoSave, setAutoSave] = useState(false);
  const [autoScore, setAutoScore] = useState(80);
  const [encode, setEncode] = useState("copy");
  const [fcpxml, setFcpxml] = useState(false);
  const [fcp7xml, setFcp7xml] = useState(false);
  const [nasSubfolder, setNasSubfolder] = useState("");
  const [presets, setPresets] = useState<Preset[]>([]);
  const [presetName, setPresetName] = useState("");
  const [error, setError] = useState("");
  const [job, setJob] = useState<Job | null>(null);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<Record<string, boolean>>({});
  const [serverUrl, setServerUrlState] = useState("");
  const [stage, setStage] = useState<1 | 2>(1);
  const [editFolder, setEditFolder] = useState("");

  useEffect(() => {
    let cancelled = false;

    async function loadStatus() {
      try {
        const data = await api<SystemStatus>("/api/status");
        if (!cancelled) setStatus(data);
      } catch {
        if (!cancelled) {
          setStatus(null);
          setError("서버에 연결하지 못했습니다. Tailscale이 켜져 있는지, 서버 주소가 맞는지 확인해 주세요.");
        }
      }
    }

    async function loadFirst() {
      const saved = getServerUrl();
      if (!cancelled) setServerUrlState(saved);
      if (isNativeApp() && !saved) {
        if (!cancelled) {
          setError("먼저 서버 주소를 저장해 주세요. 폰에서 Tailscale을 켠 뒤 Tailscale 이름이나 100.x 주소를 넣습니다.");
        }
        return;
      }
      await loadStatus();
      try {
        const presetData = await api<{ presets: Preset[] }>("/api/presets");
        if (!cancelled) setPresets(presetData.presets);
      } catch {
        /* 프리셋은 서버가 켜진 뒤 다시 불러옵니다. */
      }
      try {
        const jobData = await api<{ jobs: Job[] }>("/api/jobs");
        if (!cancelled && jobData.jobs[0]) setJob(jobData.jobs[0]);
      } catch {
        /* 첫 실행이면 작업이 없을 수 있습니다. */
      }
    }

    loadFirst();
    const timer = setInterval(() => {
      if (isNativeApp() && !getServerUrl()) return;
      loadStatus();
    }, 8000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [serverUrl]);

  useEffect(() => {
    if (!job?.id) return;
    if (["done", "failed", "review"].includes(job.status) && job.status !== "review") {
      /* review 는 사용자가 고를 때까지 유지 */
    }
    const source = new EventSource(apiUrl(`/api/jobs/${job.id}/events`));
    source.onmessage = (event) => {
      const next = JSON.parse(event.data) as Job;
      setJob(next);
      if (next.candidates?.length) {
        setSelected((prev) => {
          const copy = { ...prev };
          for (const cand of next.candidates) {
            if (copy[cand.id] === undefined) copy[cand.id] = true;
          }
          return copy;
        });
      }
    };
    source.onerror = () => source.close();
    return () => source.close();
  }, [job?.id, job?.status]);

  const parsedCount = useMemo(() => extractYoutubeUrls(urls).length, [urls]);

  function loadPreset(preset: Preset) {
    setCriteria(preset.criteria);
    setMode((preset.mode as typeof mode) || "speech");
    setMinLen(preset.min_len == null ? "" : String(preset.min_len));
    setMaxLen(preset.max_len == null ? "" : String(preset.max_len));
    setPadBefore(preset.pad_before);
    setPadAfter(preset.pad_after);
    setMaxClips(preset.max_clips || "5");
    setAutoSave(Boolean(preset.auto_save));
    setAutoScore(preset.auto_score || 80);
  }

  async function savePreset() {
    if (!presetName.trim()) {
      setError("프리셋 이름을 적어 주세요.");
      return;
    }
    try {
      await api("/api/presets", {
        method: "POST",
        body: JSON.stringify({
          name: presetName.trim(),
          criteria,
          mode,
          min_len: minLen ? Number(minLen) : null,
          max_len: maxLen ? Number(maxLen) : null,
          pad_before: padBefore,
          pad_after: padAfter,
          max_clips: maxClips,
          auto_save: autoSave,
          auto_score: autoScore,
        }),
      });
      setPresetName("");
      const presetData = await api<{ presets: Preset[] }>("/api/presets");
      setPresets(presetData.presets);
    } catch (err) {
      setError(err instanceof Error ? err.message : "프리셋을 저장하지 못했습니다.");
    }
  }

  async function startJob() {
    setError("");
    const found = extractYoutubeUrls(urls);
    if (!found.length) {
      setError("넣은 내용에서 유튜브 주소를 찾지 못했습니다. 유튜브 영상이나 재생목록 주소를 넣어 주세요.");
      return;
    }
    setUrls(found.join("\n"));
    if (status && !status.ready) {
      setError(status.errors.join(" "));
      return;
    }
    setBusy(true);
    try {
      const data = await api<{ job: Job }>("/api/jobs", {
        method: "POST",
        body: JSON.stringify({
          text: found.join("\n"),
          urls: found,
          criteria,
          mode,
          pad_before: padBefore,
          pad_after: padAfter,
          min_len: minLen ? Number(minLen) : null,
          max_len: maxLen ? Number(maxLen) : null,
          max_clips: maxClips,
          snap,
          merge,
          skip_intro: skipIntro,
          auto_save: autoSave,
          auto_score: autoScore,
          encode,
          fcpxml,
          fcp7xml,
          nas_subfolder: nasSubfolder,
        }),
      });
      setJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "작업을 시작하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  async function saveSelected() {
    if (!job) return;
    const ids = job.candidates.filter((c) => selected[c.id]).map((c) => c.id);
    if (!ids.length) {
      setError("저장할 구간을 하나 이상 골라 주세요.");
      return;
    }
    setBusy(true);
    try {
      await api(`/api/jobs/${job.id}/save`, { method: "POST", body: JSON.stringify({ ids }) });
      const fresh = await api<Job>(`/api/jobs/${job.id}`);
      setJob(fresh);
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  async function patchCandidate(cand: Candidate, start: number, end: number) {
    await api(`/api/candidates/${cand.id}`, {
      method: "PATCH",
      body: JSON.stringify({ start_sec: start, end_sec: end }),
    });
    if (!job) return;
    const fresh = await api<Job>(`/api/jobs/${job.id}`);
    setJob(fresh);
  }

  const nasOk = Boolean(status?.nas.writable);
  const review = job?.candidates || [];

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-5 pb-16">
      <NativeBridge
        onText={(text) => {
          const found = extractYoutubeUrls(text);
          if (!found.length) {
            setError(NO_YOUTUBE_ERROR);
            return;
          }
          setError("");
          setUrls(found.join("\n"));
        }}
      />
      <header className="flex flex-col gap-3 rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold">Smart-Clip</h1>
          <p className="text-sm text-slate-300">유튜브에서 핵심 구간을 골라 NAS에 저장합니다.</p>
        </div>
        <div className="text-sm">
          <p>
            NAS:{" "}
            <span className={nasOk ? "text-[var(--ok)]" : "text-[var(--danger)]"}>
              {nasOk ? "연결됨" : "연결 안 됨"}
            </span>
          </p>
          <p>남은 공간: {formatBytes(status?.nas.free_bytes ?? null)}</p>
          <p className="mt-1 max-w-xs break-all text-slate-300">
            저장 위치: {status?.nas.entered_path || status?.nas.path || "아직 없음"}
          </p>
        </div>
      </header>

      {status?.errors?.length ? (
        <div className="rounded-xl border border-[var(--danger)] bg-[#2a1520] p-3 text-sm text-[var(--danger)]">
          {status.errors.map((msg) => (
            <p key={msg}>{msg}</p>
          ))}
        </div>
      ) : null}

      {error ? (
        <div className="rounded-xl border border-[var(--danger)] bg-[#2a1520] p-3 text-sm text-[var(--danger)]">{error}</div>
      ) : null}

      <ServerSettings
        onSaved={(url) => {
          setServerUrlState(url);
          setError("");
        }}
      />

      <NasPathSettings
        onSaved={() => {
          api<SystemStatus>("/api/status")
            .then(setStatus)
            .catch(() => undefined);
        }}
      />

      <YoutubeCookieSettings />

      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={() => setStage(1)}
          className={`rounded-lg px-3 py-2 ${stage === 1 ? "bg-[var(--accent)] text-black" : "bg-[#243154]"}`}
        >
          1단계 구간 모으기
        </button>
        <button
          type="button"
          onClick={() => setStage(2)}
          className={`rounded-lg px-3 py-2 ${stage === 2 ? "bg-[var(--accent)] text-black" : "bg-[#243154]"}`}
        >
          2단계 자동편집
        </button>
      </div>

      {stage === 2 ? <Stage2Panel initialFolder={editFolder} onError={setError} /> : null}

      {stage === 1 ? (
        <>
      <UrlDropZone value={urls} onChange={setUrls} onError={setError} />
      <p className="text-sm text-slate-400">찾은 주소 {parsedCount}개 (겹치는 주소는 하나만 남깁니다)</p>

      <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
        <h2 className="mb-2 text-lg font-semibold">추출 기준</h2>
        <textarea
          value={criteria}
          onChange={(e) => setCriteria(e.target.value)}
          rows={3}
          className="w-full rounded-lg bg-[#0d1426] p-3"
          placeholder="예: 결론을 말하는 부분, 제품이 처음 나오는 장면"
        />
        <div className="mt-3 flex flex-wrap gap-2">
          {presets.map((preset) => (
            <button
              key={preset.id}
              type="button"
              className="rounded-full bg-[#243154] px-3 py-2 text-sm"
              onClick={() => loadPreset(preset)}
            >
              {preset.name}
            </button>
          ))}
        </div>
        <div className="mt-3 flex flex-col gap-2 sm:flex-row">
          <input
            value={presetName}
            onChange={(e) => setPresetName(e.target.value)}
            placeholder="새 프리셋 이름"
            className="flex-1 rounded-lg bg-[#0d1426] px-3 py-2"
          />
          <button type="button" className="rounded-lg bg-[#243154] px-3 py-2" onClick={savePreset}>
            지금 설정을 프리셋으로 저장
          </button>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-2">
        <div className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
          <h2 className="mb-3 text-lg font-semibold">모드와 길이</h2>
          <div className="mb-3 flex flex-wrap gap-2">
            {MODES.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setMode(item.id)}
                className={`rounded-lg px-3 py-2 ${mode === item.id ? "bg-[var(--accent)] text-black" : "bg-[#243154]"}`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <label className="mb-2 block text-sm">
            앞 여유(초)
            <input type="number" min={0} value={padBefore} onChange={(e) => setPadBefore(Number(e.target.value))} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2" />
          </label>
          <label className="mb-2 block text-sm">
            뒤 여유(초)
            <input type="number" min={0} value={padAfter} onChange={(e) => setPadAfter(Number(e.target.value))} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2" />
          </label>
          <label className="mb-2 block text-sm">
            최소 길이(초, 비우면 제한 없음)
            <input value={minLen} onChange={(e) => setMinLen(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2" />
          </label>
          <label className="mb-2 block text-sm">
            최대 길이(초, 비우면 제한 없음)
            <input value={maxLen} onChange={(e) => setMaxLen(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2" />
          </label>
          <label className="block text-sm">
            영상당 최대 클립
            <select value={maxClips} onChange={(e) => setMaxClips(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="3">3개</option>
              <option value="5">5개</option>
              <option value="unlimited">제한 없음</option>
            </select>
          </label>
        </div>

        <div className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
          <h2 className="mb-3 text-lg font-semibold">저장 방법</h2>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={snap} onChange={(e) => setSnap(e.target.checked)} />
            경계를 1초 안에서 장면/말에 맞추기
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={merge} onChange={(e) => setMerge(e.target.checked)} />
            겹치는 구간 합치기
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={skipIntro} onChange={(e) => setSkipIntro(e.target.checked)} />
            반복 인트로/아웃트로 건너뛰기
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={autoSave} onChange={(e) => setAutoSave(e.target.checked)} />
            점수 이상이면 바로 저장
          </label>
          {autoSave ? (
            <label className="mb-2 block text-sm">
              자동 저장 점수
              <input type="number" min={0} max={100} value={autoScore} onChange={(e) => setAutoScore(Number(e.target.value))} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2" />
            </label>
          ) : null}
          <label className="mb-2 block text-sm">
            화질
            <select value={encode} onChange={(e) => setEncode(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="copy">원본 그대로 (최고 화질, 다시 압축하지 않음)</option>
              <option value="h264">편집용 H.264 고화질</option>
              <option value="prores">편집용 ProRes</option>
            </select>
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={fcpxml} onChange={(e) => setFcpxml(e.target.checked)} />
            FCPXML 타임라인 만들기
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={fcp7xml} onChange={(e) => setFcp7xml(e.target.checked)} />
            FCP7 XML 타임라인 만들기
          </label>
          <label className="block text-sm">
            프로젝트 폴더 이름 (비우면 날짜_프로젝트이름). 파일은 이 폴더 안에만 저장합니다.
            <input value={nasSubfolder} onChange={(e) => setNasSubfolder(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2" />
          </label>
        </div>
      </section>

      <button
        type="button"
        disabled={busy}
        onClick={startJob}
        className="rounded-xl bg-[var(--accent)] px-4 py-3 text-lg font-semibold text-black disabled:opacity-60"
      >
        {busy ? "처리 중..." : "분석 시작"}
      </button>

      <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
        <h2 className="mb-2 text-lg font-semibold">진행 상황</h2>
        {!job ? (
          <p className="text-sm text-slate-300">아직 시작한 작업이 없습니다.</p>
        ) : (
          <div className="space-y-2 text-sm">
            <p>상태: {job.status}</p>
            <p>{job.message}</p>
            <div className="h-2 overflow-hidden rounded-full bg-[#0d1426]">
              <div className="h-full bg-[var(--accent)]" style={{ width: `${job.progress?.percent || 0}%` }} />
            </div>
            {job.videos?.length ? (
              <ul className="list-disc pl-5">
                {job.videos.map((video) => (
                  <li key={video.id}>
                    {video.title || "영상"} — {video.status}
                    {video.error ? ` (${video.error})` : ""}
                  </li>
                ))}
              </ul>
            ) : null}
            {job.errors?.length ? (
              <div className="text-[var(--danger)]">
                {job.errors.map((item, idx) => (
                  <p key={idx}>{item.message}</p>
                ))}
              </div>
            ) : null}
            {job.status === "done" && job.output_dir ? (
              <button
                type="button"
                className="rounded-lg bg-[var(--accent)] px-3 py-2 text-black"
                onClick={() => {
                  setEditFolder(job.output_dir || "");
                  setStage(2);
                }}
              >
                이 폴더로 바로 자동편집 시작
              </button>
            ) : null}
          </div>
        )}
      </section>

      <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
        <div className="mb-3 flex items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">검토 목록</h2>
          {job?.status === "review" ? (
            <button type="button" className="rounded-lg bg-[var(--accent)] px-3 py-2 text-black" onClick={saveSelected}>
              고른 구간을 NAS에 저장
            </button>
          ) : null}
        </div>
        {!review.length ? (
          <p className="text-sm text-slate-300">아직 검토할 구간이 없습니다. 분석이 끝나면 점수 순으로 여기에 나타납니다.</p>
        ) : (
          <div className="grid gap-3">
            {review.map((cand) => {
              const duration = Math.max(0, cand.end_sec - cand.start_sec);
              const thumb =
                cand.thumb_name && cand.thumb_name.includes(".")
                  ? apiUrl(`/api/thumbs/${cand.thumb_name}`)
                  : cand.youtube_id
                    ? `https://i.ytimg.com/vi/${cand.youtube_id}/hqdefault.jpg`
                    : "";
              return (
                <article key={cand.id} className="grid gap-3 rounded-xl bg-[#0d1426] p-3 md:grid-cols-[160px_1fr]">
                  {thumb ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={thumb} alt="" className="h-24 w-full rounded-lg object-cover md:h-full" />
                  ) : (
                    <div className="h-24 rounded-lg bg-[#1b2744]" />
                  )}
                  <div className="space-y-2 text-sm">
                    <label className="flex items-center gap-2">
                      <input
                        type="checkbox"
                        checked={Boolean(selected[cand.id])}
                        onChange={(e) => setSelected((prev) => ({ ...prev, [cand.id]: e.target.checked }))}
                      />
                      <strong>
                        점수 {cand.score} · {cand.video_title}
                      </strong>
                    </label>
                    <p>
                      {formatTime(cand.start_sec)} ~ {formatTime(cand.end_sec)} · {duration.toFixed(1)}초
                    </p>
                    <p>이유: {cand.reason}</p>
                    <p>말: {cand.captions || "(말 정보 없음)"}</p>
                    <div className="flex flex-wrap gap-2">
                      <label>
                        시작
                        <input
                          type="number"
                          step="0.1"
                          defaultValue={cand.start_sec}
                          className="ml-1 w-24 rounded bg-[#141b2e] px-2 py-1"
                          onBlur={(e) => patchCandidate(cand, Number(e.target.value), cand.end_sec)}
                        />
                      </label>
                      <label>
                        끝
                        <input
                          type="number"
                          step="0.1"
                          defaultValue={cand.end_sec}
                          className="ml-1 w-24 rounded bg-[#141b2e] px-2 py-1"
                          onBlur={(e) => patchCandidate(cand, cand.start_sec, Number(e.target.value))}
                        />
                      </label>
                    </div>
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
        </>
      ) : null}
    </main>
  );
}
