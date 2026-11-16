import { DragEvent, useCallback, useEffect, useRef, useState } from "react";
import { ApiError, Collection, Doc, library, VersionInfo } from "../api";
import type { Session } from "../App";
import AccessDialog from "../components/AccessDialog";
import Frame from "../components/Frame";

const ERRORS: Record<string, string> = {
  corrupt_file: "The file looks damaged and could not be read.",
  encrypted_file: "The PDF is password-protected. Remove the password and upload it again.",
  no_text: "No text could be extracted. This is probably a scan or an image-only file (OCR is not supported).",
  internal_error: "Processing failed unexpectedly. Try Re-index.",
  unsupported_type: "This file type is not supported.",
};

const kb = (n: number) => (n > 1024 * 1024 ? `${(n / 1024 / 1024).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const typeLabel = (m: string) => ({ "application/pdf": "PDF", "text/plain": "TXT", "text/markdown": "MD", "text/csv": "CSV" }[m] ?? "DOCX");

function Status({ v }: { v: VersionInfo }) {
  if (v.status === "ready") return <span className="badge badge-supported"><i />Searchable</span>;
  if (v.status === "failed") return <span className="badge badge-unverified"><i />Failed</span>;
  const pct = Math.round((v.progress ?? 0) * 100);
  return (
    <span className="progress" title={`${v.status} ${pct}%`}>
      <span className="bar"><span style={{ width: `${Math.max(pct, 6)}%` }} /></span>
      {v.status === "queued" ? "Queued" : `Indexing ${pct}%`}
    </span>
  );
}

export default function Library({ session }: { session: Session }) {
  const admin = session.persona.role === "admin";
  const [cols, setCols] = useState<Collection[]>([]);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [colId, setColId] = useState<string | "all">("all");
  const [open, setOpen] = useState<string | null>(null);
  const [detail, setDetail] = useState<Doc | null>(null);
  const [notes, setNotes] = useState<{ kind: "ok" | "warn" | "err"; text: string }[]>([]);
  const [newCol, setNewCol] = useState(false);
  const [share, setShare] = useState<{ kind: "collections" | "documents"; id: string; title: string } | null>(null);
  const [drag, setDrag] = useState(false);
  const [filter, setFilter] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    const [c, d] = await Promise.all([library.collections(), library.documents(colId === "all" ? undefined : colId)]);
    setCols(c);
    setDocs(d);
  }, [colId]);
  useEffect(() => {
    load().catch(() => undefined);
  }, [load]);

  // poll while anything is still being processed
  const busy = docs.some((d) => d.latest && (d.latest.status === "queued" || d.latest.status === "processing"));
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(() => load().catch(() => undefined), 1500);
    return () => clearInterval(t);
  }, [busy, load]);
  useEffect(() => {
    if (!open) return setDetail(null);
    library.document(open).then(setDetail).catch(() => setDetail(null));
  }, [open, docs]);

  const note = (kind: "ok" | "warn" | "err", text: string) => setNotes((n) => [{ kind, text }, ...n].slice(0, 5));

  async function upload(files: FileList | File[]) {
    const target = colId === "all" ? cols[0]?.id : colId;
    if (!target) return note("err", "Create a collection first.");
    for (const f of Array.from(files)) {
      try {
        const r = await library.upload(f, target, "");
        if (r.outcome === "duplicate") note("warn", `${f.name} is already in the library (identical content), so it was not added again.`);
        else if (r.outcome === "new_version") note("ok", `${f.name} was added as a new version.`);
        else note("ok", `${f.name} uploaded. Indexing…`);
      } catch (e) {
        note("err", `${f.name}: ${e instanceof ApiError ? e.message : "upload failed"}`);
      }
    }
    load();
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDrag(false);
    if (admin) upload(e.dataTransfer.files);
  };

  const visible = docs.filter((d) => !filter || d.name.toLowerCase().includes(filter.toLowerCase()) || d.tags.some((t) => t.toLowerCase().includes(filter.toLowerCase())));
  const failed = docs.filter((d) => d.latest?.status === "failed");
  const colName = (id: string) => cols.find((c) => c.id === id)?.name ?? "";

  return (
    <Frame session={session} title="Knowledge base">
      <div className="lib">
        <aside className="lib-cols" aria-label="Collections">
          <button className={colId === "all" ? "on" : ""} onClick={() => setColId("all")}>
            All documents
          </button>
          {cols.map((c) => (
            <button key={c.id} className={colId === c.id ? "on" : ""} onClick={() => setColId(c.id)}>
              {c.name}
              <small>{c.document_count ?? ""}</small>
            </button>
          ))}
          {admin && colId !== "all" && (
            <button className="ghost add" onClick={() => setShare({ kind: "collections", id: colId, title: colName(colId) })}>
              Share “{colName(colId)}”
            </button>
          )}
          {admin && (
            <button className="ghost add" onClick={() => setNewCol(true)}>
              + New collection
            </button>
          )}
        </aside>

        <section className="lib-main">
          {admin && (
            <div
              className={`drop ${drag ? "over" : ""}`}
              onDragOver={(e) => {
                e.preventDefault();
                setDrag(true);
              }}
              onDragLeave={() => setDrag(false)}
              onDrop={onDrop}
            >
              <p>
                <strong>Drop files here</strong> or{" "}
                <button className="link" onClick={() => fileInput.current?.click()}>
                  choose files
                </button>
              </p>
              <small className="muted">
                PDF, DOCX, TXT, MD or CSV, up to 25 MB. Adding to: {colId === "all" ? cols[0]?.name ?? "—" : colName(colId)}
              </small>
              <input ref={fileInput} type="file" multiple hidden accept=".pdf,.docx,.txt,.md,.markdown,.csv" onChange={(e) => e.target.files && upload(e.target.files)} />
            </div>
          )}
          {!admin && <p className="callout">You can browse and search documents you have been given access to. Administrators manage uploads.</p>}

          {notes.map((n, i) => (
            <p key={i} className={`callout ${n.kind === "err" ? "danger" : n.kind === "ok" ? "okc" : ""}`} role="status">
              {n.text}
            </p>
          ))}
          {failed.length > 0 && (
            <p className="callout danger">
              {failed.length} document{failed.length > 1 ? "s" : ""} failed processing and {failed.length > 1 ? "are" : "is"} not searchable. Open a row for details.
            </p>
          )}

          <div className="lib-tools">
            <input className="search" type="search" placeholder="Filter by name or tag" aria-label="Filter documents" value={filter} onChange={(e) => setFilter(e.target.value)} />
          </div>

          <div className="table" role="table" aria-label="Documents">
            {visible.length === 0 && <p className="muted pad">{docs.length ? "No documents match the filter." : "No documents yet."}</p>}
            {visible.map((d) => {
              const v = d.latest;
              return (
                <div key={d.id} className={`row ${open === d.id ? "open" : ""}`} role="row">
                  <button className="row-main" onClick={() => setOpen(open === d.id ? null : d.id)} aria-expanded={open === d.id}>
                    <span className="name">
                      <strong>{d.name}</strong>
                      <small className="muted">
                        {colName(d.collection_id)} · {v ? `${typeLabel(v.mime_type)} · ${kb(v.size_bytes)}` : ""}
                        {v?.page_count ? ` · ${v.page_count} pp` : ""}
                      </small>
                    </span>
                    <span className="tags">{d.tags.map((t) => <i key={t}>{t}</i>)}</span>
                    {v && <Status v={v} />}
                  </button>
                  {open === d.id && (
                    <div className="row-detail">
                      {v?.status === "failed" && <p className="callout danger"><strong>{v.error_code}</strong>: {ERRORS[v.error_code ?? ""] ?? v.error_message}</p>}
                      {v && v.injection_flags > 0 && (
                        <p className="callout">
                          {v.injection_flags} passage{v.injection_flags > 1 ? "s" : ""} look like instructions to an AI. They stay searchable but are withheld from AI answers.
                        </p>
                      )}
                      <dl className="facts">
                        <div><dt>Chunks indexed</dt><dd>{v?.chunk_count ?? 0}</dd></div>
                        <div><dt>Chunking</dt><dd>{v?.chunking_config.strategy} · {v?.chunking_config.size} chars · {v?.chunking_config.overlap} overlap</dd></div>
                        <div><dt>Embedding model</dt><dd>{v?.embedding_model ?? "n/a"}</dd></div>
                      </dl>
                      <h4>Versions</h4>
                      <ul className="versions">
                        {(detail?.id === d.id ? detail.versions : [])?.map((ver) => (
                          <li key={ver.id}>
                            <span>v{ver.version}</span>
                            <span>{new Date(ver.created_at).toLocaleString()}</span>
                            <Status v={ver} />
                          </li>
                        ))}
                      </ul>
                      {admin && (
                        <div className="row-actions">
                          <button className="ghost" onClick={async () => { await library.reindex(d.id); note("ok", `Re-indexing ${d.name}…`); load(); }}>Re-index</button>
                          <button className="ghost" onClick={() => setShare({ kind: "documents", id: d.id, title: d.name })}>Sharing</button>
                          <button className="ghost" onClick={async () => {
                            const t = window.prompt("Tags (comma separated)", d.tags.join(", "));
                            if (t !== null) { await library.setTags(d.id, t.split(",")); load(); }
                          }}>Edit tags</button>
                          <button className="ghost danger" onClick={async () => {
                            if (window.confirm(`Permanently delete "${d.name}", its versions and its search index? This cannot be undone.`)) {
                              await library.remove(d.id); setOpen(null); note("ok", `${d.name} deleted.`); load();
                            }
                          }}>Delete</button>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      </div>

      {share && <AccessDialog {...share} onClose={() => { setShare(null); load(); }} />}
      {newCol && <NewCollection onClose={() => setNewCol(false)} onCreated={(c) => { setNewCol(false); setColId(c.id); load(); }} />}
    </Frame>
  );
}

function NewCollection({ onClose, onCreated }: { onClose: () => void; onCreated: (c: Collection) => void }) {
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [strategy, setStrategy] = useState("recursive");
  const [size, setSize] = useState(800);
  const [overlap, setOverlap] = useState(120);
  const [err, setErr] = useState("");
  return (
    <div className="modal" role="dialog" aria-modal="true" aria-label="New collection">
      <form
        onSubmit={async (e) => {
          e.preventDefault();
          try {
            onCreated(await library.createCollection({ name, description: desc, chunk_strategy: strategy, chunk_size: size, chunk_overlap: overlap }));
          } catch (x) {
            setErr(x instanceof ApiError ? x.message : "Could not create the collection.");
          }
        }}
      >
        <h2>New collection</h2>
        <label>Name<input required value={name} onChange={(e) => setName(e.target.value)} maxLength={200} /></label>
        <label>Description<input value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={2000} /></label>
        <fieldset>
          <legend>Chunking for documents in this collection</legend>
          <label>Strategy
            <select value={strategy} onChange={(e) => setStrategy(e.target.value)}>
              <option value="recursive">Recursive (paragraphs, sentences)</option>
              <option value="fixed">Fixed windows</option>
            </select>
          </label>
          <label>Size (characters)<input type="number" min={100} max={8000} value={size} onChange={(e) => setSize(+e.target.value)} /></label>
          <label>Overlap<input type="number" min={0} value={overlap} onChange={(e) => setOverlap(+e.target.value)} /></label>
        </fieldset>
        {err && <p className="callout danger">{err}</p>}
        <div className="row-actions">
          <button type="button" className="ghost" onClick={onClose}>Cancel</button>
          <button className="primary" type="submit">Create</button>
        </div>
      </form>
    </div>
  );
}
