"use client";

import { HelpTip } from "@/components/HelpTip";
import type { StyleCardSectionRow, StyleCardSections } from "@/lib/api";

type Props = {
  sections: StyleCardSections | null;
  onChange: (sections: StyleCardSections) => void;
  cached?: boolean;
  source?: string;
  maxDurationSec?: number;
};

function patchSection(
  sections: StyleCardSections,
  group: "extract" | "edit",
  key: string,
  value: string,
): StyleCardSections {
  const rows = sections[group].map((row) => (row.key === key ? { ...row, value } : row));
  return { ...sections, [group]: rows };
}

function RowField({ row, onValue }: { row: StyleCardSectionRow; onValue: (v: string) => void }) {
  return (
    <label className="block text-sm">
      <span className="flex items-center gap-2 text-slate-200">
        {row.label}
        {row.reference_only ? (
          <span className="rounded bg-slate-700 px-1.5 py-0.5 text-xs text-amber-200">참고만 함</span>
        ) : (
          <span className="rounded bg-emerald-900/60 px-1.5 py-0.5 text-xs text-emerald-200">적용</span>
        )}
      </span>
      <textarea
        className="mt-1 w-full rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm"
        rows={2}
        value={row.value}
        onChange={(e) => onValue(e.target.value)}
      />
    </label>
  );
}

export function StyleCardEditor({ sections, onChange, cached, source, maxDurationSec }: Props) {
  if (!sections) return null;
  return (
    <div className="space-y-4 rounded-xl border border-slate-700 bg-slate-900/50 p-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-300">
        <span className="font-medium text-white">스타일 카드</span>
        {cached ? <span className="text-emerald-300">(저장된 분석 재사용)</span> : <span className="text-sky-300">(새로 분석)</span>}
        {source ? <span className="truncate text-slate-500">출처: {source}</span> : null}
        {maxDurationSec ? (
          <HelpTip
            text={`레퍼런스는 비용을 줄이기 위해 앞 ${Math.round(maxDurationSec / 60)}분만 분석합니다. 서버 설정 REFERENCE_MAX_DURATION_SEC으로 바꿀 수 있습니다.`}
          />
        ) : null}
      </div>
      <div>
        <h4 className="mb-2 text-sm font-semibold text-sky-200">추출 의도 (무엇을 고를지)</h4>
        <div className="space-y-3">
          {sections.extract.map((row) => (
            <RowField key={row.key} row={row} onValue={(v) => onChange(patchSection(sections, "extract", row.key, v))} />
          ))}
        </div>
      </div>
      <div>
        <h4 className="mb-2 text-sm font-semibold text-violet-200">편집 의도 (어떻게 만들지)</h4>
        <div className="space-y-3">
          {sections.edit.map((row) => (
            <RowField key={row.key} row={row} onValue={(v) => onChange(patchSection(sections, "edit", row.key, v))} />
          ))}
        </div>
      </div>
    </div>
  );
}

export function sectionsToOverrides(sections: StyleCardSections): { extract: Record<string, { value: string }>; edit: Record<string, { value: string }> } {
  const extract: Record<string, { value: string }> = {};
  const edit: Record<string, { value: string }> = {};
  for (const row of sections.extract) extract[row.key] = { value: row.value };
  for (const row of sections.edit) edit[row.key] = { value: row.value };
  return { extract, edit };
}