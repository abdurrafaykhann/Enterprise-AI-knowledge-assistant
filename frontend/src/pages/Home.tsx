import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { admin, Analytics, Overview } from "../api";
import type { Session } from "../App";
import Frame from "../components/Frame";
import { ChartCard, Meter, SegmentBar, Series, StackedBars, Stat } from "../components/charts";

export const OUTCOMES: (Series & { metric: string })[] = [
  { key: "supported", metric: "question_supported", label: "Supported", color: "var(--st-good)", glyph: "✓" },
  { key: "partial", metric: "question_partial", label: "Partly supported", color: "var(--st-warn)", glyph: "◐" },
  { key: "not_found", metric: "question_not_found", label: "Not found", color: "var(--st-none)", glyph: "–" },
  { key: "unverified", metric: "question_unverified", label: "Not verified", color: "var(--st-serious)", glyph: "!" },
  { key: "failed", metric: "question_failed", label: "Failed", color: "var(--st-critical)", glyph: "✕" },
];
export const PROCESSING: Series[] = [
  { key: "ready", label: "Searchable", color: "var(--st-good)", glyph: "✓" },
  { key: "processing", label: "Indexing", color: "var(--s1)" },
  { key: "queued", label: "Queued", color: "var(--st-none)", glyph: "…" },
  { key: "failed", label: "Failed", color: "var(--st-critical)", glyph: "✕" },
];

export default function Home({ session }: { session: Session }) {
  const admin_ = session.persona.role === "admin";
  const [o, setO] = useState<Overview | null>(null);
  const [a, setA] = useState<Analytics | null>(null);
  useEffect(() => {
    admin.overview().then(setO).catch(() => undefined);
    if (admin_) admin.analytics(14).then(setA).catch(() => undefined);
  }, [admin_]);

  if (!o) return <Frame session={session} title="Command center"><p className="muted pad">Loading…</p></Frame>;
  const daily: { day: string; [k: string]: number | string }[] = (a?.daily ?? []).map((d) => ({
    day: String(d.day),
    ...Object.fromEntries(OUTCOMES.map((s) => [s.key, Number(d[s.metric] ?? 0)])),
  }));

  return (
    <Frame session={session} title="Command center">
      <div className="dash">
        <div className="stats">
          <Stat label="Documents you can search" value={o.documents_available} />
          {admin_ ? (
            <>
              <Stat label="Questions today" value={o.questions_today} hint={`limit ${o.question_limit}/day`} />
              <Stat label="Searches today" value={o.searches_today ?? 0} />
              <Stat label="Passages indexed" value={(o.chunks ?? 0).toLocaleString()} />
              <Stat label="Waiting for approval" value={o.pending_approvals ?? 0} hint={o.pending_approvals ? "see Agent" : "nothing pending"} />
            </>
          ) : (
            <Stat label="Your questions today" value={o.questions_today} />
          )}
        </div>

        {admin_ && o.processing && (
          <div className="two">
            <ChartCard
              title="Knowledge processing"
              subtitle="Latest version of every document"
              table={{ head: ["State", "Documents"], rows: PROCESSING.map((p) => [p.label, o.processing![p.key] ?? 0]) }}
              legend={PROCESSING}
            >
              <SegmentBar segments={PROCESSING.map((p) => ({ ...p, value: o.processing![p.key] ?? 0 }))} />
              {(o.processing.failed ?? 0) > 0 && (
                <p className="callout danger">{o.processing.failed} document(s) failed. <Link to="/admin">Review errors</Link></p>
              )}
            </ChartCard>
            <section className="viz">
              <header><div><h3>Capacity</h3><p>Usage against this organization’s limits</p></div></header>
              <div style={{ display: "grid", gap: 16, marginTop: 14 }}>
                <Meter label="Questions today" used={o.questions_today} limit={o.question_limit ?? 0} unit="" />
                <Meter label="Storage" used={o.storage_used_mb ?? 0} limit={o.storage_limit_mb ?? 0} unit=" MB" />
              </div>
            </section>
          </div>
        )}

        {admin_ && a && (
          <ChartCard
            title="Questions and how they were answered"
            subtitle="Last 14 days"
            legend={OUTCOMES}
            table={{ head: ["Day", ...OUTCOMES.map((s) => s.label)], rows: daily.map((d) => [d.day, ...OUTCOMES.map((s) => Number(d[s.key]))]) }}
          >
            <StackedBars data={daily} series={OUTCOMES} label="Questions per day by outcome" />
          </ChartCard>
        )}

        <section className="viz">
          <header>
            <div><h3>Your recent conversations</h3><p>Only you can see these</p></div>
            <Link className="ghost small" to="/ask" style={{ textDecoration: "none", padding: "3px 10px", border: "1px solid var(--line)", borderRadius: 9 }}>Ask a question</Link>
          </header>
          <ul className="plain" style={{ marginTop: 12 }}>
            {o.recent_conversations.length === 0 && <li className="muted">No conversations yet.</li>}
            {o.recent_conversations.map((c) => (
              <li key={c.id}>
                <Link to={`/ask/${c.id}`}>{c.title}</Link>{" "}
                <small className="muted">{new Date(c.updated_at).toLocaleString()}</small>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </Frame>
  );
}
