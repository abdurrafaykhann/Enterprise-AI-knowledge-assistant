import { useCallback, useEffect, useRef, useState } from "react";
import { agent, AgentEvent, AgentStatus, AgentTool, ApiError, Doc, library, PendingAction, ToolCallRow } from "../api";
import type { Session } from "../App";
import Frame from "../components/Frame";

const KIND: Record<AgentTool["kind"], { label: string; cls: string }> = {
  read: { label: "Reads documents", cls: "badge-supported" },
  write_internal: { label: "Saves inside Atlas", cls: "badge-partial" },
  consequential: { label: "Needs approval", cls: "badge-unverified" },
};
type Step = Extract<AgentEvent, { event: "step" }>;

export default function AgentPage({ session }: { session: Session }) {
  const admin = session.persona.role === "admin";
  const [status, setStatus] = useState<AgentStatus | null>(null);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [actions, setActions] = useState<PendingAction[]>([]);
  const [calls, setCalls] = useState<ToolCallRow[]>([]);
  const [reports, setReports] = useState<{ id: string; title: string }[]>([]);
  const [report, setReport] = useState<{ title: string; body_md: string } | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [final, setFinal] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [task, setTask] = useState("");
  const [running, setRunning] = useState(false);
  const abort = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    const [s, a, c, r] = await Promise.all([agent.status(), agent.actions(), agent.calls(), agent.reports()]);
    setStatus(s);
    setActions(a);
    setCalls(c);
    setReports(r);
  }, []);
  useEffect(() => {
    refresh().catch(() => undefined);
    library.documents().then(setDocs).catch(() => undefined);
  }, [refresh]);

  async function runPlanned() {
    if (!task.trim() || running) return;
    setRunning(true);
    setSteps([]);
    setFinal(null);
    setError(null);
    abort.current = new AbortController();
    try {
      for await (const ev of await agent.run(task, abort.current.signal)) {
        if (ev.event === "step") setSteps((p) => [...p, ev]);
        else if (ev.event === "final") setFinal(ev.text);
        else if (ev.event === "error") setError(ev.message);
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError") setError(e instanceof ApiError ? e.message : "The run failed.");
    } finally {
      setRunning(false);
      refresh().catch(() => undefined);
    }
  }

  if (!status) return <Frame session={session} title="Agent"><p className="muted pad">Loading…</p></Frame>;

  return (
    <Frame session={session} title="Agent">
      <div className="agent">
        <section className="panel">
          <h2>Safe by design</h2>
          <p className="muted">
            The agent can only use the tools listed here, acts with <strong>your</strong> document permissions, and logs every call. Anything that
            leaves Atlas waits for an administrator to approve it.
          </p>
          {!status.enabled && <p className="callout">The agent is switched off for this organization.{admin ? " Turn it on below." : " Ask an administrator to enable it."}</p>}
          {status.enabled && !status.planning_available && (
            <p className="callout">No AI model is connected, so the agent cannot plan multi-step tasks. You can still run individual tools below.</p>
          )}
          {admin && <AdminControls status={status} onSaved={refresh} />}
          <ul className="tools">
            {status.tools.map((t) => (
              <li key={t.name} className={t.enabled ? "" : "off"}>
                <code>{t.name}</code>
                <span className={`badge ${KIND[t.kind].cls}`}><i />{KIND[t.kind].label}</span>
                <small className="muted">{t.description}</small>
              </li>
            ))}
          </ul>
        </section>

        {status.enabled && (
          <section className="panel">
            <h2>Give the agent a task</h2>
            <form onSubmit={(e) => { e.preventDefault(); runPlanned(); }} className="taskform">
              <textarea
                rows={2}
                placeholder="e.g. Compare the 2024 and 2025 Harbor Parts contracts and list what changed"
                value={task}
                onChange={(e) => setTask(e.target.value)}
                disabled={!status.planning_available}
                aria-label="Agent task"
                maxLength={1500}
              />
              {running ? (
                <button type="button" className="stop" onClick={() => abort.current?.abort()}>Stop</button>
              ) : (
                <button className="primary" disabled={!status.planning_available || !task.trim()}>Run agent</button>
              )}
            </form>
            {steps.length > 0 && (
              <ol className="timeline" aria-label="Agent steps">
                {steps.map((s, i) => (
                  <li key={i} className={s.status}>
                    <code>{s.tool}</code> <small className="muted">{JSON.stringify(s.arguments).slice(0, 120)}</small>
                    <p>{s.summary}</p>
                  </li>
                ))}
              </ol>
            )}
            {running && <p className="status">Working…</p>}
            {final && <div className="final"><strong>Result</strong><p>{final}</p></div>}
            {error && <p className="callout danger">{error}</p>}
          </section>
        )}

        {status.enabled && (
          <section className="panel">
            <h2>Run a tool directly</h2>
            <ToolRunner tools={status.tools.filter((t) => t.enabled)} docs={docs} onDone={refresh} />
          </section>
        )}

        <section className="panel">
          <h2>Approvals</h2>
          {actions.length === 0 && <p className="muted">Nothing is waiting for approval.</p>}
          {actions.map((a) => (
            <div key={a.id} className="action">
              <div>
                <span className={`badge badge-${a.status === "pending" ? "partial" : a.status === "approved" ? "supported" : "not_found"}`}><i />{a.status}</span>
                <strong> {a.payload.subject}</strong>
                <p className="muted small">{a.payload.body}</p>
                {a.payload.result && (
                  <p className="small">{a.payload.result.executed ? "Delivered to the webhook." : `Not delivered: ${a.payload.result.reason ?? "delivery failed"}`}</p>
                )}
              </div>
              {a.status === "pending" && admin && (
                <div className="row-actions">
                  <button className="ghost" onClick={async () => { await agent.decide(a.id, false); refresh(); }}>Reject</button>
                  <button className="primary" onClick={async () => { await agent.decide(a.id, true); refresh(); }}>Approve</button>
                </div>
              )}
              {a.status === "pending" && !admin && <small className="muted">Waiting for an administrator.</small>}
            </div>
          ))}
        </section>

        <section className="panel">
          <h2>Reports</h2>
          {reports.length === 0 && <p className="muted">No reports yet. Run the “generate_report” tool to create one.</p>}
          <ul className="plain">
            {reports.map((r) => (
              <li key={r.id}><button className="link" onClick={async () => setReport(await agent.report(r.id))}>{r.title}</button></li>
            ))}
          </ul>
          {report && <article className="report"><pre>{report.body_md}</pre></article>}
        </section>

        <section className="panel">
          <h2>Tool activity log</h2>
          <div className="log">
            {calls.length === 0 && <p className="muted">No tool calls yet.</p>}
            {calls.slice(0, 25).map((c) => (
              <div key={c.id} className="logrow">
                <code>{c.tool}</code>
                <span className={`badge badge-${c.status === "ok" ? "supported" : c.status === "pending_approval" ? "partial" : "unverified"}`}><i />{c.status.replace("_", " ")}</span>
                <small className="muted">{c.summary}</small>
                <time className="muted small">{new Date(c.created_at).toLocaleTimeString()}</time>
              </div>
            ))}
          </div>
        </section>
      </div>
    </Frame>
  );
}

