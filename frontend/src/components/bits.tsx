import { ReactNode } from "react";
import { Source, SupportLevel } from "../api";

export const SUPPORT: Record<SupportLevel, { label: string; hint: string }> = {
  supported: { label: "Supported by documents", hint: "Every claim cites a retrieved source." },
  partial: { label: "Partly supported", hint: "Some of the question is not covered by the documents." },
  not_found: { label: "Not found in documents", hint: "Nothing relevant was found in what you can access." },
  unverified: { label: "Not verified", hint: "The answer has no valid citation. Do not rely on it." },
};

export function SupportBadge({ level }: { level: SupportLevel }) {
  return (
    <span className={`badge badge-${level}`} title={SUPPORT[level].hint}>
      <i aria-hidden />
      {SUPPORT[level].label}
    </span>
  );
}

export function where(s: Pick<Source, "page_start" | "page_end" | "section">) {
  if (s.page_start != null)
    return s.page_end && s.page_end !== s.page_start
      ? `Pages ${s.page_start}–${s.page_end}`
      : `Page ${s.page_start}`;
  return s.section ?? "Document text";
}

export function relevance(sim: number | null) {
  if (sim == null) return null;
  const pct = Math.max(0, Math.min(100, Math.round(sim * 100)));
  const label = sim >= 0.7 ? "Strong match" : sim >= 0.55 ? "Good match" : "Weak match";
  return { pct, label };
}

export function RelevanceBar({ sim }: { sim: number | null }) {
  const r = relevance(sim);
  if (!r) return null;
  return (
    <div className="relevance" title={`Semantic similarity ${r.pct}%`}>
      <div className="bar">
        <div style={{ width: `${r.pct}%` }} />
      </div>
      <span>{r.label}</span>
    </div>
  );
}

const CITE = /\[(\d+(?:\s*,\s*\d+)*)\]/g;

/** Render answer text with clickable [n] citation chips. */
export function AnswerText({
  text,
  onCite,
  active,
}: {
  text: string;
  onCite: (id: number) => void;
  active?: number | null;
}) {
  const out: ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(CITE)) {
    out.push(text.slice(last, m.index));
    m[1].split(/\s*,\s*/).forEach((n, i) => {
      const id = Number(n);
      out.push(
        <button
          key={`${m.index}-${i}`}
          className={`cite ${active === id ? "active" : ""}`}
          onClick={() => onCite(id)}
          aria-label={`Open source ${id}`}
        >
          {id}
        </button>,
      );
    });
    last = (m.index ?? 0) + m[0].length;
  }
  out.push(text.slice(last));
  return <p className="answer-text">{out}</p>;
}
