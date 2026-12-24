"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type NasPathInfo = {
  entered_path: string | null;
  path: string | null;
  writable: boolean;
  connected: boolean;
  error: string | null;
  folder_rule: string;
};

type Props = {
  onSaved: () => void;
};

export function NasPathSettings({ onSaved }: Props) {
  const [value, setValue] = useState("");
  const [info, setInfo] = useState<NasPathInfo | null>(null);
  const [message, setMessage] = useState("");

  async function load() {
    try {
      const data = await api<NasPathInfo>("/api/nas/path");
      setInfo(data);
      setValue(data.entered_path || "");
    } catch {
      setInfo(null);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function save() {
    try {
      const data = await api<NasPathInfo>("/api/nas/path", {
        method: "POST",
        body: JSON.stringify({ path: value }),
      });
      setInfo(data);
      setValue(data.entered_path || value);
      if (data.writable) {
        setMessage("NAS 저장 위치를 저장했습니다.");
      } else {
        setMessage(data.error || "저장 위치는 기억했습니다. 다만 지금은 NAS 폴더에 연결하지 못했습니다.");
      }
      onSaved();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "NAS 저장 위치를 저장하지 못했습니다.");
    }
  }

  return (
    <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
      <h2 className="mb-2 text-lg font-semibold">NAS 저장 위치</h2>
      <p className="mb-2 text-sm text-slate-300">
        지금 위치: {info?.entered_path || "아직 없음"}
        {info?.path && info.path !== info.entered_path ? ` → 맥에서 여는 폴더: ${info.path}` : ""}
      </p>
      <p className="mb-3 text-sm text-slate-300">
        {info?.folder_rule ||
          "기본 저장 폴더 아래에 프로젝트마다 폴더를 따로 만듭니다. 파일은 그 프로젝트 폴더 안에만 둡니다."}
      </p>
      <p className="mb-3 text-sm text-slate-400">
        나중에 바꿀 수 있습니다. Tailscale 이름이나 100.x 주소도 됩니다. 예: diskstation218/video/Smart Clip
      </p>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="예: smb://diskstation218/video/Smart Clip"
          className="flex-1 rounded-lg bg-[#0d1426] px-3 py-2"
          autoCapitalize="none"
          autoCorrect="off"
        />
        <button type="button" className="rounded-lg bg-[var(--accent)] px-3 py-2 text-black" onClick={save}>
          NAS 저장 위치 저장
        </button>
      </div>
      {info?.error ? <p className="mt-2 text-sm text-[var(--danger)]">{info.error}</p> : null}
      {message ? <p className="mt-2 text-sm text-slate-300">{message}</p> : null}
    </section>
  );
}
