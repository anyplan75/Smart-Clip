"use client";

import { useEffect, useMemo, useState } from "react";
import { DirectionFields, EXTRACT_DIRECTION_FIELDS } from "@/components/DirectionFields";
import { ReferencePanel } from "@/components/ReferencePanel";
import { HelpTip } from "@/components/HelpTip";
import { NativeBridge } from "@/components/NativeBridge";
import { SavedJobs } from "@/components/SavedJobs";
import { SettingsModal } from "@/components/SettingsModal";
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
  JobSummary,
  Preset,
  summariesFromJobs,
  StyleCardSections,
  SystemStatus,
} from "@/lib/api";
import { extractYoutubeUrls, NO_YOUTUBE_ERROR } from "@/lib/urls";
import { sortVideos, type VideoSortMode } from "@/lib/videoSort";

const MODES = [
  { id: "speech", label: "말 중심" },
  { id: "screen", label: "화면 중심" },
  { id: "mix", label: "혼합" },
] as const;

const FILTERS = [
  { id: "all", label: "전체" },
  { id: "active", label: "진행/대기" },
  { id: "done", label: "완료" },
  { id: "failed", label: "실패만" },
  { id: "skipped", label: "제외" },
] as const;

const SORTS = [
  { id: "list", label: "목록순" },
  { id: "date", label: "날짜순" },
  { id: "name", label: "이름순" },
] as const;

const RUNNING = new Set(["queued", "expanding", "analyzing", "extracting"]);
const STAGE_KEY = "smartclip_stage";

type CookieInfo = { mode: string; error: string | null };

