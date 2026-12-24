"use client";

import { useEffect } from "react";
import { extractYoutubeUrls } from "@/lib/urls";
import { isNativeApp } from "@/lib/api";

type Props = {
  onText: (text: string) => void;
};

export function NativeBridge({ onText }: Props) {
  useEffect(() => {
    if (!isNativeApp()) return;
    let removed = false;
    const handles: { remove: () => Promise<void> }[] = [];

    async function takeUrl(url: string) {
      if (!url) return;
      try {
        if (url.startsWith("file:") || url.includes("txt") || url.includes("csv")) {
          const res = await fetch(url);
          const text = await res.text();
          if (!removed) onText(text);
          return;
        }
        const decoded = decodeURIComponent(url.replace(/^smartclip:\/\//, ""));
        if (!removed) onText(decoded);
      } catch {
        const urls = extractYoutubeUrls(url);
        if (urls.length && !removed) onText(urls.join("\n"));
      }
    }

    (async () => {
      try {
        const { App } = await import("@capacitor/app");
        const launch = await App.getLaunchUrl();
        if (launch?.url) await takeUrl(launch.url);
        handles.push(await App.addListener("appUrlOpen", (event) => takeUrl(event.url)));
      } catch {
        /* 웹에서는 Capacitor 앱 플러그인이 없습니다. */
      }
    })();

    return () => {
      removed = true;
      handles.forEach((h) => h.remove());
    };
  }, [onText]);

  return null;
}
