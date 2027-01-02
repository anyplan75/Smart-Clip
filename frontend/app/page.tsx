"use client";

import { useEffect, useMemo, useState } from "react";
import { BgmPlayer, BgmTrack } from "@/components/BgmPlayer";
import { NativeBridge } from "@/components/NativeBridge";
import { SettingsModal } from "@/components/SettingsModal";
import {
  api,
  apiUpload,
  apiUrl,
  canUseDesktopDrop,
  formatBytes,
  getServerUrl,
  isIosLike,
  isNativeApp,
  NasFolder,
  StudioCard,
  StudioJob,
  SystemStatus,
  YoutubeSaveJob,
} from "@/lib/api";
import { extractYoutubeUrls, NO_YOUTUBE_ERROR } from "@/lib/urls";

const STAGES = [
  { id: 1, label: "1. 브리핑" },
  { id: 2, label: "2. 스토리보드 검수" },
  { id: 3, label: "3. 마스터 내보내기" },
] as const;

const PRESETS = [
  { id: "documentary", label: "감성 다큐멘터리" },
  { id: "cinematic", label: "시네마틱 하이라이트" },
  { id: "lecture", label: "핵심 강연·설교 요약" },
] as const;

const LENGTHS = ["60", "90", "120", "180"] as const;
const ACTS = [
  { id: "intro", label: "도입" },
  { id: "develop", label: "전개" },
  { id: "climax", label: "절정" },
  { id: "afterglow", label: "여운" },
] as const;

const BUSY = new Set(["queued", "selecting", "export_queued", "exporting", "lyria_queued", "lyria_generating"]);
const SAVE_BUSY = new Set(["queued", "working"]);
const AUDIO_NOTE = "원본 음원, 다시 압축하지 않음";

function shotText(card: StudioCard) {
  return card.shot_label || "";
}

function cardTitle(card: StudioCard) {
  const title = (card.scene_title || "").trim();
  if (title) return title;
  return "장면 요약 없음";
}

function thumbSrc(card: StudioCard) {
  if (card.path) {
    const start = card.start != null ? `&start=${encodeURIComponent(String(card.start))}` : "";
    return apiUrl(`/api/media/thumbnail?path=${encodeURIComponent(card.path)}${start}`);
  }
  if (card.thumb_name) return apiUrl(`/api/thumbs/${card.thumb_name}`);
  return "";
}

function fileSrc(card: StudioCard) {
  if (card.path) return apiUrl(`/api/media/file?path=${encodeURIComponent(card.path)}`);
  return thumbSrc(card);
}

