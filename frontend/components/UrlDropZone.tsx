"use client";

import { useRef, useState } from "react";
import { extractYoutubeUrls, NO_YOUTUBE_ERROR } from "@/lib/urls";

type Props = {
  value: string;
  onChange: (value: string) => void;
  onError: (message: string) => void;
};

export function UrlDropZone({ value, onChange, onError }: Props) {
  const [dragging, setDragging] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  function applyText(text: string) {
    const urls = extractYoutubeUrls(text);
    if (!urls.length) {
      onError(NO_YOUTUBE_ERROR);
      return;
    }
    onError("");
    onChange(urls.join("\n"));
  }

  async function readFiles(files: FileList | File[]) {
    const chunks: string[] = [];
    for (const file of Array.from(files)) {
      const name = file.name.toLowerCase();
      if (name.endsWith(".txt") || name.endsWith(".csv") || file.type.startsWith("text/") || !file.type) {
        chunks.push(await file.text());
      } else {
        chunks.push(await file.text().catch(() => ""));
      }
    }
    applyText(chunks.join("\n"));
  }

  async function onDrop(event: React.DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const dt = event.dataTransfer;
    if (dt.files?.length) {
      await readFiles(dt.files);
      return;
    }
    const text = dt.getData("text/uri-list") || dt.getData("text/plain") || dt.getData("text");
    applyText(text);
  }

  async function pasteClipboard() {
    try {
      const text = await navigator.clipboard.readText();
      applyText(text);
    } catch {
      onError("클립보드를 읽지 못했습니다. 입력칸에 직접 붙여 넣어 주세요.");
    }
  }

  return (
    <section className="rounded-2xl border border-[var(--line)] bg-[var(--card)] p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">유튜브 주소</h2>
        <div className="flex flex-wrap gap-2">
          <button type="button" className="rounded-lg bg-[#243154] px-3 py-2 text-sm" onClick={pasteClipboard}>
            붙여넣기
          </button>
          <button type="button" className="rounded-lg bg-[#243154] px-3 py-2 text-sm" onClick={() => onChange("")}>
            지우기
          </button>
          <button type="button" className="rounded-lg bg-[#243154] px-3 py-2 text-sm" onClick={() => fileRef.current?.click()}>
            주소 파일 고르기
          </button>
        </div>
      </div>
      <p className="mb-3 text-sm text-slate-300">
        주소 하나, 재생목록, 여러 줄을 넣을 수 있습니다. 주소나 글자 파일(.txt, .csv)을 이 칸에 끌어다 놓아도 됩니다.
        휴대폰에서는 파일 고르기를 쓰세요.
      </p>
      <div
        onDragEnter={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
        className={`rounded-xl border-2 border-dashed p-2 ${dragging ? "border-[var(--accent)] bg-[#1b2744]" : "border-[var(--line)]"}`}
      >
        <textarea
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onPaste={(e) => {
            const text = e.clipboardData.getData("text");
            if (!text) return;
            const urls = extractYoutubeUrls(text);
            if (urls.length) {
              e.preventDefault();
              onError("");
              onChange(urls.join("\n"));
            }
          }}
          rows={7}
          placeholder="https://www.youtube.com/watch?v=...&#10;https://www.youtube.com/playlist?list=..."
          className="min-h-40 w-full resize-y rounded-lg bg-[#0d1426] p-3 text-base outline-none"
        />
        <p className="px-1 pt-2 text-sm text-slate-400">여기로 주소나 파일을 끌어다 놓으세요.</p>
      </div>
      <input
        ref={fileRef}
        type="file"
        accept=".txt,.csv,text/plain,text/csv"
        className="hidden"
        onChange={async (e) => {
          if (e.target.files?.length) await readFiles(e.target.files);
          e.target.value = "";
        }}
      />
    </section>
  );
}
