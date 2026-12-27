"use client";

import { useEffect, useMemo, useState } from "react";
import { registerPlugin } from "@capacitor/core";
import { DirectionFields, EDIT_DIRECTION_FIELDS } from "@/components/DirectionFields";
import { ReferencePanel } from "@/components/ReferencePanel";
import { HelpTip } from "@/components/HelpTip";
import { lengthText, Stage2Progress } from "@/components/Stage2Progress";
import {
  api,
  apiUpload,
  apiUrl,
  canUseDesktopDrop,
  EditJob,
  FolderScan,
  isNativeApp,
  MediaRoots,
  NasFolder,
  Preset,
  StyleCardSections,
} from "@/lib/api";

const FilePick = registerPlugin<{
  pickMedia: () => Promise<{ files: { name: string; data: string; mime: string }[] }>;
}>("FilePick");

type Props = {
  initialFolder?: string;
  onError: (message: string) => void;
};

const PHOTO_MODES = [
  { id: "kenburns", label: "스마트 카메라 무빙 (빠름)" },
  { id: "parallax", label: "2.5D 패럴랙스 (추천)" },
  { id: "veo", label: "Veo 시네마틱" },
  { id: "mix", label: "스마트 혼합 (추천)" },
];

export function Stage2Panel({ initialFolder, onError }: Props) {
  const [folders, setFolders] = useState<NasFolder[]>([]);
  const [folder, setFolder] = useState(initialFolder || "");
  const [scan, setScan] = useState<FolderScan | null>(null);
  const [desktopDrop, setDesktopDrop] = useState(false);
  const [native, setNative] = useState(false);
  const [referenceUrl, setReferenceUrl] = useState("");
  const [referencePath, setReferencePath] = useState("");
  const [styleCard, setStyleCard] = useState<Record<string, unknown> | null>(null);
  const [styleCardId, setStyleCardId] = useState("");
  const [styleCardSections, setStyleCardSections] = useState<StyleCardSections | null>(null);
  const [photoMode, setPhotoMode] = useState("mix");
  const [mismatch, setMismatch] = useState("blur");
  const [filmGrain, setFilmGrain] = useState(false);
  const [lightLeak, setLightLeak] = useState(false);
  const [lengthMode, setLengthMode] = useState<"time" | "music">("time");
  const [minutes, setMinutes] = useState("1");
  const [seconds, setSeconds] = useState("0");
  const [ratio, setRatio] = useState("16:9");
  const [quality, setQuality] = useState("FHD");
  const [fps, setFps] = useState("30");
  const [reframe, setReframe] = useState(true);
  const [speedRamp, setSpeedRamp] = useState(false);
  const [transition, setTransition] = useState("cut");
  const [motion, setMotion] = useState("opening");
  const [typography, setTypography] = useState("cinematic");
  const [ducking, setDucking] = useState(true);
  const [sfx, setSfx] = useState(true);
  const [bgmMode, setBgmMode] = useState("nas");
  const [editKeep, setEditKeep] = useState("");
  const [editAvoid, setEditAvoid] = useState("");
  const [editMood, setEditMood] = useState("");
  const [editPeople, setEditPeople] = useState("");
  const [editScenes, setEditScenes] = useState("");
  const [editLength, setEditLength] = useState("");
  const [editStyle, setEditStyle] = useState("");
  const [presets, setPresets] = useState<Preset[]>([]);
  const [presetName, setPresetName] = useState("");
  const [presetId, setPresetId] = useState<string | null>(null);
  const [job, setJob] = useState<EditJob | null>(null);
  const [live, setLive] = useState(true);
  const [busy, setBusy] = useState(false);
  const [roots, setRoots] = useState<MediaRoots | null>(null);
  const [mediaMode, setMediaMode] = useState<"nas" | "other">("nas");
  const [mediaOther, setMediaOther] = useState("");

  useEffect(() => {
    setDesktopDrop(canUseDesktopDrop());
    setNative(isNativeApp());
  }, []);

  useEffect(() => {
    if (initialFolder) setFolder(initialFolder);
  }, [initialFolder]);

  useEffect(() => {
    api<{ folders: NasFolder[] }>("/api/nas/folders")
      .then((data) => {
        setFolders(data.folders);
        if (!folder && data.folders[0]) setFolder(data.folders[0].path);
      })
      .catch((err) => onError(err instanceof Error ? err.message : "NAS 폴더를 불러오지 못했습니다."));
    api<{ presets: Preset[] }>("/api/presets")
      .then((data) => setPresets(data.presets))
      .catch(() => undefined);
    // 마지막으로 쓴 Final Cut 원본 위치를 서버에서 받아 그대로 고릅니다.
    api<MediaRoots>("/api/stage2/media-roots")
      .then((data) => {
        setRoots(data);
        if (data.last && data.last !== data.default) {
          setMediaMode("other");
          setMediaOther(data.last);
        }
      })
      .catch(() => undefined);
    // 처음 한 번만 폴더 목록을 받습니다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!folder) return;
    api<FolderScan>("/api/nas/scan", { method: "POST", body: JSON.stringify({ folder }) })
      .then((data) => {
        setScan(data);
        if (data.style_card) {
          setStyleCard(data.style_card);
          setStyleCardSections(data.style_card_sections || null);
        }
      })
      .catch((err) => onError(err instanceof Error ? err.message : "폴더를 세지 못했습니다."));
  }, [folder, onError]);

  const editPayload = useMemo(
    () => ({
      edit_keep: editKeep,
      edit_avoid: editAvoid,
      edit_mood: editMood,
      edit_people: editPeople,
      edit_scenes: editScenes,
      edit_length: editLength,
      edit_style: editStyle,
    }),
    [editKeep, editAvoid, editMood, editPeople, editScenes, editLength, editStyle],
  );

  useEffect(() => {
    // 화면을 다시 열면 서버에 저장된 마지막 자동편집을 그대로 이어서 보여 줍니다.
    api<{ job: EditJob | null }>("/api/stage2/jobs/latest")
      .then((data) => {
        if (data.job) setJob((current) => current || data.job);
      })
      .catch(() => undefined);
  }, []);

  const jobId = job?.id;
  const jobRunning = job?.status === "working" || job?.status === "queued";

  useEffect(() => {
    if (!jobId || !jobRunning) return;
    let closed = false;
    let poll: number | undefined;
    const refresh = () =>
      api<EditJob>(`/api/stage2/jobs/${jobId}`)
        .then((data) => {
          if (closed) return;
          setJob(data);
          setLive(true);
        })
        .catch(() => {
          if (!closed) setLive(false);
        });
    // 실시간 연결이 끊기면(앱이 뒤로 가거나 와이파이가 바뀌면) 3초마다 다시 물어봅니다.
    const startPolling = () => {
      if (poll === undefined) poll = window.setInterval(refresh, 3000);
    };
    let source: EventSource | null = null;
    try {
      source = new EventSource(apiUrl(`/api/stage2/jobs/${jobId}/events`));
      source.onmessage = (event) => {
        setJob(JSON.parse(event.data) as EditJob);
        setLive(true);
      };
      source.onerror = () => {
        source?.close();
        setLive(false);
        startPolling();
        refresh();
      };
    } catch {
      startPolling();
    }
    const onVisible = () => {
      if (document.visibilityState === "visible") refresh();
    };
    document.addEventListener("visibilitychange", onVisible);
    window.addEventListener("focus", onVisible);
    return () => {
      closed = true;
      source?.close();
      if (poll !== undefined) window.clearInterval(poll);
      document.removeEventListener("visibilitychange", onVisible);
      window.removeEventListener("focus", onVisible);
    };
  }, [jobId, jobRunning]);

  const hasPhotos = Boolean(scan?.has_photos);
  const minutesNum = Number.parseInt(minutes || "0", 10) || 0;
  const secondsNum = Number.parseInt(seconds || "0", 10) || 0;
  const totalSeconds = minutesNum * 60 + secondsNum;
  const lengthError =
    lengthMode === "music"
      ? ""
      : secondsNum < 0 || secondsNum > 59
        ? "초는 0~59 사이로 넣어 주세요."
        : minutesNum < 0
          ? "분은 0 이상으로 넣어 주세요."
          : totalSeconds < 5
            ? "편집 길이는 5초 이상이어야 합니다."
            : totalSeconds > 3600
              ? "편집 길이는 60분 이하로 넣어 주세요."
              : "";
  const lengthValue = lengthMode === "music" ? "music" : String(totalSeconds);
  const frameNote = useMemo(() => {
    if (lengthMode === "music" || lengthError) return "";
    const frame = fps === "29.97" ? 1001 / 30000 : fps === "23.976" ? 1001 / 24000 : 0;
    if (!frame) return "";
    const actual = Math.round(totalSeconds / frame) * frame;
    if (Math.abs(actual - totalSeconds) < 1e-6) return "";
    return `${fps}fps는 프레임 단위라 실제 길이는 ${actual.toFixed(3)}초입니다(1프레임 안 차이).`;
  }, [fps, lengthMode, lengthError, totalSeconds]);

  function setQuickLength(sec: number) {
    setLengthMode("time");
    setMinutes(String(Math.floor(sec / 60)));
    setSeconds(String(sec % 60));
  }

  async function uploadLocal(file: File) {
    const saved = await apiUpload<{ path: string }>("/api/stage2/upload", file);
    return saved.path;
  }

  async function onDropReference(event: React.DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const file = event.dataTransfer.files[0];
    if (!file) return;
    try {
      setReferencePath(await uploadLocal(file));
    } catch (err) {
      onError(err instanceof Error ? err.message : "레퍼런스 파일을 올리지 못했습니다.");
    }
  }

  async function pickNative(kind: "reference" | "photo") {
    try {
      const result = await FilePick.pickMedia();
      const first = result.files?.[0];
      if (!first) return;
      const binary = Uint8Array.from(atob(first.data), (c) => c.charCodeAt(0));
      const file = new File([binary], first.name, { type: first.mime || "application/octet-stream" });
      const path = await uploadLocal(file);
      if (kind === "reference") setReferencePath(path);
    } catch {
      onError("파일을 고르지 못했습니다. 다시 골라 주세요.");
    }
  }

  function loadPreset(preset: Preset) {
    setPresetId(preset.id);
    setEditKeep(preset.edit_keep || "");
    setEditAvoid(preset.edit_avoid || "");
    setEditMood(preset.edit_mood || "");
    setEditPeople(preset.edit_people || "");
    setEditScenes(preset.edit_scenes || "");
    setEditLength(preset.edit_length || "");
    setEditStyle(preset.edit_style || "");
  }

  async function savePreset() {
    if (!presetName.trim() && !presetId) {
      onError("프리셋 이름을 적어 주세요.");
      return;
    }
    try {
      const saved = await api<{ preset: Preset }>("/api/presets", {
        method: "POST",
        body: JSON.stringify({
          id: presetName.trim() ? undefined : presetId,
          name: presetName.trim() || presets.find((item) => item.id === presetId)?.name,
          edit_keep: editKeep,
          edit_avoid: editAvoid,
          edit_mood: editMood,
          edit_people: editPeople,
          edit_scenes: editScenes,
          edit_length: editLength,
          edit_style: editStyle,
        }),
      });
      setPresetId(saved.preset.id);
      setPresetName("");
      const data = await api<{ presets: Preset[] }>("/api/presets");
      setPresets(data.presets);
    } catch (err) {
      onError(err instanceof Error ? err.message : "프리셋을 저장하지 못했습니다.");
    }
  }

  async function startEdit() {
    onError("");
    if (!folder) {
      onError("편집할 NAS 폴더를 골라 주세요.");
      return;
    }
    if ((referenceUrl.trim() || referencePath.trim()) && !styleCard && !scan?.style_card) {
      onError("레퍼런스를 넣었다면 스타일 카드를 먼저 분석해 주세요.");
      return;
    }
    if (lengthError) {
      onError(lengthError);
      return;
    }
    const mediaRoot = mediaMode === "other" ? mediaOther.trim() : "";
    if (mediaMode === "other" && !mediaRoot.startsWith("/")) {
      onError("Final Cut 원본 위치는 /Volumes/… 처럼 / 로 시작하는 맥 경로로 넣어 주세요.");
      return;
    }
    setBusy(true);
    try {
      const data = await api<{ job: EditJob }>("/api/stage2/jobs", {
        method: "POST",
        body: JSON.stringify({
          folder,
          reference_url: referenceUrl,
          reference_path: referencePath,
          photo_mode: photoMode,
          mismatch,
          film_grain: filmGrain,
          light_leak: lightLeak,
          length: lengthValue,
          ratio,
          quality,
          fps,
          reframe,
          speed_ramp: speedRamp,
          transition,
          motion,
          typography,
          ducking,
          sfx,
          bgm_mode: bgmMode,
          preset_name: presetName.trim() || presets.find((item) => item.id === presetId)?.name || "",
          edit_keep: editKeep,
          edit_avoid: editAvoid,
          edit_mood: editMood,
          edit_people: editPeople,
          edit_scenes: editScenes,
          edit_length: editLength,
          edit_style: editStyle,
          style_card_id: styleCardId,
          style_card: styleCard || scan?.style_card || {},
          media_root: mediaRoot,
        }),
      });
      setJob(data.job);
      setLive(true);
      window.scrollTo({ top: 0, behavior: "smooth" });
    } catch (err) {
      onError(err instanceof Error ? err.message : "자동편집을 시작하지 못했습니다.");
    } finally {
      setBusy(false);
    }
  }

  const scanText = useMemo(() => {
    if (!scan) return "폴더를 고르면 영상과 사진 개수를 셉니다.";
    const kind =
      scan.kind === "mixed" ? "혼합" : scan.kind === "photos" ? "사진" : scan.kind === "videos" ? "영상" : "비어 있음";
    return `${kind} 폴더 · 영상 ${scan.video_count}개 · 사진 ${scan.photo_count}개` + (scan.skipped_clips ? ` · 1단계 클립 ${scan.skipped_clips}개는 빼 두었습니다` : "");
  }, [scan]);

  return (
    <div className="flex flex-col gap-4">
      {job ? <Stage2Progress job={job} live={live} roots={roots} onJob={setJob} onRoots={setRoots} /> : null}

      <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
        <h2 className="mb-2 text-lg font-semibold">
          NAS 폴더
          <HelpTip text="프로젝트 폴더를 고르면 영상과 사진 개수를 셉니다. 1단계에서 만든 클립은 다시 세지 않습니다. 결과는 그 프로젝트 폴더 안에만 저장합니다." />
        </h2>
        <select value={folder} onChange={(e) => setFolder(e.target.value)} className="w-full rounded-lg bg-[#0d1426] px-3 py-2">
          <option value="">폴더를 고르세요</option>
          {folders.map((item) => (
            <option key={item.path} value={item.path}>
              {item.name} (영상 {item.video_count} · 사진 {item.photo_count})
            </option>
          ))}
        </select>
        <p className="mt-2 text-sm text-slate-300">{scanText}</p>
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
        extractPayload={{}}
        editPayload={editPayload}
        onError={onError}
        allowDrop={desktopDrop}
      />


      <DirectionFields
        title="편집 방향"
        help="남길 내용, 피할 내용, 분위기, 사람, 장면, 길이 느낌, 편집 스타일을 자세히 적어 주세요. 프리셋에 함께 저장됩니다."
        fields={EDIT_DIRECTION_FIELDS}
        values={{
          edit_keep: editKeep,
          edit_avoid: editAvoid,
          edit_mood: editMood,
          edit_people: editPeople,
          edit_scenes: editScenes,
          edit_length: editLength,
          edit_style: editStyle,
        }}
        onChange={(key, value) => {
          if (key === "edit_keep") setEditKeep(value);
          if (key === "edit_avoid") setEditAvoid(value);
          if (key === "edit_mood") setEditMood(value);
          if (key === "edit_people") setEditPeople(value);
          if (key === "edit_scenes") setEditScenes(value);
          if (key === "edit_length") setEditLength(value);
          if (key === "edit_style") setEditStyle(value);
        }}
      />

      <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
        <h2 className="mb-2 text-lg font-semibold">편집 프리셋</h2>
        <div className="mb-3 flex flex-wrap gap-2">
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
        <div className="flex flex-col gap-2 sm:flex-row">
          <input
            value={presetName}
            onChange={(e) => setPresetName(e.target.value)}
            placeholder="새 프리셋 이름"
            className="flex-1 rounded-lg bg-[#0d1426] px-3 py-2"
          />
          <button type="button" className="rounded-lg bg-[#243154] px-3 py-2" onClick={savePreset}>
            편집 방향을 프리셋으로 저장
          </button>
        </div>
      </section>

      {hasPhotos ? (
        <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
          <h2 className="mb-2 text-lg font-semibold">사진 영상화</h2>
          <p className="mb-3 text-sm text-slate-300">이 폴더에 사진이 있어 사진 영상화 옵션을 켰습니다.</p>
          <div className="mb-3 flex flex-wrap gap-2">
            {PHOTO_MODES.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setPhotoMode(item.id)}
                className={`rounded-lg px-3 py-2 text-sm ${photoMode === item.id ? "bg-[var(--accent)] text-black" : "bg-[#243154]"}`}
              >
                {item.label}
              </button>
            ))}
          </div>
          <label className="mb-2 block text-sm">
            비율이 다를 때
            <select value={mismatch} onChange={(e) => setMismatch(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="blur">배경 흐리게</option>
              <option value="collage">2~3장 콜라주</option>
              <option value="crop">피사체 중심 자르기</option>
            </select>
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={filmGrain} onChange={(e) => setFilmGrain(e.target.checked)} />
            필름 그레인
          </label>
          <label className="flex items-center gap-2 text-sm">
            <input type="checkbox" checked={lightLeak} onChange={(e) => setLightLeak(e.target.checked)} />
            라이트 리크
          </label>
        </section>
      ) : (
        <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
          <h2 className="mb-2 text-lg font-semibold">사진 영상화</h2>
          <p className="text-sm text-slate-300">이 폴더에는 사진이 없어 사진 영상화 옵션을 숨겼습니다.</p>
        </section>
      )}

      <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4 text-sm">
        <h2 className="mb-2 text-lg font-semibold">
          편집 길이
          <HelpTip text="분과 초를 넣으면 Final Cut Pro 타임라인 총 길이를 그 값과 똑같이 맞춥니다. 음악에 맞춤을 고르면 배경음악 길이를 따릅니다." />
        </h2>
        <div className="mb-2 grid grid-cols-2 gap-1 rounded-lg bg-[#0d1426] p-1">
          <button
            type="button"
            onClick={() => setLengthMode("time")}
            className={`rounded-md px-2 py-1.5 ${lengthMode === "time" ? "bg-[var(--accent)] text-black" : ""}`}
          >
            시간 지정
          </button>
          <button
            type="button"
            onClick={() => setLengthMode("music")}
            className={`rounded-md px-2 py-1.5 ${lengthMode === "music" ? "bg-[var(--accent)] text-black" : ""}`}
          >
            음악에 맞춤
          </button>
        </div>
        {lengthMode === "time" ? (
          <>
            <div className="flex items-center gap-2">
              <input
                aria-label="분"
                type="number"
                inputMode="numeric"
                min={0}
                max={60}
                value={minutes}
                onChange={(e) => setMinutes(e.target.value.replace(/[^0-9]/g, ""))}
                className="w-20 rounded-lg bg-[#0d1426] px-3 py-2 text-right tabular-nums"
              />
              <span>분</span>
              <input
                aria-label="초"
                type="number"
                inputMode="numeric"
                min={0}
                max={59}
                value={seconds}
                onChange={(e) => setSeconds(e.target.value.replace(/[^0-9]/g, ""))}
                className="w-20 rounded-lg bg-[#0d1426] px-3 py-2 text-right tabular-nums"
              />
              <span>초</span>
            </div>
            <div className="mt-2 flex flex-wrap gap-1.5">
              {[15, 30, 60, 90, 180, 300].map((sec) => (
                <button
                  key={sec}
                  type="button"
                  onClick={() => setQuickLength(sec)}
                  className={`rounded-full px-2.5 py-1 text-xs ${totalSeconds === sec ? "bg-[var(--accent)] text-black" : "bg-[#243154]"}`}
                >
                  {lengthText(sec)}
                </button>
              ))}
            </div>
            {lengthError ? (
              <p className="mt-1 text-xs text-[var(--danger)]">{lengthError}</p>
            ) : (
              <p className="mt-1 text-xs text-slate-400">
                타임라인 총 길이를 정확히 {lengthText(totalSeconds)}({totalSeconds}초)로 맞춥니다.
                {frameNote ? ` ${frameNote}` : ""}
              </p>
            )}
          </>
        ) : (
          <p className="text-xs text-slate-400">배경음악 길이에 맞춥니다. 음악이 없으면 1분으로 만듭니다.</p>
        )}
      </section>

      <section className="grid gap-4 md:grid-cols-2">
        <div className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
          <h2 className="mb-3 text-lg font-semibold">출력</h2>
          <label className="mb-2 block text-sm">
            화면 비율
            <select value={ratio} onChange={(e) => setRatio(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="16:9">16:9</option>
              <option value="9:16">9:16</option>
              <option value="1:1">1:1</option>
            </select>
          </label>
          <label className="mb-2 block text-sm">
            화질
            <select value={quality} onChange={(e) => setQuality(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="FHD">FHD</option>
              <option value="4K">4K</option>
            </select>
          </label>
          <label className="block text-sm">
            초당 프레임
            <select value={fps} onChange={(e) => setFps(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="23.976">23.976</option>
              <option value="29.97">29.97</option>
              <option value="30">30</option>
              <option value="60">60</option>
            </select>
          </label>
        </div>
        <div className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
          <h2 className="mb-3 text-lg font-semibold">효과와 소리</h2>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={reframe} onChange={(e) => setReframe(e.target.checked)} />
            스마트 리프레임
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={speedRamp} onChange={(e) => setSpeedRamp(e.target.checked)} />
            스피드 램프
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={ducking} onChange={(e) => setDucking(e.target.checked)} />
            말할 때 배경음악 줄이기
          </label>
          <label className="mb-2 flex items-center gap-2 text-sm">
            <input type="checkbox" checked={sfx} onChange={(e) => setSfx(e.target.checked)} />
            효과음 넣기
          </label>
          <label className="mb-2 block text-sm">
            전환
            <select value={transition} onChange={(e) => setTransition(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="cut">컷</option>
              <option value="dissolve">디졸브</option>
            </select>
          </label>
          <label className="mb-2 block text-sm">
            모션그래픽
            <select value={motion} onChange={(e) => setMotion(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="opening">오프닝</option>
              <option value="divider">구분선</option>
              <option value="lower">하단 바</option>
              <option value="ending">엔딩</option>
            </select>
          </label>
          <label className="mb-2 block text-sm">
            자막 스타일
            <select value={typography} onChange={(e) => setTypography(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="minimal">미니멀</option>
              <option value="dynamic">다이나믹</option>
              <option value="cinematic">시네마틱</option>
            </select>
          </label>
          <label className="block text-sm">
            배경음악
            <select value={bgmMode} onChange={(e) => setBgmMode(e.target.value)} className="mt-1 w-full rounded-lg bg-[#0d1426] px-3 py-2">
              <option value="nas">NAS 폴더에서 고르기</option>
              <option value="generate">Lyria로 만들기</option>
            </select>
          </label>
        </div>
      </section>

      <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4 text-sm">
        <h2 className="mb-1 text-lg font-semibold">Final Cut 원본 위치</h2>
        <p className="mb-3 text-xs text-slate-400">
          Final Cut Pro를 여는 맥에서 원본 영상이 있는 곳입니다. 프로젝트 폴더 아래 구조는 그대로 두고 앞부분만 바꿔 타임라인에 적습니다.
        </p>
        <label className="mb-2 flex items-start gap-2">
          <input type="radio" name="media-root" checked={mediaMode === "nas"} onChange={() => setMediaMode("nas")} className="mt-1" />
          <span>
            NAS (기본)
            <span className="block break-all text-[11px] text-slate-400">{roots?.default || "NAS 기본 폴더"}</span>
          </span>
        </label>
        <label className="mb-2 flex items-start gap-2">
          <input type="radio" name="media-root" checked={mediaMode === "other"} onChange={() => setMediaMode("other")} className="mt-1" />
          <span>다른 위치 (외장 SSD 등)</span>
        </label>
        {mediaMode === "other" ? (
          <div className="ml-6">
            <input
              value={mediaOther}
              onChange={(e) => setMediaOther(e.target.value)}
              placeholder="/Volumes/Extreme SSD/MOVIE"
              className="w-full rounded-lg bg-[#0d1426] px-3 py-2"
              aria-label="Final Cut 원본 위치 경로"
            />
            {roots?.recent?.length ? (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {roots.recent.map((item) => (
                  <button
                    key={item}
                    type="button"
                    onClick={() => setMediaOther(item)}
                    className="rounded-md border border-[var(--line)] px-2 py-0.5 text-[11px]"
                  >
                    {item}
                  </button>
                ))}
              </div>
            ) : null}
            <p className="mt-1 text-[11px] text-slate-400">
              프로젝트 폴더를 담은 위 폴더를 넣습니다. 예: <code>/Volumes/Extreme SSD/MOVIE</code> 이면 원본은{" "}
              <code>/Volumes/Extreme SSD/MOVIE/{(folder || "프로젝트").split("/").filter(Boolean).pop()}/…</code> 에서 엽니다.
            </p>
          </div>
        ) : null}
      </section>

      <button
        type="button"
        disabled={busy || jobRunning || Boolean(lengthError)}
        onClick={startEdit}
        className="rounded-xl bg-[var(--accent)] px-4 py-3 text-lg font-semibold text-black disabled:opacity-60"
      >
        {busy ? "처리 중..." : jobRunning ? "자동편집 진행 중 (위에서 진행을 볼 수 있습니다)" : "자동편집 시작"}
      </button>

    </div>
  );
}