export default function HomePage() {
  const [status, setStatus] = useState<SystemStatus | null>(null);
  const [stage, setStage] = useState<1 | 2 | 3>(1);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [error, setError] = useState("");
  const [serverUrl, setServerUrlState] = useState("");
  const [sourceKind, setSourceKind] = useState<"youtube" | "nas">("youtube");
  const [youtubeText, setYoutubeText] = useState("");
  const [nasFolder, setNasFolder] = useState("");
  const [folders, setFolders] = useState<NasFolder[]>([]);
  const [folderError, setFolderError] = useState("");
  const [referenceUrl, setReferenceUrl] = useState("");
  const [referencePath, setReferencePath] = useState("");
  const [referenceOpen, setReferenceOpen] = useState(false);
  const [saveOpen, setSaveOpen] = useState(false);
  const [desktopDrop, setDesktopDrop] = useState(false);
  const [refDragging, setRefDragging] = useState(false);
  const [intent, setIntent] = useState("");
  const [preset, setPreset] = useState<(typeof PRESETS)[number]["id"]>("documentary");
  const [length, setLength] = useState("60");
  const [customLength, setCustomLength] = useState("");
  const [ratio, setRatio] = useState<"16:9" | "9:16">("16:9");
  const [padBefore, setPadBefore] = useState(3);
  const [padAfter, setPadAfter] = useState(3);
  const [mismatch, setMismatch] = useState("blur");
  const [mediaRoot, setMediaRoot] = useState("");
  const [job, setJob] = useState<StudioJob | null>(null);
  const [nasBgm, setNasBgm] = useState<BgmTrack[]>([]);
  const [saveKind, setSaveKind] = useState<"video" | "audio">("video");
  const [saveJob, setSaveJob] = useState<YoutubeSaveJob | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const [preview, setPreview] = useState<StudioCard | null>(null);
  const ios = typeof window !== "undefined" ? isIosLike() : false;

  const cards = job?.scan?.cards || [];
  const jobBgm = job?.scan?.bgm || [];
  const bgm: BgmTrack[] = jobBgm.length
    ? jobBgm
    : nasBgm.map((track, index) => ({ ...track, id: track.id || `nas-${index}`, selected: 0 }));
  const running = Boolean(job && BUSY.has(job.status));
  const saving = Boolean(saveJob && SAVE_BUSY.has(saveJob.status));
  const nasOk = Boolean(status?.nas.writable);
  const chosenLength = customLength.trim() || length;

  useEffect(() => {
    const saved = getServerUrl();
    setServerUrlState(saved);
    setDesktopDrop(canUseDesktopDrop());
    if (isNativeApp() && !saved) {
      setError("먼저 설정에서 서버 주소를 저장해 주세요.");
      setSettingsOpen(true);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    async function load() {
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
        const folderData = await api<{ folders: NasFolder[] }>("/api/nas/folders");
        if (!cancelled) {
          setFolders(folderData.folders || []);
          setFolderError("");
          if (!nasFolder && folderData.folders[0]) setNasFolder(folderData.folders[0].path);
        }
      } catch (err) {
        if (!cancelled) {
          setFolders([]);
          setFolderError(err instanceof Error ? err.message : "NAS 폴더 목록을 읽지 못했습니다.");
        }
      }
      try {
        const bgmData = await api<{ tracks: { path: string; title: string }[] }>("/api/studio/bgm");
        if (!cancelled) {
          setNasBgm((bgmData.tracks || []).map((track, index) => ({ id: `nas-${index}`, path: track.path, title: track.title, selected: 0 })));
        }
      } catch {
        if (!cancelled) setNasBgm([]);
      }
    }
    load();
    const timer = setInterval(async () => {
      try {
        const data = await api<SystemStatus>("/api/status");
        if (!cancelled) setStatus(data);
      } catch {
        if (!cancelled) setStatus(null);
      }
    }, 8000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [serverUrl]);

  useEffect(() => {
    if (sourceKind !== "nas") return;
    let cancelled = false;
    api<{ folders: NasFolder[] }>("/api/nas/folders")
      .then((folderData) => {
        if (cancelled) return;
        setFolders(folderData.folders || []);
        setFolderError("");
        if (!nasFolder && folderData.folders[0]) setNasFolder(folderData.folders[0].path);
      })
      .catch((err) => {
        if (cancelled) return;
        setFolders([]);
        setFolderError(err instanceof Error ? err.message : "NAS 폴더 목록을 읽지 못했습니다.");
      });
    return () => {
      cancelled = true;
    };
  }, [sourceKind, nasFolder]);

  useEffect(() => {
    api<{ job: StudioJob | null }>("/api/studio/jobs/latest")
      .then((data) => {
        if (!data.job) return;
        setJob(data.job);
        if (data.job.status === "reviewing" || data.job.status === "lyria_queued" || data.job.status === "lyria_generating") setStage(2);
        if (data.job.status === "exporting" || data.job.status === "export_queued" || data.job.status === "done") setStage(3);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    api<{ job: YoutubeSaveJob | null }>("/api/youtube/save/latest")
      .then((data) => {
        if (data.job) setSaveJob(data.job);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    if (!saveJob?.id || !SAVE_BUSY.has(saveJob.status)) return;
    const timer = setInterval(() => {
      api<YoutubeSaveJob>(`/api/youtube/save/${saveJob.id}`)
        .then(setSaveJob)
        .catch(() => undefined);
    }, 2000);
    return () => clearInterval(timer);
  }, [saveJob?.id, saveJob?.status]);

  useEffect(() => {
    if (!job?.id) return;
    const source = new EventSource(apiUrl(`/api/studio/jobs/${job.id}/events`));
    source.onmessage = (event) => {
      const next = JSON.parse(event.data) as StudioJob;
      setJob(next);
      if (next.status === "reviewing" || next.status === "lyria_queued" || next.status === "lyria_generating") setStage(2);
      if (next.status === "exporting" || next.status === "export_queued" || next.status === "done") setStage(3);
    };
    source.onerror = () => source.close();
    return () => source.close();
  }, [job?.id, job?.status]);

  useEffect(() => {
    if (!job?.id || !BUSY.has(job.status)) return;
    const timer = setInterval(() => {
      api<StudioJob>(`/api/studio/jobs/${job.id}`)
        .then((next) => {
          setJob(next);
          if (next.status === "reviewing" || next.status === "lyria_queued" || next.status === "lyria_generating") setStage(2);
          if (next.status === "done" || next.status === "exporting") setStage(3);
        })
        .catch(() => undefined);
    }, 2000);
    return () => clearInterval(timer);
  }, [job?.id, job?.status]);

  const visibleCards = useMemo(() => cards.filter((card) => !card.excluded), [cards]);

  async function pasteYoutube() {
    setError("");
    try {
      const text = await navigator.clipboard.readText();
      const found = extractYoutubeUrls(text);
      if (!found.length) {
        setError(NO_YOUTUBE_ERROR);
        return;
      }
      setYoutubeText(found[0]);
    } catch {
      setError("붙여넣기를 하지 못했습니다. 주소 칸에 직접 넣어 주세요.");
    }
  }

  async function startYoutubeSave() {
    setError("");
    if (!extractYoutubeUrls(youtubeText).length) {
      setError("유튜브 주소를 넣어 주세요.");
      return;
    }
    try {
      const data = await api<{ job: YoutubeSaveJob }>("/api/youtube/save", {
        method: "POST",
        body: JSON.stringify({
          kind: saveKind,
          youtube_text: youtubeText,
          urls: extractYoutubeUrls(youtubeText),
        }),
      });
      setSaveJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "유튜브 저장을 시작하지 못했습니다.");
    }
  }

  async function cancelYoutubeSave() {
    if (!saveJob?.id) return;
    try {
      const data = await api<{ job: YoutubeSaveJob }>(`/api/youtube/save/${saveJob.id}/cancel`, { method: "POST" });
      setSaveJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "유튜브 저장을 멈추지 못했습니다.");
    }
  }

  async function startSelect() {
    setError("");
    if (!intent.trim()) {
      setError("한 줄 기획 의도를 적어 주세요.");
      return;
    }
    if (sourceKind === "youtube" && !extractYoutubeUrls(youtubeText).length) {
      setError("유튜브 주소를 넣어 주세요.");
      return;
    }
    if (sourceKind === "nas" && !nasFolder) {
      setError("NAS 폴더를 골라 주세요.");
      return;
    }
    try {
      const data = await api<{ job: StudioJob }>("/api/studio/jobs", {
        method: "POST",
        body: JSON.stringify({
          source_kind: sourceKind,
          youtube_text: youtubeText,
          urls: extractYoutubeUrls(youtubeText),
          nas_folder: nasFolder,
          intent,
          preset,
          length: chosenLength,
          ratio,
          reference_url: referenceUrl,
          reference_path: referencePath,
          pad_before: padBefore,
          pad_after: padAfter,
          mismatch,
          media_root: mediaRoot,
        }),
      });
      setJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "1차 선별을 시작하지 못했습니다.");
    }
  }

  async function cancelJob() {
    if (!job?.id) return;
    try {
      const data = await api<{ job: StudioJob }>(`/api/studio/jobs/${job.id}/cancel`, { method: "POST" });
      setJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "작업을 멈추지 못했습니다.");
    }
  }

  async function patchBoard(body: Record<string, unknown>) {
    if (!job?.id) return;
    try {
      const data = await api<{ job: StudioJob }>(`/api/studio/jobs/${job.id}/board`, {
        method: "PATCH",
        body: JSON.stringify(body),
      });
      setJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "스토리보드를 고치지 못했습니다.");
    }
  }

  async function uploadReference(file: File) {
    setError("");
    const name = file.name.toLowerCase();
    if (!name.endsWith(".mp4") && !name.endsWith(".mov") && !file.type.startsWith("video/")) {
      setError("레퍼런스는 MP4 또는 MOV 영상 파일만 넣을 수 있습니다.");
      return;
    }
    try {
      const saved = await apiUpload<{ path: string; name: string }>("/api/stage2/upload", file);
      setReferencePath(saved.path);
    } catch (err) {
      setError(err instanceof Error ? err.message : "레퍼런스 파일을 올리지 못했습니다.");
    }
  }

  async function startLyria() {
    if (!job?.id) return;
    setError("");
    try {
      const data = await api<{ job: StudioJob }>(`/api/studio/jobs/${job.id}/lyria`, { method: "POST" });
      setJob(data.job);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lyria로 새 곡을 시작하지 못했습니다.");
    }
  }

  async function startExport() {
    if (!job?.id) return;
    setError("");
    try {
      const data = await api<{ job: StudioJob }>(`/api/studio/jobs/${job.id}/export`, {
        method: "POST",
        body: JSON.stringify({ media_root: mediaRoot, mismatch, pad_before: padBefore, pad_after: padAfter }),
      });
      setJob(data.job);
      setStage(3);
    } catch (err) {
      setError(err instanceof Error ? err.message : "마스터 내보내기를 시작하지 못했습니다.");
    }
  }

  function onDrop(targetId: string) {
    if (!dragId || dragId === targetId) return;
    const ids = cards.map((card) => card.id);
    const from = ids.indexOf(dragId);
    const to = ids.indexOf(targetId);
    if (from < 0 || to < 0) return;
    ids.splice(from, 1);
    ids.splice(to, 0, dragId);
    patchBoard({ order: ids });
    setDragId(null);
  }

  async function copyPath(path: string) {
    try {
      await navigator.clipboard.writeText(path);
    } catch {
      setError("경로를 복사하지 못했습니다.");
    }
  }

  function openFinder(path: string) {
    if (ios || isNativeApp()) {
      setError("파인더에서 열기는 맥에서만 됩니다. 아이폰에서는 경로를 복사해 맥에서 열어 주세요.");
      return;
    }
    window.open(`file://${path}`);
  }

  const summary = job?.summary;
  const fcpxmlPath = summary?.fcpxml || job?.result?.files?.[0]?.mac_path || "";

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
          setYoutubeText(found[0]);
          setSourceKind("youtube");
        }}
      />
      <header className="flex shrink-0 flex-col gap-2 border-b border-[var(--line)] px-3 py-2 sm:h-14 sm:flex-row sm:items-center sm:gap-2 sm:py-0">
        <div className="flex items-center gap-2">
          <strong className="shrink-0 whitespace-nowrap text-base">Smart Clip</strong>
          <div className="ml-auto flex shrink-0 items-center gap-2 text-xs sm:hidden">
            <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-[var(--line)] px-2 py-1">
              <span className={`h-2 w-2 rounded-full ${nasOk ? "bg-[var(--ok)]" : "bg-[var(--danger)]"}`} />
              NAS {formatBytes(status?.nas.free_bytes ?? null)}
            </span>
            <button type="button" className="rounded-md border border-[var(--line)] px-2 py-1" onClick={() => setSettingsOpen(true)} aria-label="설정">
              ⚙
            </button>
          </div>
        </div>
        <div className="grid w-full grid-cols-3 gap-1 rounded-lg border border-[var(--line)] p-0.5 text-[11px] leading-tight sm:flex sm:w-auto sm:flex-none sm:text-sm">
          {STAGES.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setStage(item.id)}
              className={`rounded-md px-1 py-1 text-center sm:whitespace-nowrap sm:px-2 ${stage === item.id ? "bg-[var(--accent)] text-black" : "text-slate-300"}`}
            >
              {item.label}
            </button>
          ))}
        </div>
        <div className="ml-auto hidden shrink-0 items-center gap-2 text-xs sm:flex">
          <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full border border-[var(--line)] px-2 py-1">
            <span className={`h-2 w-2 rounded-full ${nasOk ? "bg-[var(--ok)]" : "bg-[var(--danger)]"}`} />
            NAS {formatBytes(status?.nas.free_bytes ?? null)}
          </span>
          <button type="button" className="rounded-md border border-[var(--line)] px-2 py-1" onClick={() => setSettingsOpen(true)} aria-label="설정">
            ⚙
          </button>
        </div>
      </header>

      {error ? <div className="border-b border-[var(--line)] px-3 py-2 text-sm text-[var(--danger)]">{error}</div> : null}

      <main className="min-h-0 flex-1 overflow-y-auto p-4">
        {stage === 1 ? (
          <section className="mx-auto flex max-w-3xl flex-col gap-3">
            <div className="studio-card space-y-3 p-4">
              <h1 className="text-lg font-semibold">브리핑</h1>
              <div className="seg">
                <button type="button" className={sourceKind === "youtube" ? "on" : ""} onClick={() => setSourceKind("youtube")}>
                  유튜브
                </button>
                <button type="button" className={sourceKind === "nas" ? "on" : ""} onClick={() => setSourceKind("nas")}>
                  NAS 폴더
                </button>
              </div>
              {sourceKind === "youtube" ? (
                <>
                  <div className="flex gap-2">
                    <input
                      className="min-w-0 flex-1 rounded-xl border border-[var(--line)] bg-transparent p-3 text-sm"
                      placeholder="유튜브 주소"
                      value={youtubeText}
                      onChange={(e) => setYoutubeText(e.target.value)}
                    />
                    <button type="button" className="shrink-0 rounded-xl border border-[var(--line)] px-3 py-2 text-sm" onClick={pasteYoutube}>
                      붙여넣기
                    </button>
                  </div>
                  <button type="button" className="self-start text-sm text-slate-300" onClick={() => setSaveOpen((open) => !open)}>
                    {saveOpen ? "− 유튜브 저장 접기" : "+ 유튜브에서 NAS에 저장 (선택)"}
                  </button>
                  {saveOpen ? (
                    <div className="space-y-2 rounded-xl border border-[var(--line)] p-3">
                      <div className="seg">
                        <button type="button" className={saveKind === "video" ? "on" : ""} onClick={() => setSaveKind("video")}>
                          영상 최고화질
                        </button>
                        <button type="button" className={saveKind === "audio" ? "on" : ""} onClick={() => setSaveKind("audio")}>
                          음원만
                        </button>
                      </div>
                      {saveKind === "audio" ? <p className="text-xs text-slate-400">{AUDIO_NOTE}</p> : null}
                      {saving ? (
                        <button type="button" className="w-full rounded-xl bg-[var(--danger)] px-4 py-3 text-sm font-semibold text-white" onClick={cancelYoutubeSave}>
                          저장 중단
                        </button>
                      ) : (
                        <button type="button" className="w-full rounded-xl border border-[var(--accent)] px-4 py-3 text-sm font-semibold text-[var(--accent)]" onClick={startYoutubeSave}>
                          유튜브에서 받아서 NAS에 저장
                        </button>
                      )}
                      {saveJob?.message ? <p className="text-sm text-slate-300">{saveJob.message}</p> : null}
                      {saveJob?.status === "done" && saveJob.result?.folder ? (
                        <p className="text-xs text-slate-300">폴더: {saveJob.result.mac_folder || saveJob.result.folder}</p>
                      ) : null}
                    </div>
                  ) : null}
                </>
              ) : (
                <div className="space-y-2">
                  <select
                    className="w-full rounded-xl border border-[var(--line)] bg-transparent p-3 text-sm"
                    value={nasFolder}
                    onChange={(e) => setNasFolder(e.target.value)}
                  >
                    <option value="">{folders.length ? "폴더를 고르세요" : "폴더 목록 없음"}</option>
                    {folders.map((folder) => (
                      <option key={folder.path} value={folder.path}>
                        {folder.name}
                        {folder.video_count != null && folder.photo_count != null
                          ? ` · 영상 ${folder.video_count} · 사진 ${folder.photo_count}`
                          : ""}
                      </option>
                    ))}
                  </select>
                  {folderError ? <p className="text-xs text-[var(--danger)]">{folderError}</p> : null}
                </div>
              )}
              <input className="w-full rounded-xl border border-[var(--line)] bg-transparent p-3 text-sm" placeholder="한 줄 기획 의도" value={intent} onChange={(e) => setIntent(e.target.value)} />
              <div className="grid gap-2 sm:grid-cols-3">
                {PRESETS.map((item) => (
                  <button key={item.id} type="button" onClick={() => setPreset(item.id)} className={`rounded-xl border px-3 py-3 text-sm ${preset === item.id ? "border-[var(--accent)] bg-[var(--accent)]/15" : "border-[var(--line)]"}`}>
                    {item.label}
                  </button>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className="seg min-w-0 flex-1">
                  {LENGTHS.map((item) => (
                    <button
                      key={item}
                      type="button"
                      className={!customLength && length === item ? "on" : ""}
                      onClick={() => {
                        setLength(item);
                        setCustomLength("");
                      }}
                    >
                      {item}초
                    </button>
                  ))}
                </div>
                <input className="w-20 rounded-lg border border-[var(--line)] bg-transparent px-2 py-1 text-sm" placeholder="직접" value={customLength} onChange={(e) => setCustomLength(e.target.value)} />
              </div>
              <div className="seg">
                {(["16:9", "9:16"] as const).map((item) => (
                  <button key={item} type="button" className={ratio === item ? "on" : ""} onClick={() => setRatio(item)}>
                    {item}
                  </button>
                ))}
              </div>
              <button type="button" className="self-start text-sm text-slate-300" onClick={() => setReferenceOpen((open) => !open)}>
                {referenceOpen ? "− 레퍼런스 접기" : "+ 레퍼런스 영상 추가 (선택)"}
              </button>
              {referenceOpen ? (
                <div className="space-y-2">
                  <input className="w-full rounded-xl border border-[var(--line)] bg-transparent p-3 text-sm" placeholder="레퍼런스 주소" value={referenceUrl} onChange={(e) => setReferenceUrl(e.target.value)} />
                  {desktopDrop ? (
                    <div
                      onDragEnter={(event) => {
                        event.preventDefault();
                        setRefDragging(true);
                      }}
                      onDragOver={(event) => {
                        event.preventDefault();
                        setRefDragging(true);
                      }}
                      onDragLeave={() => setRefDragging(false)}
                      onDrop={async (event) => {
                        event.preventDefault();
                        setRefDragging(false);
                        const file = event.dataTransfer.files?.[0];
                        if (file) await uploadReference(file);
                      }}
                      className={`rounded-xl border border-dashed p-3 text-sm text-slate-300 ${refDragging ? "border-[var(--accent)]" : "border-[var(--line)]"}`}
                    >
                      MP4/MOV 파일을 놓거나 고르세요.
                      {referencePath ? <p className="mt-2 text-slate-200">파일: {referencePath.split("/").pop()}</p> : null}
                    </div>
                  ) : (
                    <label className="inline-flex cursor-pointer rounded-xl border border-[var(--line)] px-3 py-2 text-sm">
                      레퍼런스 영상 파일 고르기
                      <input
                        type="file"
                        accept=".mp4,.mov,video/mp4,video/quicktime"
                        className="hidden"
                        onChange={async (event) => {
                          const file = event.target.files?.[0];
                          if (file) await uploadReference(file);
                          event.target.value = "";
                        }}
                      />
                    </label>
                  )}
                </div>
              ) : null}
              {running && job?.status !== "exporting" && job?.status !== "export_queued" ? (
                <button type="button" className="w-full rounded-xl bg-[var(--danger)] px-4 py-3 text-sm font-semibold text-white" onClick={cancelJob}>
                  작업 중단
                </button>
              ) : (
                <button type="button" className="w-full rounded-xl bg-[var(--accent)] px-4 py-3 text-sm font-semibold text-black" onClick={startSelect}>
                  AI 감독 1차 선별 및 스토리보드 구성
                </button>
              )}
              {running && job?.status !== "exporting" && job?.status !== "export_queued" && job?.message ? (
                <p className="text-sm text-slate-300">{job.message}</p>
              ) : null}
            </div>
          </section>
        ) : null}

        {stage === 2 ? (
          <section className="mx-auto flex max-w-6xl flex-col gap-3">
            <div className="studio-card space-y-3 p-4">
              <h1 className="text-lg font-semibold">스토리보드 검수</h1>
              {job?.status !== "reviewing" && job?.status !== "done" ? (
                <p className="text-sm text-slate-300">1차 선별이 끝나면 여기에서 컷을 고칩니다.</p>
              ) : null}
              <div className="space-y-2">
                <p className="text-sm">배경음악</p>
                <BgmPlayer
                  tracks={bgm}
                  disabled={job?.status !== "reviewing" || !jobBgm.length}
                  onSelect={(id) => {
                    if (jobBgm.length) patchBoard({ bgm_id: id });
                  }}
                />
                {job?.status === "lyria_queued" || job?.status === "lyria_generating" ? (
                  <button type="button" className="w-full rounded-xl bg-[var(--danger)] px-4 py-3 text-sm font-semibold text-white" onClick={cancelJob}>
                    작업 중단
                  </button>
                ) : (
                  <button
                    type="button"
                    disabled={job?.status !== "reviewing"}
                    className="rounded-xl border border-[var(--line)] px-4 py-2 text-sm disabled:opacity-50"
                    onClick={startLyria}
                  >
                    Lyria로 새 곡 만들기
                  </button>
                )}
              </div>
            </div>
            {ACTS.map((act) => (
              <div key={act.id} className="studio-card p-4">
                <h2 className="mb-3 text-sm font-semibold">{act.label}</h2>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {cards
                    .filter((card) => card.act === act.id)
                    .map((card) => {
                      const src = thumbSrc(card);
                      return (
                        <article
                          key={card.id}
                          draggable
                          onDragStart={() => setDragId(card.id)}
                          onDragOver={(event) => event.preventDefault()}
                          onDrop={() => onDrop(card.id)}
                          className={`rounded-xl border border-[var(--line)] p-3 ${card.excluded ? "opacity-40" : ""}`}
                        >
                          <div className="mb-2 flex items-start justify-between gap-2">
                            <strong className="text-sm">{cardTitle(card)}</strong>
                            <button
                              type="button"
                              className="text-sm text-[var(--danger)]"
                              onClick={(event) => {
                                event.stopPropagation();
                                patchBoard({ exclude: [card.id] });
                              }}
                            >
                              X
                            </button>
                          </div>
                          <button type="button" className="mb-2 block w-full overflow-hidden rounded-lg" onClick={() => setPreview(card)}>
                            {src ? (
                              // eslint-disable-next-line @next/next/no-img-element
                              <img
                                src={src}
                                alt=""
                                className="aspect-video w-full object-cover"
                                loading="lazy"
                                onError={(event) => {
                                  event.currentTarget.style.display = "none";
                                  const fallback = event.currentTarget.nextElementSibling as HTMLElement | null;
                                  if (fallback) fallback.style.display = "flex";
                                }}
                              />
                            ) : null}
                            <div className={`aspect-video w-full items-center justify-center bg-black/30 text-xs text-slate-400 ${src ? "hidden" : "flex"}`}>
                              미리보기 없음
                            </div>
                          </button>
                          <p className="text-xs text-slate-300">
                            {shotText(card) ? `화각 ${shotText(card)}` : "화각 없음"}
                            {card.energy != null ? ` · 에너지 ${card.energy}` : ""}
                          </p>
                          {card.reason ? <p className="text-xs text-slate-400">{card.reason}</p> : <p className="text-xs text-slate-500">선정 이유 없음</p>}
                          <p className="mt-1 truncate text-[11px] text-slate-500">{card.filename || card.title}</p>
                          {card.kind === "photo" ? (
                            <div className="mt-2 flex gap-2 text-xs">
                              <button type="button" className={`rounded px-2 py-1 ${card.motion === "parallax" ? "bg-[var(--accent)] text-black" : "border border-[var(--line)]"}`} onClick={() => patchBoard({ motions: { [card.id]: "parallax" } })}>
                                2.5D
                              </button>
                              <button type="button" className={`rounded px-2 py-1 ${card.motion === "veo" ? "bg-[var(--accent)] text-black" : "border border-[var(--line)]"}`} onClick={() => patchBoard({ motions: { [card.id]: "veo" } })}>
                                Veo
                              </button>
                            </div>
                          ) : null}
                        </article>
                      );
                    })}
                </div>
              </div>
            ))}
            <button type="button" disabled={job?.status !== "reviewing" || !visibleCards.length} className="rounded-xl bg-[var(--accent)] px-4 py-3 text-sm font-semibold text-black disabled:opacity-50" onClick={startExport}>
              확정된 컷만 최고화질 추출 및 파이널 컷 파일 생성
            </button>
          </section>
        ) : null}

        {stage === 3 ? (
          <section className="mx-auto flex max-w-3xl flex-col gap-3">
            <div className="studio-card space-y-3 p-4">
              <h1 className="text-lg font-semibold">마스터 내보내기</h1>
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="rounded-xl border border-[var(--line)] p-3">
                  <p className="text-xs text-slate-400">클립 수</p>
                  <p className="text-lg font-semibold">{summary?.clip_count ?? visibleCards.length}</p>
                </div>
                <div className="rounded-xl border border-[var(--line)] p-3">
                  <p className="text-xs text-slate-400">총 길이</p>
                  <p className="text-lg font-semibold">{summary?.total_duration != null ? `${summary.total_duration}초` : "—"}</p>
                </div>
                <div className="rounded-xl border border-[var(--line)] p-3">
                  <p className="text-xs text-slate-400">해상도 / 비율</p>
                  <p className="text-lg font-semibold">
                    {summary?.resolution || "1920x1080"} · {summary?.ratio || (job?.settings?.ratio as string) || "16:9"}
                  </p>
                </div>
                <div className="rounded-xl border border-[var(--line)] p-3">
                  <p className="text-xs text-slate-400">선택한 배경음악</p>
                  <p className="text-lg font-semibold">{summary?.bgm_title || "없음"}</p>
                </div>
              </div>
              <div className="rounded-xl border border-[var(--line)] p-3">
                <p className="text-xs text-slate-400">생성된 FCPXML</p>
                <p className="break-all text-sm">{fcpxmlPath || "아직 없음"}</p>
              </div>
              <p className="text-sm text-slate-300">{job?.message || "검수를 마치면 여기에서 진행을 봅니다."}</p>
              <div className="h-2 overflow-hidden rounded-full bg-white/10">
                <div className="h-full bg-[var(--accent)]" style={{ width: `${job?.percent || job?.progress?.percent || 0}%` }} />
              </div>
              <ul className="space-y-1 text-sm">
                <li>{["exporting", "export_queued", "done"].includes(job?.status || "") ? "✓" : "·"} 고화질 추출</li>
                <li>{["exporting", "done"].includes(job?.status || "") ? "✓" : "·"} 사진 변환</li>
                <li>{job?.status === "done" ? "✓" : "·"} FCPXML 조립 · DTD 검증</li>
              </ul>
              {job?.status === "exporting" || job?.status === "export_queued" ? (
                <button type="button" className="w-full rounded-xl bg-[var(--danger)] px-4 py-3 text-sm font-semibold text-white" onClick={cancelJob}>
                  작업 중단
                </button>
              ) : null}
              <label className="block text-sm">
                Final Cut 원본 위치
                <input className="mt-1 w-full rounded-lg border border-[var(--line)] bg-transparent px-2 py-1" placeholder="비우면 NAS 기본" value={mediaRoot} onChange={(e) => setMediaRoot(e.target.value)} />
              </label>
              {job?.result ? (
                <div className="space-y-2 text-sm">
                  <p>NAS 경로: {job.result.mac_folder || job.result.folder}</p>
                  <div className="flex flex-wrap gap-2">
                    <button type="button" className="rounded-lg border border-[var(--line)] px-3 py-1" onClick={() => copyPath(job.result?.mac_folder || job.result?.folder || "")}>
                      경로 복사
                    </button>
                    <button type="button" className="rounded-lg border border-[var(--line)] px-3 py-1" onClick={() => openFinder(job.result?.mac_folder || job.result?.folder || "")}>
                      파인더에서 열기
                    </button>
                  </div>
                  {ios ? <p className="text-xs text-slate-400">파인더에서 열기는 맥에서만 됩니다. 아이폰에서는 경로를 복사하세요.</p> : null}
                </div>
              ) : null}
            </div>
          </section>
        ) : null}
      </main>

      {preview ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4" onClick={() => setPreview(null)}>
          <div className="max-h-[90vh] w-full max-w-5xl" onClick={(event) => event.stopPropagation()}>
            <div className="mb-2 flex items-center justify-between text-sm">
              <span>{cardTitle(preview)}</span>
              <button type="button" className="rounded-md border border-[var(--line)] px-2 py-1" onClick={() => setPreview(null)}>
                닫기
              </button>
            </div>
            {preview.kind === "photo" || (!preview.path && preview.thumb_name) ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={fileSrc(preview)} alt="" className="max-h-[80vh] w-full object-contain" />
            ) : preview.path ? (
              <video src={fileSrc(preview)} controls autoPlay className="max-h-[80vh] w-full bg-black" />
            ) : (
              // eslint-disable-next-line @next/next/no-img-element
              <img src={thumbSrc(preview)} alt="" className="max-h-[80vh] w-full object-contain" />
            )}
            <p className="mt-2 truncate text-xs text-slate-400">{preview.filename || preview.title}</p>
          </div>
        </div>
      ) : null}

      <SettingsModal
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onServerSaved={(url) => {
          setServerUrlState(url);
          setSettingsOpen(false);
        }}
        onNasSaved={() => undefined}
        padBefore={padBefore}
        padAfter={padAfter}
        mismatch={mismatch}
        onPadBefore={setPadBefore}
        onPadAfter={setPadAfter}
        onMismatch={setMismatch}
      />
    </div>
  );
}
