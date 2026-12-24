"use client";

import { useEffect, useState } from "react";
import { HelpTip } from "@/components/HelpTip";
import { api } from "@/lib/api";

type CookieInfo = {
  mode: string;
  browser: string;
  file_path: string | null;
  source: string;
  error: string | null;
};

const MODES = [
  { id: "chrome", label: "크롬 쿠키 자동 사용" },
  { id: "file", label: "cookies.txt 파일 경로 지정" },
  { id: "off", label: "사용 안 함" },
] as const;

export function YoutubeCookieSettings() {
  const [mode, setMode] = useState<(typeof MODES)[number]["id"]>("chrome");
  const [filePath, setFilePath] = useState("");
  const [info, setInfo] = useState<CookieInfo | null>(null);
  const [message, setMessage] = useState("");

  async function load() {
    try {
      const data = await api<CookieInfo>("/api/youtube/cookies");
      setInfo(data);
      if (data.mode === "file" || data.mode === "off" || data.mode === "chrome") {
        setMode(data.mode);
      } else {
        setMode("chrome");
      }
      setFilePath(data.file_path || "");
    } catch {
      setInfo(null);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function save() {
    try {
      const data = await api<CookieInfo>("/api/youtube/cookies", {
        method: "POST",
        body: JSON.stringify({ mode, file_path: filePath, browser: "chrome" }),
      });
      setInfo(data);
      setMessage(data.error || "유튜브 쿠키 설정을 저장했습니다. 쿠키 내용은 화면에 보여 주지 않습니다.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "유튜브 쿠키 설정을 저장하지 못했습니다.");
    }
  }

  return (
    <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
      <h2 className="mb-2 text-lg font-semibold">
        유튜브 쿠키
        <HelpTip text="유튜브가 봇 확인을 요구하면 맥의 크롬 쿠키를 쓰거나, cookies.txt 경로를 지정합니다. 쿠키 내용은 보여 주지도, 저장하지도 않습니다." />
      </h2>
      <div className="mb-3 flex flex-col gap-2">
        {MODES.map((item) => (
          <label key={item.id} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="youtube-cookie-mode"
              checked={mode === item.id}
              onChange={() => setMode(item.id)}
            />
            {item.label}
          </label>
        ))}
      </div>
      {mode === "file" ? (
        <input
          value={filePath}
          onChange={(e) => setFilePath(e.target.value)}
          placeholder="예: /Users/이름/cookies.txt"
          className="mb-3 w-full rounded-lg bg-[#0d1426] px-3 py-2"
          autoCapitalize="none"
          autoCorrect="off"
        />
      ) : null}
      <button type="button" className="rounded-lg bg-[var(--accent)] px-3 py-2 text-black" onClick={save}>
        유튜브 쿠키 설정 저장
      </button>
      {info?.error ? <p className="mt-2 text-sm text-[var(--danger)]">{info.error}</p> : null}
      {message ? <p className="mt-2 text-sm text-slate-300">{message}</p> : null}
    </section>
  );
}