export default function HomePage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [cookie, setCookie] = useState<CookieInfo | null>(null);
  const [urls, setUrls] = useState("");
  const [criteria, setCriteria] = useState("핵심만 골라 주세요.");
  const [keepNotes, setKeepNotes] = useState("");
  const [avoidNotes, setAvoidNotes] = useState("");
  const [moodNotes, setMoodNotes] = useState("");
  const [peopleNotes, setPeopleNotes] = useState("");
  const [sceneNotes, setSceneNotes] = useState("");
  const [lengthNotes, setLengthNotes] = useState("");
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
  const [savedJobs, setSavedJobs] = useState<JobSummary[]>([]);
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<Record<string, boolean>>({});
  const [serverUrl, setServerUrlState] = useState("");
  const [stage, setStage] = useState<1 | 2>(1);
  const [editFolder, setEditFolder] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [advancedOpen, setAdvancedOpen] = useState(false);
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("all");
  const [sortMode, setSortMode] = useState<VideoSortMode>("list");
  const [openErrorId, setOpenErrorId] = useState<string | null>(null);
  const [referenceUrl, setReferenceUrl] = useState("");
  const [referencePath, setReferencePath] = useState("");
  const [styleCard, setStyleCard] = useState<Record<string, unknown> | null>(null);
  const [styleCardId, setStyleCardId] = useState("");
  const [styleCardSections, setStyleCardSections] = useState<StyleCardSections | null>(null);

  useEffect(() => {
    // 다시 열면 마지막으로 보던 단계로 돌아가고, 자동편집이 돌고 있으면 2단계 화면을 바로 보여 줍니다.
    const lastStage = window.localStorage.getItem(STAGE_KEY);
    api<{ job: { status: string } | null }>("/api/stage2/jobs/latest")
      .then((data) => {
        const running = data.job?.status === "working" || data.job?.status === "queued";
        if (running || lastStage === "2") setStage(2);
      })
      .catch(() => {
        if (lastStage === "2") setStage(2);
      });
  }, []);

  useEffect(() => {
    window.localStorage.setItem(STAGE_KEY, String(stage));
  }, [stage]);

  useEffect(() => {
    let cancelled = false;

    async function loadStatus() {
      try {
        const data = await api<SystemStatus>("/api/status");
        if (!cancelled) setStatus(data);
      } catch {
        if (!cancelled) {
          setStatus(null);
          setError("서버에 연결하지 못했습니다. 설정에서 서버 주소를 확인해 주세요.");
        }
      }
      try {
        const cookieData = await api<CookieInfo>("/api/youtube/cookies");
        if (!cancelled) setCookie(cookieData);
      } catch {
        if (!cancelled) setCookie(null);
      }
    }

    async function loadFirst() {
      const saved = getServerUrl();
      if (!cancelled) setServerUrlState(saved);
      if (isNativeApp() && !saved) {
        if (!cancelled) {
          setError("먼저 설정에서 서버 주소를 저장해 주세요.");
          setSettingsOpen(true);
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
        const jobData = await api<{ jobs: Job[]; summaries?: JobSummary[] }>("/api/jobs");
        if (cancelled) return;
        const summaries = summariesFromJobs(jobData.jobs || [], jobData.summaries);
        setSavedJobs(summaries);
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
    const source = new EventSource(apiUrl(`/api/jobs/${job.id}/events`));
    source.onmessage = (event) => {
      const next = JSON.parse(event.data) as Job;
      setJob(next);
      setSavedJobs((prev) =>
        prev.map((item) =>
          item.id === next.id
            ? {
                ...item,
                status: next.status,
                message: next.message,
                video_count: next.videos?.length || 0,
                done_count: (next.videos || []).filter((video) => video.status === "analyzed" || video.status === "saved").length,
                failed_count: (next.videos || []).filter((video) => video.status === "failed" || video.status === "cancelled").length,
                waiting_count: (next.videos || []).filter((video) => ["queued", "retry", "running"].includes(video.status)).length,
              }
            : item,
        ),
      );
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
  const extractPayload = useMemo(
    () => ({
      criteria,
      keep_notes: keepNotes,
      avoid_notes: avoidNotes,
      mood_notes: moodNotes,
      people_notes: peopleNotes,
      scene_notes: sceneNotes,
      length_notes: lengthNotes,
    }),
    [criteria, keepNotes, avoidNotes, moodNotes, peopleNotes, sceneNotes, lengthNotes],
  );
  const videos = job?.videos || [];
  const counts = useMemo(() => {
    const total = videos.length;
    const done = videos.filter((item) => item.status === "analyzed" || item.status === "saved").length;
    const failed = videos.filter((item) => item.status === "failed" || item.status === "cancelled").length;
    const waiting = videos.filter((item) => ["queued", "retry", "running"].includes(item.status)).length;
    const skipped = videos.filter((item) => item.status === "skipped").length;
    return { total, done, waiting, failed, skipped };
  }, [videos]);
  const filtered = sortVideos(
    videos.filter((item) => {
      if (filter === "active") return ["queued", "retry", "running"].includes(item.status);
      if (filter === "done") return item.status === "analyzed" || item.status === "saved";
      if (filter === "failed") return item.status === "failed" || item.status === "cancelled";
      if (filter === "skipped") return item.status === "skipped";
      return true;
    }),
    sortMode,
  );
  const running = Boolean(job && RUNNING.has(job.status));
  const nasOk = Boolean(status?.nas.writable);
  const review = sortVideos(
    (job?.candidates || []).map((cand) => ({ ...cand, title: cand.video_title || "" })),
    sortMode,
  );
  const cookieLabel =
    cookie?.mode === "off" ? "쿠키 끔" : cookie?.mode === "file" ? "쿠키 파일" : "크롬 쿠키";

  function loadPreset(preset: Preset) {
    setCriteria(preset.criteria);
    setKeepNotes(preset.keep_notes || "");
    setAvoidNotes(preset.avoid_notes || "");
    setMoodNotes(preset.mood_notes || "");
    setPeopleNotes(preset.people_notes || "");
    setSceneNotes(preset.scene_notes || "");
    setLengthNotes(preset.length_notes || "");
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
          keep_notes: keepNotes,
          avoid_notes: avoidNotes,
          mood_notes: moodNotes,
          people_notes: peopleNotes,
          scene_notes: sceneNotes,
          length_notes: lengthNotes,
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
    if ((referenceUrl.trim() || referencePath.trim()) && !styleCard) {
      setError("레퍼런스를 넣었다면 스타일 카드를 먼저 분석해 주세요.");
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
          keep_notes: keepNotes,
          avoid_notes: avoidNotes,
          mood_notes: moodNotes,
          people_notes: peopleNotes,
          scene_notes: sceneNotes,
          length_notes: lengthNotes,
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
          reference_url: referenceUrl,
          reference_path: referencePath,
          style_card_id: styleCardId,
          style_card: styleCard || {},
          style_card_sections: styleCardSections || {},
        }),
      });
      setJob(data.job);
      setSelected({});
      setOpenErrorId(null);
      setFilter("all");
      try {
        const jobData = await api<{ jobs: Job[]; summaries?: JobSummary[] }>("/api/jobs");
        setSavedJobs(summariesFromJobs(jobData.jobs || [], jobData.summaries));
      } catch {
        /* 목록은 다음에 다시 불러옵니다. */
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "작업을 시작하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  function clearJobScreen() {
    setJob(null);
    setUrls("");
    setCriteria("핵심만 골라 주세요.");
    setKeepNotes("");
    setAvoidNotes("");
    setMoodNotes("");
    setPeopleNotes("");
    setSceneNotes("");
    setLengthNotes("");
    setMode("speech");
    setPadBefore(3);
    setPadAfter(3);
    setMinLen("");
    setMaxLen("");
    setMaxClips("5");
    setSnap(true);
    setMerge(true);
    setSkipIntro(true);
    setAutoSave(false);
    setAutoScore(80);
    setEncode("copy");
    setFcpxml(false);
    setFcp7xml(false);
    setNasSubfolder("");
    setPresetName("");
    setSelected({});
    setOpenErrorId(null);
    setFilter("all");
    setError("");
    setReferenceUrl("");
    setReferencePath("");
    setStyleCard(null);
    setStyleCardId("");
    setStyleCardSections(null);
    setAdvancedOpen(false);
    setEditFolder("");
    setStage(1);
  }

  function startNewJob() {
    clearJobScreen();
  }

  function applySavedJob(fresh: Job) {
    const st = fresh.settings || {};
    const nextMode = String(st.mode || "speech");
    setJob(fresh);
    setSelected({});
    setOpenErrorId(null);
    setFilter("all");
    setUrls((fresh.urls || []).join("\n"));
    setCriteria(st.criteria == null || st.criteria === "" ? "핵심만 골라 주세요." : String(st.criteria));
    setKeepNotes(String(st.keep_notes || ""));
    setAvoidNotes(String(st.avoid_notes || ""));
    setMoodNotes(String(st.mood_notes || ""));
    setPeopleNotes(String(st.people_notes || ""));
    setSceneNotes(String(st.scene_notes || ""));
    setLengthNotes(String(st.length_notes || ""));
    setMode(MODES.some((item) => item.id === nextMode) ? (nextMode as typeof mode) : "speech");
    setPadBefore(Number(st.pad_before ?? 3));
    setPadAfter(Number(st.pad_after ?? 3));
    setMinLen(st.min_len == null || st.min_len === "" ? "" : String(st.min_len));
    setMaxLen(st.max_len == null || st.max_len === "" ? "" : String(st.max_len));
    setMaxClips(String(st.max_clips || "5"));
    setSnap(st.snap !== false);
    setMerge(st.merge !== false);
    setSkipIntro(st.skip_intro !== false);
    setAutoSave(Boolean(st.auto_save));
    setAutoScore(Number(st.auto_score || 80));
    setEncode(String(st.encode || "copy"));
    setFcpxml(Boolean(st.fcpxml));
    setFcp7xml(Boolean(st.fcp7xml));
    setNasSubfolder(String(st.nas_subfolder || ""));
    setPresetName("");
    setReferenceUrl(String(st.reference_url || ""));
    setReferencePath(String(st.reference_path || ""));
    setStyleCardId(String(st.style_card_id || ""));
    setStyleCard((st.style_card as Record<string, unknown>) || null);
    setStyleCardSections((st.style_card_sections as StyleCardSections) || null);
    setEditFolder(fresh.output_dir || "");
    setStage(1);
  }

  async function openSavedJob(jobId: string) {
    setBusy(true);
    setError("");
    try {
      const fresh = await api<Job>(`/api/jobs/${jobId}`);
      applySavedJob(fresh);
    } catch (err) {
      setError(err instanceof Error ? err.message : "저장된 작업을 열지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  async function cancelJob() {
    if (!job) return;
    setBusy(true);
    try {
      const data = await api<{ job: Job }>(`/api/jobs/${job.id}/cancel`, { method: "POST" });
      setJob(data.job);
      setSavedJobs((prev) => prev.map((item) => (item.id === data.job.id ? { ...item, status: data.job.status, message: data.job.message } : item)));
    } catch (err) {
      setError(err instanceof Error ? err.message : "작업을 중단하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  async function retryFailed() {
    if (!job) return;
    setBusy(true);
    try {
      const data = await api<{ job: Job }>(`/api/jobs/${job.id}/retry-failed`, { method: "POST" });
      setJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "실패한 영상을 다시 넣지 못했습니다.");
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

  function stageLabel(video: Job["videos"][number]) {
    if (video.status === "queued") return "대기";
    if (video.status === "retry") return "다시 시도";
    if (video.status === "running") return job?.progress?.video_row_id === video.id ? job.progress.message || "분석 중" : "분석 중";
    if (video.status === "analyzed" || video.status === "saved") return "완료";
    if (video.status === "cancelled") return "중단";
    if (video.status === "failed") return "실패";
    if (video.status === "skipped") return "제외";
    return video.status;
  }

  function statusIcon(videoStatus: string) {
    if (videoStatus === "analyzed" || videoStatus === "saved") return "●";
    if (videoStatus === "failed" || videoStatus === "cancelled") return "▲";
    if (videoStatus === "running") return "◉";
    return "○";
  }

  return (
    <div className="flex h-dvh flex-col bg-[var(--background)]">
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
      <header className="flex h-14 shrink-0 items-center gap-2 overflow-x-auto border-b border-[var(--line)] px-3">
        <strong className="shrink-0 whitespace-nowrap text-base">Smart-Clip</strong>
        <div className="flex shrink-0 rounded-lg border border-[var(--line)] p-0.5 text-xs sm:text-sm">
          <button
            type="button"
            onClick={() => setStage(1)}
            className={`rounded-md px-2 py-1 ${stage === 1 ? "bg-[var(--accent)] text-black" : "text-slate-300"}`}
          >
            1. 영상 수집
          </button>
          <button
            type="button"
            onClick={() => setStage(2)}
            className={`rounded-md px-2 py-1 ${stage === 2 ? "bg-[var(--accent)] text-black" : "text-slate-300"}`}
          >
            2. 자동 편집
          </button>
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-2 text-xs">
          <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-[var(--line)] px-2 py-1">
            <span className={`h-2 w-2 rounded-full ${nasOk ? "bg-[var(--ok)]" : "bg-[var(--danger)]"}`} />
            NAS {formatBytes(status?.nas.free_bytes ?? null)}
          </span>
          <span className="whitespace-nowrap rounded-full border border-[var(--line)] px-2 py-1">{cookieLabel}</span>
          <button
            type="button"
            className="rounded-md border border-[var(--line)] px-2 py-1"
            onClick={() => setSettingsOpen(true)}
            aria-label="설정"
          >
            ⚙
          </button>
        </div>
      </header>

      {error ? <div className="border-b border-[var(--line)] px-3 py-2 text-sm text-[var(--danger)]">{error}</div> : null}

      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto md:flex-row md:overflow-hidden">
        <aside className="flex w-full flex-col border-[var(--line)] md:h-full md:w-[420px] md:shrink-0 md:overflow-hidden md:border-r">
          <div className="space-y-3 p-3 md:min-h-0 md:flex-1 md:overflow-y-auto">
            {stage === 2 ? (
              <Stage2Panel initialFolder={editFolder} onError={setError} />
            ) : (
              <>
                {job ? (
                  <section className="studio-card space-y-2 p-3">
                    <p className="text-xs text-slate-300">이전 작업을 보고 있습니다. 새 작업을 누르면 이 화면이 비고, 저장한 파일은 NAS의 Smart Clip 폴더에 그대로 남습니다.</p>
                    <button
                      type="button"
                      disabled={busy}
                      onClick={startNewJob}
                      className="w-full rounded-xl border border-[var(--line)] px-4 py-2 text-sm font-semibold disabled:opacity-60"
                    >
                      새 작업
                    </button>
                  </section>
                ) : null}
                <UrlDropZone value={urls} onChange={setUrls} onError={setError} />
                <p className="text-xs text-slate-400">찾은 주소 {parsedCount}개</p>
                <section className="studio-card p-3">
                  <h2 className="mb-2 text-sm font-semibold">
                    추출 기준
                    <HelpTip text="전체 방향을 길게 적어도 됩니다. 아래 추출 방향 칸에 남길 내용, 피할 내용, 분위기, 사람, 장면, 길이 느낌을 나눠 적을 수 있습니다." />
                  </h2>
                  <textarea
                    value={criteria}
                    onChange={(e) => setCriteria(e.target.value)}
                    rows={4}
                    className="w-full rounded-lg bg-[#0b0f17] p-2 text-sm"
                    placeholder="예: 결론을 말하는 부분"
                  />
                  <div className="mt-2 flex flex-wrap gap-1">
                    {presets.map((preset) => (
                      <button
                        key={preset.id}
                        type="button"
                        className="rounded-full border border-[var(--line)] px-2 py-1 text-xs"
                        onClick={() => loadPreset(preset)}
                      >
                        {preset.name}
                      </button>
                    ))}
                  </div>
                  <div className="mt-2 flex gap-1">
                    <input
                      value={presetName}
                      onChange={(e) => setPresetName(e.target.value)}
                      placeholder="새 프리셋 이름"
                      className="flex-1 rounded-lg bg-[#0b0f17] px-2 py-1 text-sm"
                    />
                    <button type="button" className="rounded-lg border border-[var(--line)] px-2 py-1 text-xs" onClick={savePreset}>
                      저장
                    </button>
                  </div>
                </section>
                <ReferencePanel
                  referenceUrl={referenceUrl}
                  referencePath={referencePath}
                  onReferenceUrl={setReferenceUrl}
                  onReferencePath={setReferencePath}
                  sections={styleCardSections}
                  onSections={setStyleCardSections}
                  styleCard={styleCard}
                  onStyleCard={setStyleCard}
                  styleCardId={styleCardId}
                  onStyleCardId={setStyleCardId}
                  extractPayload={extractPayload}
                  editPayload={{}}
                  onError={setError}
                  allowDrop={!isNativeApp()}
                />
                <DirectionFields
                  title="추출 방향"
                  help="어떤 구간을 남기고 무엇을 뺄지 자세히 적어 주세요. 프리셋에 함께 저장됩니다."
                  fields={EXTRACT_DIRECTION_FIELDS}
                  values={{
                    keep_notes: keepNotes,
                    avoid_notes: avoidNotes,
                    mood_notes: moodNotes,
                    people_notes: peopleNotes,
                    scene_notes: sceneNotes,
                    length_notes: lengthNotes,
                  }}
                  onChange={(key, value) => {
                    if (key === "keep_notes") setKeepNotes(value);
                    if (key === "avoid_notes") setAvoidNotes(value);
                    if (key === "mood_notes") setMoodNotes(value);
                    if (key === "people_notes") setPeopleNotes(value);
                    if (key === "scene_notes") setSceneNotes(value);
                    if (key === "length_notes") setLengthNotes(value);
                  }}
                />
                <section className="studio-card p-3">
                  <h2 className="mb-2 text-sm font-semibold">모드</h2>
                  <div className="mb-3 grid grid-cols-3 gap-1 rounded-lg border border-[var(--line)] p-0.5">
                    {MODES.map((item) => (
                      <button
                        key={item.id}
                        type="button"
                        onClick={() => setMode(item.id)}
                        className={`rounded-md px-2 py-1 text-sm ${mode === item.id ? "bg-[var(--accent)] text-black" : ""}`}
                      >
                        {item.label}
                      </button>
                    ))}
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-3">
                    <label>
                      앞 여유(초)
                      <input type="number" min={0} value={padBefore} onChange={(e) => setPadBefore(Number(e.target.value))} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1" />
                    </label>
                    <label>
                      뒤 여유(초)
                      <input type="number" min={0} value={padAfter} onChange={(e) => setPadAfter(Number(e.target.value))} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1" />
                    </label>
                    <label>
                      최소 길이
                      <input value={minLen} onChange={(e) => setMinLen(e.target.value)} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1" />
                    </label>
                    <label>
                      최대 길이
                      <input value={maxLen} onChange={(e) => setMaxLen(e.target.value)} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1" />
                    </label>
                    <label className="col-span-2 sm:col-span-1">
                      최대 클립
                      <select value={maxClips} onChange={(e) => setMaxClips(e.target.value)} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1">
                        <option value="3">3개</option>
                        <option value="5">5개</option>
                        <option value="unlimited">제한 없음</option>
                      </select>
                    </label>
                  </div>
                </section>
                <section className="studio-card p-3">
                  <button type="button" className="flex w-full items-center justify-between text-sm font-semibold" onClick={() => setAdvancedOpen((v) => !v)}>
                    저장과 화질
                    <span>{advancedOpen ? "접기" : "펼치기"}</span>
                  </button>
                  {advancedOpen ? (
                    <div className="mt-2 space-y-2 text-sm">
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={snap} onChange={(e) => setSnap(e.target.checked)} />
                        경계를 장면에 맞추기
                      </label>
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={merge} onChange={(e) => setMerge(e.target.checked)} />
                        겹치는 구간 합치기
                      </label>
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={skipIntro} onChange={(e) => setSkipIntro(e.target.checked)} />
                        반복 인트로 건너뛰기
                      </label>
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={autoSave} onChange={(e) => setAutoSave(e.target.checked)} />
                        점수 이상이면 바로 저장
                      </label>
                      {autoSave ? (
                        <label className="block text-xs">
                          자동 저장 점수
                          <input type="number" min={0} max={100} value={autoScore} onChange={(e) => setAutoScore(Number(e.target.value))} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1" />
                        </label>
                      ) : null}
                      <label className="block text-xs">
                        화질
                        <select value={encode} onChange={(e) => setEncode(e.target.value)} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1">
                          <option value="copy">원본 그대로</option>
                          <option value="h264">H.264 고화질</option>
                          <option value="prores">ProRes</option>
                        </select>
                      </label>
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={fcpxml} onChange={(e) => setFcpxml(e.target.checked)} />
                        FCPXML
                      </label>
                      <label className="flex items-center gap-2">
                        <input type="checkbox" checked={fcp7xml} onChange={(e) => setFcp7xml(e.target.checked)} />
                        FCP7 XML
                      </label>
                      <label className="block text-xs">
                        프로젝트 폴더 이름
                        <input value={nasSubfolder} onChange={(e) => setNasSubfolder(e.target.value)} className="mt-1 w-full rounded bg-[#0b0f17] px-2 py-1" />
                      </label>
                    </div>
                  ) : null}
                </section>
              </>
            )}
          </div>
          {stage === 1 ? (
            <div className="space-y-2 border-t border-[var(--line)] p-3">
              <button
                type="button"
                disabled={busy}
                onClick={startNewJob}
                className="w-full rounded-xl border border-[var(--line)] px-4 py-2 text-sm font-semibold disabled:opacity-60"
              >
                새 작업
              </button>
              <p className="text-[11px] text-slate-400">새 작업을 누르면 대기열, 진행, 결과, 입력 칸이 모두 비워집니다. 저장한 파일은 NAS 폴더에 남고, 이전 작업은 저장된 작업에서 다시 열 때만 화면에 나옵니다.</p>
              <button
                type="button"
                disabled={busy}
                onClick={running ? cancelJob : startJob}
                className={`w-full rounded-xl px-4 py-2.5 text-base font-semibold disabled:opacity-60 ${
                  running ? "bg-[var(--danger)] text-white" : "bg-[var(--accent)] text-black"
                }`}
              >
                {running ? "작업 중단" : "분석 시작"}
              </button>
            </div>
          ) : null}
        </aside>

        <section className="flex min-h-[70vh] min-w-0 flex-1 flex-col gap-3 overflow-hidden p-3 md:min-h-0">
          {stage === 1 ? <SavedJobs jobs={savedJobs} openJobId={job?.id || null} onOpen={openSavedJob} /> : null}
          <div className="grid grid-cols-2 gap-2 md:grid-cols-5">
            {[
              ["전체", counts.total],
              ["완료", counts.done],
              ["대기", counts.waiting],
              ["실패", counts.failed],
              ["제외", counts.skipped],
            ].map(([label, value]) => (
              <div key={String(label)} className="studio-card p-3">
                <p className="text-xs text-slate-400">{label}</p>
                <p className="text-xl font-semibold">{value}</p>
              </div>
            ))}
          </div>
          <div className="studio-card p-3">
            <div className="mb-2 flex items-center justify-between text-sm">
              <span>{job?.message || "아직 시작한 작업이 없습니다."}</span>
              <span>{job?.progress?.percent || 0}%</span>
            </div>
            <div className="h-2 overflow-hidden rounded-full bg-[#0b0f17]">
              <div className="h-full bg-[var(--accent)]" style={{ width: `${job?.progress?.percent || 0}%` }} />
            </div>
            {job?.excluded_count ? <p className="mt-2 text-xs text-slate-400">제외 {job.excluded_count}개</p> : null}
          </div>
          <div className="flex flex-wrap items-center gap-1">
            {FILTERS.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setFilter(item.id)}
                className={`rounded-full px-2 py-1 text-xs ${filter === item.id ? "bg-[var(--accent)] text-black" : "border border-[var(--line)]"}`}
              >
                {item.label}
              </button>
            ))}
            <button type="button" className="ml-auto rounded-lg border border-[var(--line)] px-2 py-1 text-xs" onClick={retryFailed}>
              실패 다시 시도
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-1">
            <span className="text-xs text-slate-400">정렬</span>
            {SORTS.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setSortMode(item.id)}
                className={`rounded-full px-2 py-1 text-xs ${sortMode === item.id ? "bg-[var(--accent)] text-black" : "border border-[var(--line)]"}`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <div className="studio-card h-72 min-h-0 overflow-auto md:h-auto md:flex-1">
            <table className="w-full text-left text-sm">
              <thead className="sticky top-0 bg-[var(--card)] text-xs text-slate-400">
                <tr>
                  <th className="px-2 py-2">상태</th>
                  <th className="px-2 py-2">제목</th>
                  <th className="px-2 py-2">단계</th>
                  <th className="px-2 py-2">결과</th>
                </tr>
              </thead>
              <tbody>
                {!filtered.length ? (
                  <tr>
                    <td className="px-2 py-4 text-slate-400" colSpan={4}>
                      표시할 영상이 없습니다.
                    </td>
                  </tr>
                ) : (
                  filtered.map((video) => {
                    const short = video.error_short || "";
                    return (
                      <tr key={video.id} className="border-t border-[var(--line)] align-top">
                        <td className="px-2 py-2">{statusIcon(video.status)}</td>
                        <td className="px-2 py-2">{video.title || "영상"}</td>
                        <td className="px-2 py-2 text-xs text-slate-300">{stageLabel(video)}</td>
                        <td className="px-2 py-2 text-xs">
                          {short ? (
                            <button type="button" className="text-left text-[var(--danger)]" onClick={() => setOpenErrorId(openErrorId === video.id ? null : video.id)}>
                              {short}
                            </button>
                          ) : video.status === "analyzed" || video.status === "saved" ? (
                            "완료"
                          ) : (
                            "-"
                          )}
                          {openErrorId === video.id && video.error ? (
                            <pre className="mt-1 max-h-24 overflow-auto whitespace-pre-wrap text-[11px] text-slate-400">{video.error}</pre>
                          ) : null}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
          {job?.status === "done" && job.output_dir ? (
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
          {review.length ? (
            <div className="studio-card max-h-56 overflow-auto p-3">
              <div className="mb-2 flex items-center justify-between">
                <h2 className="text-sm font-semibold">검토 목록</h2>
                {job?.status === "review" ? (
                  <button type="button" className="rounded-lg bg-[var(--accent)] px-2 py-1 text-xs text-black" onClick={saveSelected}>
                    고른 구간 저장
                  </button>
                ) : null}
              </div>
              <div className="space-y-2">
                {review.map((cand) => (
                  <article key={cand.id} className="rounded-lg bg-[#0b0f17] p-2 text-xs">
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
                      {formatTime(cand.start_sec)} ~ {formatTime(cand.end_sec)}
                    </p>
                    <p>{cand.reason}</p>
                    <div className="mt-1 flex gap-2">
                      <input
                        type="number"
                        step="0.1"
                        defaultValue={cand.start_sec}
                        className="w-20 rounded bg-[#131926] px-1"
                        onBlur={(e) => patchCandidate(cand, Number(e.target.value), cand.end_sec)}
                      />
                      <input
                        type="number"
                        step="0.1"
                        defaultValue={cand.end_sec}
                        className="w-20 rounded bg-[#131926] px-1"
                        onBlur={(e) => patchCandidate(cand, cand.start_sec, Number(e.target.value))}
                      />
                    </div>
                  </article>
                ))}
              </div>
            </div>
          ) : null}
        </section>
      </div>

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onServerSaved={(url) => {
          setServerUrlState(url);
          setError("");
        }}
        onNasSaved={() => {
          api<SystemStatus>("/api/status")
            .then(setStatus)
            .catch(() => undefined);
        }}
      />
    </div>
  );
}
