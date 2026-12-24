"use client";

import { useEffect, useState } from "react";
import { registerPlugin } from "@capacitor/core";
import { HelpTip } from "@/components/HelpTip";
import { canUseDesktopDrop, isNativeApp } from "@/lib/api";
import { extractYoutubeUrls, NO_YOUTUBE_ERROR } from "@/lib/urls";

const FilePick = registerPlugin<{
  pickText: () => Promise<{ text: string }>;
}>("FilePick");

type Props = {
  value: string;
  onChange: (value: string) => void;
  onError: (message: string) => void;
};

export function UrlDropZone({ value, onChange, onError }: Props) {
  const [dragging, setDragging] = useState(false);
  const [desktopDrop, setDesktopDrop] = useState(false);
  const [native, setNative] = useState(false);

  useEffect(() => {
    setDesktopDrop(canUseDesktopDrop());
    setNative(isNativeApp());
  }, []);

  function applyText(text: string) {
    const urls = extractYoutubeUrls(text);
    if (!urls.length) {
      onError(NO_YOUTUBE_ERROR);
      return;
    }
    onError("");
    onChange(urls.join("\n"));
  }

  async function pickNativeFile() {
    try {
      const result = await FilePick.pickText();
      if (result.text) applyText(result.text);
    } catch {
      onError("주소 파일을 열지 못했습니다. 다시 골라 주세요.");
    }
  }

  async function readFiles(files: FileList | File[]) {
    const chunks: string[] = [];
    for (const file of Array.from(files)) {
      chunks.push(await file.text().catch(() => ""));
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
    applyText(dt.getData("text/uri-list") || dt.getData("text/plain") || dt.getData("text"));
  }

  async function pasteClipboard() {
    try {
      applyText(await navigator.clipboard.readText());
    } catch {
      onError("클립보드를 읽지 못했습니다. 입력칸에 직접 붙여 넣어 주세요.");
    }
  }

  const help = desktopDrop
    ? "주소 하나, 재생목록, 여러 줄을 넣을 수 있습니다. 주소나 글자 파일을 끌어다 놓아도 됩니다."
    : "주소 하나, 재생목록, 여러 줄을 넣을 수 있습니다. 파일 고르기와 다른 앱의 공유·열기도 됩니다.";

  const textarea = (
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
      rows={5}
      placeholder="유튜브 주소 또는 재생목록"
      className="min-h-28 w-full resize-y rounded-lg bg-[#0b0f17] p-2 text-sm outline-none"
    />
  );

  return (
    <section className="studio-card p-3">
      <div className="mb-2 flex items-center justify-between gap-2">
        <h2 className="text-sm font-semibold">
          유튜브 주소
          <HelpTip text={help} />
        </h2>
        <div className="flex items-center gap-1">
          <button type="button" className="rounded-md border border-[var(--line)] px-2 py-1 text-xs" onClick={pasteClipboard} aria-label="붙여넣기" title="붙여넣기">
            붙여넣기
          </button>
          <button type="button" className="rounded-md border border-[var(--line)] px-2 py-1 text-xs" onClick={() => onChange("")} aria-label="지우기" title="지우기">
            지우기
          </button>
          {native ? (
            <button type="button" className="rounded-md border border-[var(--line)] px-2 py-1 text-xs" onClick={pickNativeFile}>
              파일
            </button>
          ) : (
            <label className="relative cursor-pointer rounded-md border border-[var(--line)] px-2 py-1 text-xs">
              파일
              <input
                type="file"
                accept=".txt,.csv,text/plain,text/csv"
                className="absolute inset-0 cursor-pointer opacity-0"
                onChange={async (e) => {
                  if (e.target.files?.length) await readFiles(e.target.files);
                  e.target.value = "";
                }}
              />
            </label>
          )}
        </div>
      </div>
      {desktopDrop ? (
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
          className={`rounded-xl border border-dashed p-1 ${dragging ? "border-[var(--accent)]" : "border-[var(--line)]"}`}
        >
          {textarea}
        </div>
      ) : (
        textarea
      )}
    </section>
  );
}
