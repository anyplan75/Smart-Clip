"use client";

type Props = {
  padBefore: number;
  padAfter: number;
  mismatch: string;
  onPadBefore: (n: number) => void;
  onPadAfter: (n: number) => void;
  onMismatch: (v: string) => void;
};

export function StudioSettings({ padBefore, padAfter, mismatch, onPadBefore, onPadAfter, onMismatch }: Props) {
  return (
    <section className="studio-card space-y-2 p-3">
      <h3 className="text-sm font-semibold">앞뒤 여유와 사진 비율</h3>
      <label className="flex items-center justify-between text-sm">
        앞 여유(초)
        <input className="w-20 rounded-lg border border-[var(--line)] bg-transparent px-2 py-1" type="number" min={0} max={15} value={padBefore} onChange={(e) => onPadBefore(Number(e.target.value) || 0)} />
      </label>
      <label className="flex items-center justify-between text-sm">
        뒤 여유(초)
        <input className="w-20 rounded-lg border border-[var(--line)] bg-transparent px-2 py-1" type="number" min={0} max={15} value={padAfter} onChange={(e) => onPadAfter(Number(e.target.value) || 0)} />
      </label>
      <label className="flex items-center justify-between text-sm">
        사진 비율이 다를 때
        <select className="rounded-lg border border-[var(--line)] bg-transparent px-2 py-1" value={mismatch} onChange={(e) => onMismatch(e.target.value)}>
          <option value="blur">배경 블러</option>
          <option value="split">분할</option>
        </select>
      </label>
    </section>
  );
}
