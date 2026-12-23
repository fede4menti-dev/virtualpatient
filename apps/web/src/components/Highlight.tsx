import type { ReactNode } from "react";

/**
 * Marks every case-insensitive match of `query` inside `text` (P9 highlights stick out).
 * The match is wrapped in <mark>, so it is announced and visible without relying on colour
 * alone (the mark style adds a background and keeps the text colour high contrast).
 */
export function Highlight({ text, query }: { text: string; query: string }) {
  const q = query.trim();
  if (!q) return <>{text}</>;
  const lower = text.toLowerCase();
  const needle = q.toLowerCase();
  const out: ReactNode[] = [];
  let from = 0;
  for (
    let at = lower.indexOf(needle);
    at !== -1;
    at = lower.indexOf(needle, from)
  ) {
    if (at > from) out.push(text.slice(from, at));
    out.push(<mark key={at}>{text.slice(at, at + q.length)}</mark>);
    from = at + q.length;
  }
  if (from < text.length) out.push(text.slice(from));
  return <>{out}</>;
}
