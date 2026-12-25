/** 화면에서 유튜브 주소를 찾고 겹치는 주소를 지웁니다. 분석 로직은 서버에 있습니다. */

const YOUTUBE_RE =
  /(?:https?:\/\/)?(?:www\.|m\.|music\.)?(?:youtube\.com\/(?:watch\?[^\s<>"']+|playlist\?[^\s<>"']+|shorts\/[^\s<>"']+|embed\/[^\s<>"']+|live\/[^\s<>"']+)|youtu\.be\/[^\s<>"']+)/gi;

function normalize(raw: string): string | null {
  let text = raw.trim().replace(/[).,\]}>"']+$/g, "");
  if (!text) return null;
  if (!/^https?:\/\//i.test(text)) text = `https://${text}`;
  try {
    const url = new URL(text);
    const host = url.hostname.toLowerCase().replace(/^www\./, "").replace(/^m\./, "").replace(/^music\./, "");
    if (host === "youtu.be") {
      const id = url.pathname.split("/").filter(Boolean)[0];
      return id ? `https://www.youtube.com/watch?v=${id}` : null;
    }
    if (host !== "youtube.com") return null;
    if (url.pathname.startsWith("/watch")) {
      const v = url.searchParams.get("v");
      const list = url.searchParams.get("list");
      if (v && list) return `https://www.youtube.com/watch?v=${v}&list=${list}`;
      if (v) return `https://www.youtube.com/watch?v=${v}`;
      if (list) return `https://www.youtube.com/playlist?list=${list}`;
      return null;
    }
    if (url.pathname.startsWith("/playlist")) {
      const list = url.searchParams.get("list");
      return list ? `https://www.youtube.com/playlist?list=${list}` : null;
    }
    for (const prefix of ["/shorts/", "/embed/", "/live/"]) {
      if (url.pathname.startsWith(prefix)) {
        const id = url.pathname.slice(prefix.length).split("/")[0];
        if (id) return `https://www.youtube.com/watch?v=${id}`;
      }
    }
    return null;
  } catch {
    return null;
  }
}

export function extractYoutubeUrls(text: string): string[] {
  const found: string[] = [];
  const seen = new Set<string>();
  const matches = text.match(YOUTUBE_RE) || [];
  for (const match of matches) {
    const normalized = normalize(match);
    if (normalized && !seen.has(normalized)) {
      seen.add(normalized);
      found.push(normalized);
    }
  }
  for (const line of text.replace(/,/g, "\n").replace(/;/g, "\n").split(/\n/)) {
    const piece = line.trim().split(/\s+/)[0] || "";
    if (!/youtu/i.test(piece)) continue;
    const normalized = normalize(piece);
    if (normalized && !seen.has(normalized)) {
      seen.add(normalized);
      found.push(normalized);
    }
  }
  return found;
}

export const NO_YOUTUBE_ERROR =
  "넣은 내용에서 유튜브 주소를 찾지 못했습니다. 유튜브 영상이나 재생목록 주소를 넣어 주세요.";
