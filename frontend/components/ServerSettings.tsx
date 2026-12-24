"use client";

import { useState } from "react";
import { getServerUrl, normalizeServerUrl, setServerUrl } from "@/lib/api";

type Props = {
  onSaved: (url: string) => void;
};

export function ServerSettings({ onSaved }: Props) {
  const [value, setValue] = useState(() => getServerUrl());
  const [message, setMessage] = useState("");

  function save() {
    const normalized = normalizeServerUrl(value);
    if (!normalized) {
      setMessage("서버 주소를 적어 주세요. 예: juns-macmini 또는 100.x.x.x");
      return;
    }
    setServerUrl(normalized);
    setValue(normalized);
    setMessage("서버 주소를 저장했습니다.");
    onSaved(normalized);
  }

  return (
    <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
      <h2 className="mb-2 text-lg font-semibold">서버 주소</h2>
      <p className="mb-3 text-sm text-slate-300">
        아이폰·아이패드는 맥의 127.0.0.1에 연결할 수 없습니다. Tailscale 이름이나 100.x 주소를 넣으세요.
        앱을 쓰기 전에 폰에서 Tailscale을 켜 두세요. 포트 번호를 빼면 8000을 씁니다.
      </p>
      <div className="flex flex-col gap-2 sm:flex-row">
        <input
          value={value}
          onChange={(e) => setValue(e.target.value)}
          placeholder="예: juns-macmini 또는 100.64.x.x"
          className="flex-1 rounded-lg bg-[#0d1426] px-3 py-2"
          autoCapitalize="none"
          autoCorrect="off"
        />
        <button type="button" className="rounded-lg bg-[var(--accent)] px-3 py-2 text-black" onClick={save}>
          서버 주소 저장
        </button>
      </div>
      {message ? <p className="mt-2 text-sm text-slate-300">{message}</p> : null}
    </section>
  );
}