function AdminControls({ status, onSaved }: { status: AgentStatus; onSaved: () => void }) {
  const [enabled, setEnabled] = useState(status.enabled);
  const [tools, setTools] = useState<Set<string>>(new Set(status.tools.filter((t) => t.enabled).map((t) => t.name)));
  const [saved, setSaved] = useState(false);
  return (
    <fieldset className="admin">
      <legend>Administrator controls</legend>
      <label className="check"><input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} /> Enable the agent for this organization</label>
      <div className="checks">
        {status.tools.map((t) => (
          <label key={t.name} className="check">
            <input type="checkbox" checked={tools.has(t.name)} onChange={(e) => setTools((p) => { const n = new Set(p); e.target.checked ? n.add(t.name) : n.delete(t.name); return n; })} />
            {t.name}
          </label>
        ))}
      </div>
      {!status.webhook_configured && tools.has("send_external") && (
        <p className="muted small">No webhook is configured, so approved notifications will be recorded but not delivered.</p>
      )}
      <button className="ghost" onClick={async () => { await agent.configure(enabled, [...tools]); setSaved(true); onSaved(); setTimeout(() => setSaved(false), 2000); }}>
        {saved ? "Saved" : "Save"}
      </button>
    </fieldset>
  );
}

function ToolRunner({ tools, docs, onDone }: { tools: AgentTool[]; docs: Doc[]; onDone: () => void }) {
  const [name, setName] = useState(tools[0]?.name ?? "");
  const [vals, setVals] = useState<Record<string, string | string[]>>({});
  const [out, setOut] = useState<{ summary: string; data: Record<string, unknown> } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => setName((n) => (tools.find((t) => t.name === n) ? n : tools[0]?.name ?? "")), [tools]);
  const tool = tools.find((t) => t.name === name);
  if (!tool) return <p className="muted">No tools are enabled.</p>;

  const submit = async () => {
    setErr(null);
    setOut(null);
    const args: Record<string, unknown> = {};
    for (const [k, spec] of Object.entries(tool.schema)) {
      const v = vals[k];
      if (v === undefined || v === "" || (Array.isArray(v) && v.length === 0)) continue;
      if (spec.type === "integer") args[k] = Number(v);
      else if (spec.type === "array" && !k.includes("document") && !k.includes("collection")) args[k] = String(v).split(",").map((s) => s.trim()).filter(Boolean);
      else args[k] = v;
    }
    if (tool.kind === "consequential" && !window.confirm("This only PREPARES a notification. An administrator must still approve it. Continue?")) return;
    try {
      setOut(await agent.runTool(tool.name, args));
    } catch (e) {
      setErr(e instanceof ApiError ? e.message : "The tool failed.");
    }
    onDone();
  };

  return (
    <div className="runner">
      <label>Tool
        <select value={name} onChange={(e) => { setName(e.target.value); setVals({}); setOut(null); }}>
          {tools.map((t) => <option key={t.name} value={t.name}>{t.name}</option>)}
        </select>
      </label>
      {Object.entries(tool.schema).map(([k, spec]) => {
        const isDoc = k === "document_id" || k === "document_ids";
        return (
          <label key={k}>{spec.title ?? k}
            {isDoc ? (
              <select multiple={k === "document_ids"} size={k === "document_ids" ? 5 : 1}
                value={(vals[k] as string[] | string) ?? (k === "document_ids" ? [] : "")}
                onChange={(e) => setVals((p) => ({ ...p, [k]: k === "document_ids" ? [...e.target.selectedOptions].map((o) => o.value) : e.target.value }))}>
                {k === "document_id" && <option value="">Choose…</option>}
                {docs.filter((d) => d.latest?.status === "ready").map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </select>
            ) : (
              <input type={spec.type === "integer" ? "number" : "text"} value={(vals[k] as string) ?? ""}
                placeholder={spec.type === "array" ? "comma separated" : ""} onChange={(e) => setVals((p) => ({ ...p, [k]: e.target.value }))} />
            )}
          </label>
        );
      })}
      <button className="primary" onClick={submit}>Run</button>
      {err && <p className="callout danger">{err}</p>}
      {out && (
        <div className="result" aria-live="polite">
          <strong>{out.summary}</strong>
          <Result data={out.data} />
        </div>
      )}
    </div>
  );
}

