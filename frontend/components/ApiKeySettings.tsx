"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type KeyStatus = {
  gemini: { configured: boolean };
  openai: { configured: boolean };
  anthropic: { configured: boolean };
};

export function ApiKeySettings() {
  const [status, setStatus] = useState<KeyStatus | null>(null);
  const [gemini, setGemini] = useState("");
  const [openai, setOpenai] = useState("");
  const [anthropic, setAnthropic] = useState("");
  const [message, setMessage] = useState("");

  useEffect(() => {
    api<KeyStatus>("/api/keys")
      .then(setStatus)
      .catch(() => setStatus(null));
  }, []);

  async function save() {
    setMessage("");
    try {
      const next = await api<KeyStatus>("/api/keys", {
        method: "POST",
        body: JSON.stringify({
          gemini_api_key: gemini,
          openai_api_key: openai,
          anthropic_api_key: anthropic,
        }),
      });
      setStatus(next);
      setGemini("");
      setOpenai("");
      setAnthropic("");
      setMessage("열쇠를 저장했습니다. 값은 화면에 다시 보여 주지 않습니다.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "열쇠를 저장하지 못했습니다.");
    }
  }

  return (
    <section className="studio-card space-y-2 p-3">
      <h3 className="text-sm font-semibold">API 키</h3>
      <p className="text-xs text-slate-400">
        제미나이 {status?.gemini.configured ? "있음" : "없음"} · OpenAI {status?.openai.configured ? "있음" : "없음"} · Anthropic{" "}
        {status?.anthropic.configured ? "있음" : "없음"}
      </p>
      <input className="w-full rounded-lg border border-[var(--line)] bg-transparent px-2 py-1 text-sm" type="password" placeholder="제미나이 키 (바꿀 때만 입력)" value={gemini} onChange={(e) => setGemini(e.target.value)} />
      <input className="w-full rounded-lg border border-[var(--line)] bg-transparent px-2 py-1 text-sm" type="password" placeholder="OpenAI 키 (바꿀 때만 입력)" value={openai} onChange={(e) => setOpenai(e.target.value)} />
      <input className="w-full rounded-lg border border-[var(--line)] bg-transparent px-2 py-1 text-sm" type="password" placeholder="Anthropic 키 (바꿀 때만 입력)" value={anthropic} onChange={(e) => setAnthropic(e.target.value)} />
      <button type="button" className="rounded-lg border border-[var(--line)] px-3 py-1 text-sm" onClick={save}>
        키 저장
      </button>
      {message ? <p className="text-xs text-slate-300">{message}</p> : null}
    </section>
  );
}
