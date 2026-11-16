import { FormEvent, useCallback, useEffect, useState } from "react";
import { Navigate } from "react-router-dom";
import { admin, ApiError, Analytics, AuditEntry, HealthCheck, Member, OrgSettings } from "../api";
import type { Session } from "../App";
import Frame from "../components/Frame";
import { ChartCard, HBars, StackedBars, Stat } from "../components/charts";
import { OUTCOMES } from "./Home";

type Tab = "analytics" | "processing" | "people" | "limits" | "audit" | "health";
const TABS: [Tab, string][] = [
  ["analytics", "Analytics"], ["processing", "Processing"], ["people", "People"],
  ["limits", "Limits & retention"], ["audit", "Audit log"], ["health", "System health"],
];
const pct = (v: number | null) => (v == null ? "n/a" : `${Math.round(v * 100)}%`);
const ms = (v: number | null) => (v == null ? "n/a" : v >= 1000 ? `${(v / 1000).toFixed(1)} s` : `${v} ms`);

export default function Admin({ session }: { session: Session }) {
  const [tab, setTab] = useState<Tab>("analytics");
  if (session.persona.role !== "admin") return <Navigate to="/" replace />;
  return (
    <Frame session={session} title="Administration">
      <div className="dash">
        <div className="tabs admin-tabs" role="tablist">
          {TABS.map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
        {tab === "analytics" && <AnalyticsTab />}
        {tab === "processing" && <ProcessingTab />}
        {tab === "people" && <PeopleTab me={session.persona.id} />}
        {tab === "limits" && <LimitsTab />}
        {tab === "audit" && <AuditTab />}
        {tab === "health" && <HealthTab />}
      </div>
    </Frame>
  );
}

function AnalyticsTab() {
  const [days, setDays] = useState(14);
  const [a, setA] = useState<Analytics | null>(null);
  useEffect(() => { admin.analytics(days).then(setA).catch(() => undefined); }, [days]);
  if (!a) return <p className="muted pad">Loading…</p>;
  const daily: { day: string; [k: string]: number | string }[] = a.daily.map((d) => ({ day: String(d.day), ...Object.fromEntries(OUTCOMES.map((s) => [s.key, Number(d[s.metric] ?? 0)])) }));
  const FB = [
    { key: "up", label: "Helpful", color: "var(--s1)" },
    { key: "down", label: "Not helpful", color: "var(--s2)" },
  ];
  return (
    <>
      <div className="range" role="group" aria-label="Time range">
        {[7, 14, 30, 90].map((d) => <button key={d} aria-pressed={days === d} onClick={() => setDays(d)}>{d} days</button>)}
      </div>
      <div className="stats">
        <Stat label="Questions" value={a.totals.question} hint={`${a.totals.search} searches`} />
        <Stat label="Success rate" value={pct(a.rates.success_rate)} hint="answered with a citation or an honest “not found”" />
        <Stat label="Not found" value={pct(a.rates.abstain_rate)} hint="of answered questions" />
        <Stat label="Failures" value={pct(a.rates.failure_rate)} hint={`${a.rates.failed} failed`} />
        <Stat label="Median response" value={ms(a.latency_ms.p50)} hint={`95th percentile ${ms(a.latency_ms.p95)}`} />
        <Stat label="Helpful votes" value={pct(a.feedback.helpful_rate)} hint={`${a.feedback.up} up · ${a.feedback.down} down`} />
      </div>
      <ChartCard title="Questions by outcome" subtitle={`Last ${days} days`} legend={OUTCOMES}
        table={{ head: ["Day", ...OUTCOMES.map((s) => s.label)], rows: daily.map((d) => [d.day, ...OUTCOMES.map((s) => Number(d[s.key]))]) }}>
        <StackedBars data={daily} series={OUTCOMES} label="Questions per day by outcome" />
      </ChartCard>
      <div className="two">
        <ChartCard title="Answer feedback" subtitle="Votes per day" legend={FB}
          table={{ head: ["Day", "Helpful", "Not helpful"], rows: a.feedback.daily.map((d) => [d.day, d.up, d.down]) }}>
          <StackedBars data={a.feedback.daily} series={FB} label="Feedback votes per day" height={160} />
        </ChartCard>
        <ChartCard title="Most cited documents" subtitle="Citations in answers"
          table={{ head: ["Document", "Citations"], rows: a.top_cited_documents.map((d) => [d.document, d.citations]) }}>
          <HBars items={a.top_cited_documents.map((d) => ({ label: d.document, value: d.citations }))} color="var(--s1)" />
        </ChartCard>
      </div>
      <div className="two">
        <section className="viz">
          <header><div><h3>Feedback by answer type</h3><p>Where answers help or miss</p></div></header>
          <div className="viz-table">
            <table>
              <thead><tr><th>Answer type</th><th>Helpful</th><th>Not helpful</th></tr></thead>
              <tbody>
                {a.feedback.by_support_level.length === 0 && <tr><td colSpan={3} className="muted">No feedback yet.</td></tr>}
                {a.feedback.by_support_level.map((r) => <tr key={r.support_level}><td>{r.support_level}</td><td>{r.up}</td><td>{r.down}</td></tr>)}
              </tbody>
            </table>
          </div>
        </section>
        <section className="viz">
          <header><div><h3>Recent negative feedback</h3><p>Reasons users gave</p></div></header>
          <ul className="plain" style={{ marginTop: 10 }}>
            {a.feedback.recent_negative.length === 0 && <li className="muted">None in this period.</li>}
            {a.feedback.recent_negative.map((n) => (
              <li key={n.message_id}>{n.reason || <em className="muted">no reason given</em>}<br /><small className="muted">{n.support_level} · {new Date(n.created_at).toLocaleDateString()}</small></li>
            ))}
          </ul>
        </section>
      </div>
      <div className="two">
        <section className="viz">
          <header><div><h3>AI usage</h3><p>Which model answered</p></div></header>
          <HBars items={Object.entries(a.models).map(([label, value]) => ({ label, value }))} color="var(--s1)" />
          <p className="muted small">Token counts are not tracked. “No model call” means retrieval found nothing relevant, so no AI call was made.</p>
        </section>
        <section className="viz">
          <header><div><h3>Agent activity</h3><p>Tool calls in this period</p></div></header>
          <HBars items={Object.entries(a.agent.tool_usage).map(([label, value]) => ({ label, value }))} color="var(--s1)" />
        </section>
      </div>
    </>
  );
}

function ProcessingTab() {
  const [p, setP] = useState<Awaited<ReturnType<typeof admin.processing>> | null>(null);
  const [a, setA] = useState<Analytics | null>(null);
  useEffect(() => { admin.processing().then(setP); admin.analytics(30).then(setA); }, []);
  if (!p) return <p className="muted pad">Loading…</p>;
  return (
    <>
      <div className="stats">
        <Stat label="Indexed (30 days)" value={a?.indexing.jobs_succeeded ?? "…"} hint={a?.indexing.avg_seconds != null ? `${a.indexing.avg_seconds}s average` : undefined} />
        {Object.entries(p.queue).map(([k, v]) => <Stat key={k} label={`Jobs ${k}`} value={v} />)}
      </div>
      <ChartCard title="Failures by cause" table={{ head: ["Cause", "Documents"], rows: Object.entries(a?.indexing.failures_by_code ?? {}) }}>
        <HBars items={Object.entries(a?.indexing.failures_by_code ?? {}).map(([label, value]) => ({ label, value }))} color="var(--st-critical)" />
      </ChartCard>
      <section className="viz">
        <header><div><h3>Documents that failed processing</h3><p>Not searchable until fixed. Re-index from the Library.</p></div></header>
        {p.failed_documents.length === 0 && <p className="muted pad">No failures.</p>}
        {p.failed_documents.map((d) => (
          <div key={`${d.document_id}-${d.version}`} className="auditrow">
            <strong>{d.name} <small>v{d.version}</small></strong>
            <span>{d.error_message}</span>
            <code>{d.error_code}</code>
          </div>
        ))}
      </section>
    </>
  );
}

function PeopleTab({ me }: { me: string }) {
  const [members, setMembers] = useState<Member[]>([]);
  const [err, setErr] = useState("");
  const [form, setForm] = useState({ email: "", name: "", role: "employee", password: "" });
  const load = useCallback(() => admin.members().then(setMembers), []);
  useEffect(() => { load(); }, [load]);
  const guard = async (fn: () => Promise<unknown>) => {
    setErr("");
    try { await fn(); await load(); } catch (e) { setErr(e instanceof ApiError ? e.message : "Something went wrong."); }
  };
  async function add(e: FormEvent) {
    e.preventDefault();
    await guard(async () => { await admin.addMember(form); setForm({ email: "", name: "", role: "employee", password: "" }); });
  }
  return (
    <>
      <section className="viz">
        <header><div><h3>Members</h3><p>Administrators can read everything; employees only what is shared with them.</p></div></header>
        {err && <p className="callout danger" role="alert">{err}</p>}
        {members.map((m) => (
          <div key={m.id} className="mrow">
            <div><strong>{m.name}</strong> {m.id === me && <small>(you)</small>}<small>{m.email}</small></div>
            <select aria-label={`Role of ${m.name}`} value={m.role} onChange={(e) => guard(() => admin.setRole(m.id, e.target.value))}>
              <option value="employee">Employee</option>
              <option value="admin">Administrator</option>
            </select>
            <button className="ghost danger small" onClick={() => window.confirm(`Remove ${m.name}? Their sessions end immediately.`) && guard(() => admin.removeMember(m.id))}>Remove</button>
          </div>
        ))}
      </section>
      <section className="viz">
        <header><div><h3>Add a member</h3><p>They sign in with the password you set. Ask them to change it.</p></div></header>
        <form className="formgrid" onSubmit={add} style={{ marginTop: 12 }}>
          <label>Name<input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></label>
          <label>Email<input type="email" required value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></label>
          <label>Role<select value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="employee">Employee</option><option value="admin">Administrator</option></select></label>
          <label>Initial password (10+ characters)<input type="password" minLength={10} required value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></label>
          <button className="primary">Add member</button>
        </form>
      </section>
    </>
  );
}

function LimitsTab() {
  const [s, setS] = useState<OrgSettings | null>(null);
  const [msg, setMsg] = useState("");
  useEffect(() => { admin.settings().then(setS); }, []);
  if (!s) return <p className="muted pad">Loading…</p>;
  async function save(e: FormEvent) {
    e.preventDefault();
    try {
      setS(await admin.saveSettings({ retention_days: s!.retention_days, daily_question_limit: s!.daily_question_limit, max_storage_mb: s!.max_storage_mb }));
      setMsg("Saved.");
    } catch (x) { setMsg(x instanceof ApiError ? x.message : "Could not save."); }
  }
  return (
    <section className="viz">
      <header><div><h3>Limits and retention</h3><p>Storage in use: {s.storage_used_mb} MB</p></div></header>
      <form className="formgrid" onSubmit={save} style={{ marginTop: 12 }}>
        <label>Questions per day (whole organization)<input type="number" min={1} value={s.daily_question_limit} onChange={(e) => setS({ ...s, daily_question_limit: +e.target.value })} /></label>
        <label>Storage limit (MB)<input type="number" min={1} value={s.max_storage_mb} onChange={(e) => setS({ ...s, max_storage_mb: +e.target.value })} /></label>
        <label>Delete conversations older than (days). Leave empty to keep them.
          <input type="number" min={1} max={3650} value={s.retention_days ?? ""} onChange={(e) => setS({ ...s, retention_days: e.target.value ? +e.target.value : null })} />
        </label>
        <p className="muted small">Documents are never deleted automatically. Deleting a document removes its file, index and vectors permanently; the audit entry stays.</p>
        <div className="row-actions" style={{ justifyContent: "flex-start" }}>
          <button className="primary">Save</button>
          <button type="button" className="ghost" disabled={s.retention_days == null} onClick={async () => {
            if (window.confirm("Permanently delete conversations older than the retention period now?")) setMsg(`${(await admin.runRetention()).conversations_deleted} conversation(s) deleted.`);
          }}>Run retention now</button>
        </div>
        {msg && <p className="callout okc" role="status">{msg}</p>}
      </form>
    </section>
  );
}

function AuditTab() {
  const [rows, setRows] = useState<AuditEntry[]>([]);
  const [filter, setFilter] = useState("");
  useEffect(() => { admin.audit(filter || undefined).then(setRows); }, [filter]);
  return (
    <section className="viz">
      <header>
        <div><h3>Audit log</h3><p>Who did what, and when. Records metadata only, never document text.</p></div>
        <select aria-label="Filter by action" value={filter} onChange={(e) => setFilter(e.target.value)} className="ghost small">
          <option value="">All actions</option>
          {["auth", "document", "collection", "chat", "agent", "action", "member", "settings", "retention"].map((a) => <option key={a} value={a}>{a}…</option>)}
        </select>
      </header>
      {rows.length === 0 && <p className="muted pad">No entries.</p>}
      {rows.map((r) => (
        <div key={r.id} className="auditrow">
          <time className="muted">{new Date(r.created_at).toLocaleString()}</time>
          <span><code>{r.action}</code> <small>{r.actor_name ?? "system"}{r.ip ? ` · ${r.ip}` : ""}</small></span>
          <small>{Object.keys(r.meta).length ? JSON.stringify(r.meta).slice(0, 70) : ""}</small>
        </div>
      ))}
    </section>
  );
}

function HealthTab() {
  const [h, setH] = useState<{ checks: HealthCheck[]; overall: string } | null>(null);
  useEffect(() => { admin.health().then(setH); }, []);
  if (!h) return <p className="muted pad">Checking…</p>;
  const label = { ok: "Healthy", warn: "Attention", down: "Down" } as const;
  const glyph = { ok: "✓", warn: "!", down: "✕" } as const;
  const badge = { ok: "supported", warn: "partial", down: "unverified" } as const;
  return (
    <>
      <p className={`callout ${h.overall === "ok" ? "okc" : h.overall === "down" ? "danger" : ""}`}>Overall: {label[h.overall as keyof typeof label]}</p>
      <div className="healthgrid">
        {h.checks.map((c) => (
          <div key={c.name} className="hcard">
            <header><strong>{c.name}</strong><span className={`badge badge-${badge[c.status]}`}><i />{glyph[c.status]} {label[c.status]}</span></header>
            <small>{c.detail}</small>
          </div>
        ))}
      </div>
    </>
  );
}
