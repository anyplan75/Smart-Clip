export type VideoSortMode = "list" | "date" | "name";

const DATE_RE = /(20\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일/;

export function videoDateKey(title: string | null | undefined): string | null {
  const match = String(title || "").match(DATE_RE);
  if (!match) return null;
  const year = match[1];
  const month = match[2].padStart(2, "0");
  const day = match[3].padStart(2, "0");
  return `${year}-${month}-${day}`;
}

export function sortVideos<T extends { title?: string | null }>(items: T[], mode: VideoSortMode): T[] {
  const copy = [...items];
  if (mode === "name") {
    copy.sort((a, b) => String(a.title || "").localeCompare(String(b.title || ""), "ko"));
    return copy;
  }
  if (mode === "date") {
    copy.sort((a, b) => {
      const da = videoDateKey(a.title);
      const db = videoDateKey(b.title);
      if (!da && !db) return String(a.title || "").localeCompare(String(b.title || ""), "ko");
      if (!da) return 1;
      if (!db) return -1;
      if (da !== db) return da < db ? -1 : 1;
      return String(a.title || "").localeCompare(String(b.title || ""), "ko");
    });
  }
  return copy;
}
