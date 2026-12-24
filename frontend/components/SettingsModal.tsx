"use client";

import { NasPathSettings } from "@/components/NasPathSettings";
import { ServerSettings } from "@/components/ServerSettings";
import { YoutubeCookieSettings } from "@/components/YoutubeCookieSettings";

type Props = {
  open: boolean;
  onClose: () => void;
  onServerSaved: (url: string) => void;
  onNasSaved: () => void;
};

export function SettingsModal({ open, onClose, onServerSaved, onNasSaved }: Props) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex items-start justify-center bg-black/60 p-4 pt-16" onClick={onClose}>
      <div
        className="studio-card max-h-[80vh] w-full max-w-xl overflow-y-auto p-4"
        onClick={(event) => event.stopPropagation()}
      >
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-lg font-semibold">설정</h2>
          <button type="button" className="rounded-lg px-2 py-1 text-sm text-slate-300" onClick={onClose}>
            닫기
          </button>
        </div>
        <div className="flex flex-col gap-3">
          <ServerSettings onSaved={onServerSaved} />
          <NasPathSettings onSaved={onNasSaved} />
          <YoutubeCookieSettings />
        </div>
      </div>
    </div>
  );
}
