"use client";

import React, { useState } from "react";
import { StyleCardEditor, sectionsToOverrides } from "@/components/StyleCardEditor";
import { api, apiUpload, type StyleCardAnalyzeResult, type StyleCardSections } from "@/lib/api";

type Props = {
  referenceUrl: string;
  referencePath: string;
  onReferenceUrl: (v: string) => void;
  onReferencePath: (v: string) => void;
  sections: StyleCardSections | null;
  onSections: (s: StyleCardSections | null) => void;
  styleCard: Record<string, unknown> | null;
  onStyleCard: (c: Record<string, unknown> | null) => void;
  styleCardId: string;
  onStyleCardId: (id: string) => void;
  extractPayload: Record<string, unknown>;
  editPayload: Record<string, unknown>;
  onError: (msg: string) => void;
  allowDrop?: boolean;
};

/** 영상 번호 없이 재생목록(list=)만 있는 유튜브 주소인지 봅니다. */
function isPlaylistOnly(raw: string): boolean {
  try {
    const url = new URL(raw.trim());
    if (!url.searchParams.get("list") || url.searchParams.get("v")) return false;
    return !(url.hostname.endsWith("youtu.be") && url.pathname.replace(/\//g, ""));
  } catch {
    return false;
  }
}

function syncCardFromSections(card: Record<string, unknown>, sections: StyleCardSections): Record<string, unknown> {
  const next = JSON.parse(JSON.stringify(card)) as Record<string, unknown>;
  const extract = (next.extract as Record<string, Record<string, unknown>>) || {};
  const edit = (next.edit as Record<string, Record<string, unknown>>) || {};
  for (const row of sections.extract) {
    extract[row.key] = { ...(extract[row.key] || {}), value: row.value };
  }
  for (const row of sections.edit) {
    edit[row.key] = { ...(edit[row.key] || {}), value: row.value };
  }
  next.extract = extract;
  next.edit = edit;
  return next;
}

export function ReferencePanel({
  referenceUrl,
  referencePath,
  onReferenceUrl,
  onReferencePath,
  sections,
  onSections,
  styleCard,
  onStyleCard,
  styleCardId,
  onStyleCardId,
  extractPayload,
  editPayload,
  onError,
  allowDrop = true,
}: Props) {
  const [analyzing, setAnalyzing] = useState(false);
  const [meta, setMeta] = useState<{ cached?: boolean; source?: string; max?: number }>({});

  async function analyze() {
    onError("");
    if (!referenceUrl.trim() && !referencePath.trim()) {
      onError("레퍼런스 유튜브 주소나 파일을 넣어 주세요.");
      return;
    }
    setAnalyzing(true);
    try {
      const body = {
        reference_url: referenceUrl,
        reference_path: referencePath,
        style_card_overrides: sections ? sectionsToOverrides(sections) : {},
        ...extractPayload,
        ...editPayload,
      };
      const data = await api<StyleCardAnalyzeResult>("/api/reference/analyze", {
        method: "POST",
        body: JSON.stringify(body),
      });
      onSections(data.sections);
      onStyleCard(data.style_card);
      onStyleCardId(data.style_card_id);
      setMeta({ cached: data.cached, source: data.source, max: data.reference_max_duration_sec });
    } catch (err) {
      onError(err instanceof Error ? err.message : "레퍼런스 분석에 실패했습니다.");
      onSections(null);
      onStyleCard(null);
      onStyleCardId("");
    } finally {
      setAnalyzing(false);
    }
  }

  async function onDrop(event: React.DragEvent<HTMLDivElement>) {
    if (!allowDrop) return;
    event.preventDefault();
    const file = event.dataTransfer.files?.[0];
    if (!file) return;
    try {
      const saved = await apiUpload<{ path: string }>("/api/stage2/upload", file);
      onReferencePath(saved.path);
    } catch (err) {
      onError(err instanceof Error ? err.message : "레퍼런스 파일을 올리지 못했습니다.");
    }
  }

  return (
    <div className="space-y-3 rounded-xl border border-dashed border-slate-600 p-4">
      <p className="text-sm font-medium text-slate-200">레퍼런스 (선택)</p>
      <p className="text-xs text-slate-400">견본의 편집·선정 방식만 참고합니다. 주제 내용은 원본에서 고릅니다.</p>
      <input
        className="w-full rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm"
        placeholder="유튜브 주소"
        value={referenceUrl}
        onChange={(e) => onReferenceUrl(e.target.value)}
      />
      {isPlaylistOnly(referenceUrl) ? (
        <p className="text-xs text-amber-300">재생목록 주소입니다. 목록의 첫 영상 하나만 받아 스타일 카드를 만듭니다.</p>
      ) : null}
      {allowDrop ? (
        <div
          className="rounded-lg border border-slate-700 bg-slate-950/50 p-3 text-sm text-slate-400"
          onDragOver={(e) => e.preventDefault()}
          onDrop={onDrop}
        >
          MP4/MOV 파일을 끌어다 놓으세요.
          {referencePath ? <p className="mt-2 text-slate-200">파일: {referencePath.split("/").pop()}</p> : null}
        </div>
      ) : (
        <label className="inline-block cursor-pointer rounded-lg bg-slate-800 px-3 py-2 text-sm">
          레퍼런스 파일 고르기
          <input
            type="file"
            accept=".mp4,.mov,video/mp4,video/quicktime"
            className="hidden"
            onChange={async (e) => {
              const file = e.target.files?.[0];
              if (file) {
                const saved = await apiUpload<{ path: string }>("/api/stage2/upload", file);
                onReferencePath(saved.path);
              }
              e.target.value = "";
            }}
          />
        </label>
      )}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="rounded-lg bg-sky-700 px-3 py-2 text-sm disabled:opacity-50"
          disabled={analyzing}
          onClick={() => analyze()}
        >
          {analyzing ? "분석 중…" : "스타일 카드 분석"}
        </button>
        {(referenceUrl || referencePath) && (
          <button
            type="button"
            className="rounded-lg bg-slate-700 px-3 py-2 text-sm"
            onClick={() => {
              onReferenceUrl("");
              onReferencePath("");
              onSections(null);
              onStyleCard(null);
              onStyleCardId("");
            }}
          >
            레퍼런스 지우기
          </button>
        )}
      </div>
      {sections && styleCard ? (
        <StyleCardEditor
          sections={sections}
          onChange={(next) => {
            onSections(next);
            onStyleCard(syncCardFromSections(styleCard, next));
          }}
          cached={meta.cached}
          source={meta.source}
          maxDurationSec={meta.max}
        />
      ) : null}
    </div>
  );
}