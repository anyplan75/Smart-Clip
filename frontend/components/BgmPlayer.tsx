"use client";

import { useEffect, useRef, useState } from "react";
import { apiUrl, formatTime } from "@/lib/api";

export type BgmTrack = {
  id: string;
  path: string;
  title: string;
  selected?: number | boolean;
};

type Props = {
  tracks: BgmTrack[];
  disabled?: boolean;
  onSelect: (id: string) => void;
};

export function BgmPlayer({ tracks, disabled, onSelect }: Props) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playingId, setPlayingId] = useState<string | null>(null);
  const [current, setCurrent] = useState(0);
  const [duration, setDuration] = useState(0);

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    const onTime = () => setCurrent(audio.currentTime || 0);
    const onMeta = () => setDuration(audio.duration || 0);
    const onEnded = () => setPlayingId(null);
    audio.addEventListener("timeupdate", onTime);
    audio.addEventListener("loadedmetadata", onMeta);
    audio.addEventListener("ended", onEnded);
    return () => {
      audio.removeEventListener("timeupdate", onTime);
      audio.removeEventListener("loadedmetadata", onMeta);
      audio.removeEventListener("ended", onEnded);
    };
  }, []);

  function srcOf(track: BgmTrack) {
    return apiUrl(`/api/media/file?path=${encodeURIComponent(track.path)}`);
  }

  async function toggle(track: BgmTrack) {
    const audio = audioRef.current;
    if (!audio) return;
    if (playingId === track.id && !audio.paused) {
      audio.pause();
      setPlayingId(null);
      return;
    }
    if (audio.src !== srcOf(track) && !audio.src.endsWith(encodeURIComponent(track.path))) {
      audio.src = srcOf(track);
    } else if (!audio.src) {
      audio.src = srcOf(track);
    }
    if (playingId !== track.id) {
      audio.src = srcOf(track);
      setCurrent(0);
    }
    try {
      await audio.play();
      setPlayingId(track.id);
    } catch {
      setPlayingId(null);
    }
  }

  function seek(value: number) {
    const audio = audioRef.current;
    if (!audio) return;
    audio.currentTime = value;
    setCurrent(value);
  }

  if (!tracks.length) {
    return <p className="text-xs text-slate-400">후보곡이나 NAS 배경음악이 없습니다.</p>;
  }

  return (
    <div className="space-y-2">
      <audio ref={audioRef} preload="metadata" className="hidden" />
      {tracks.map((track) => {
        const active = playingId === track.id;
        return (
          <div key={track.id} className="rounded-lg border border-[var(--line)] p-2 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="radio"
                name="bgm"
                checked={Boolean(track.selected)}
                disabled={disabled}
                onChange={() => onSelect(track.id)}
              />
              <span className="min-w-28 flex-1">{track.title}</span>
              <button type="button" className="rounded-md border border-[var(--line)] px-2 py-1 text-xs" onClick={() => toggle(track)}>
                {active ? "일시정지" : "재생"}
              </button>
              <span className="text-xs text-slate-400">
                {active ? `${formatTime(current)} / ${formatTime(duration)}` : duration && playingId === track.id ? formatTime(duration) : "길이"}
              </span>
            </div>
            {active ? (
              <input
                type="range"
                min={0}
                max={duration || 0}
                step={0.1}
                value={Math.min(current, duration || 0)}
                onChange={(event) => seek(Number(event.target.value))}
                className="mt-2 w-full"
              />
            ) : null}
          </div>
        );
      })}
    </div>
  );
}