function Result({ data }: { data: Record<string, unknown> }) {
  const text = (data.summary ?? data.comparison) as string | undefined;
  const results = data.results as { document: string; page: number | null; excerpt: string; similarity: number | null }[] | undefined;
  const fields = data.fields as Record<string, { value: unknown; verified_in_text: boolean }> | undefined;
  if (text) return <pre className="plainpre">{text}</pre>;
  if (results)
    return (
      <ul className="plain">
        {results.map((r, i) => <li key={i}><strong>{r.document}</strong>{r.page ? ` · p.${r.page}` : ""}<p className="muted small">{r.excerpt}</p></li>)}
        {results.length === 0 && <li className="muted">No passages found.</li>}
      </ul>
    );
  if (fields)
    return (
      <table className="kv">
        <tbody>
          {Object.entries(fields).map(([k, v]) => (
            <tr key={k}><th>{k}</th><td>{v.value === null ? <em className="muted">not stated</em> : String(v.value)}</td>
              <td>{v.value !== null && (v.verified_in_text ? <span className="badge badge-supported"><i />verified in text</span> : <span className="badge badge-unverified"><i />not found in text</span>)}</td></tr>
          ))}
        </tbody>
      </table>
    );
  return <pre className="plainpre">{JSON.stringify(data, null, 2)}</pre>;
}
