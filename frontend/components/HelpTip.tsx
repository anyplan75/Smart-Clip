"use client";

import { useState } from "react";

export function HelpTip({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-flex">
      <button
        type="button"
        className="ml-1 inline-flex h-5 w-5 items-center justify-center rounded-full border border-[var(--line)] text-xs text-slate-300"
        aria-label="도움말"
        onClick={() => setOpen((value) => !value)}
      >
        ?
      </button>
      {open ? (
        <span className="absolute left-0 top-6 z-20 w-64 rounded-lg border border-[var(--line)] bg-[#0b0f17] p-2 text-xs text-slate-200 shadow-lg">
          {text}
        </span>
      ) : null}
    </span>
  );
}
