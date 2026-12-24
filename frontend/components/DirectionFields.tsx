"use client";

import { HelpTip } from "@/components/HelpTip";

type Field = {
  key: string;
  label: string;
  placeholder: string;
};

type Props = {
  title: string;
  help: string;
  fields: Field[];
  values: Record<string, string>;
  onChange: (key: string, value: string) => void;
};

export function DirectionFields({ title, help, fields, values, onChange }: Props) {
  return (
    <section className="studio-card p-3">
      <h2 className="mb-2 text-sm font-semibold">
        {title}
        <HelpTip text={help} />
      </h2>
      <div className="flex flex-col gap-3">
        {fields.map((field) => (
          <label key={field.key} className="block text-sm">
            {field.label}
            <textarea
              value={values[field.key] || ""}
              onChange={(e) => onChange(field.key, e.target.value)}
              rows={3}
              className="mt-1 w-full rounded-lg bg-[#0b0f17] p-2 text-sm"
              placeholder={field.placeholder}
            />
          </label>
        ))}
      </div>
    </section>
  );
}

export const EXTRACT_DIRECTION_FIELDS = [
  { key: "keep_notes", label: "남길 내용", placeholder: "예: 결론을 말하는 부분, 핵심 성경 구절을 읽는 장면" },
  { key: "avoid_notes", label: "피할 내용", placeholder: "예: 광고, 잡담, 같은 말을 반복하는 구간" },
  { key: "mood_notes", label: "분위기", placeholder: "예: 차분하고 따뜻한 느낌, 너무 빠른 컷은 빼 주세요" },
  { key: "people_notes", label: "사람", placeholder: "예: 설교자가 정면을 보는 장면, 회중 반응" },
  { key: "scene_notes", label: "장면", placeholder: "예: 강단 전경, 자막이 크게 보이는 화면" },
  { key: "length_notes", label: "길이 느낌", placeholder: "예: 한 구간이 너무 짧지 않게, 말이 끝난 뒤 1초 정도 남겨 주세요" },
];

export const EDIT_DIRECTION_FIELDS = [
  { key: "edit_keep", label: "남길 내용", placeholder: "예: 설교 하이라이트와 찬양 후렴은 남겨 주세요" },
  { key: "edit_avoid", label: "피할 내용", placeholder: "예: 흔들린 화면, 안내 멘트, 너무 어두운 장면" },
  { key: "edit_mood", label: "분위기", placeholder: "예: 잔잔하고 경건한 느낌" },
  { key: "edit_people", label: "사람", placeholder: "예: 설교자 얼굴을 중심으로, 뒷모습은 짧게" },
  { key: "edit_scenes", label: "장면", placeholder: "예: 넓은 예배당 전경으로 시작하고 강단으로 들어가 주세요" },
  { key: "edit_length", label: "길이 느낌", placeholder: "예: 전체 1분 안팎, 컷은 너무 잘게 나누지 마세요" },
  { key: "edit_style", label: "편집 스타일", placeholder: "예: 느린 디졸브, 자막은 시네마틱, 배경음악은 작게" },
];
