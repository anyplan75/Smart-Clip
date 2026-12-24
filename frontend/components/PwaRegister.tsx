"use client";

import { useEffect } from "react";

export function PwaRegister() {
  useEffect(() => {
    if (!("serviceWorker" in navigator)) return;
    if ((window as Window & { Capacitor?: { isNativePlatform?: () => boolean } }).Capacitor?.isNativePlatform?.()) return;
    navigator.serviceWorker.register("/sw.js").catch(() => {
      /* 홈 화면 추가가 안 되어도 앱은 그대로 씁니다. */
    });
  }, []);
  return null;
}
