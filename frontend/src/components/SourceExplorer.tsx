import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { api, Source } from "../api";
const PdfPreview = lazy(() => import("./PdfPreview"));
import { RelevanceBar, where } from "./bits";

type Tab = "excerpt" | "document";

export default function SourceExplorer({
  sources,
  selectedId,
  onSelect,
  onClose,
}: {
  sources: Source[];
  selectedId: number;
  onSelect: (id: number) => void;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>("excerpt");
  const current = sources.find((s) => s.id === selectedId) ?? sources[0];
  useEffect(() => {
    setTab("excerpt");
  }, [selectedId]);
  if (!current) return null;

  return (
    <aside className="explorer" aria-label="Source explorer">
      <header>
        <div>
          <span className="eyebrow">Source {current.id} of {sources.length}</span>
          <h2>{current.document_name}</h2>
          <p className="muted small">
            {where(current)} · version {current.version}
          </p>
        </div>
        <button className="icon" onClick={onClose} aria-label="Close source explorer">
          ×
        </button>
      </header>

      <div className="chips" role="tablist" aria-label="Sources">
        {sources.map((s) => (
          <button
            key={s.id}
            role="tab"
            aria-selected={s.id === current.id}
            className={`chip ${s.id === current.id ? "on" : ""} ${s.cited ? "cited" : ""}`}
            onClick={() => onSelect(s.id)}
            title={s.document_name}
          >
            {s.id}
            {s.cited && <i aria-label="cited" />}
          </button>
        ))}
      </div>

      <div className="tabs" role="tablist">
        {(["excerpt", "document"] as Tab[]).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>
            {t === "excerpt" ? "Evidence" : "Document preview"}
          </button>
        ))}
      </div>

      {tab === "excerpt" ? (
        <div className="explorer-body">
          <blockquote className="excerpt">{current.excerpt}</blockquote>
          <dl className="facts">
            <div>
              <dt>Semantic similarity</dt>
              <dd>{current.similarity == null ? "n/a" : current.similarity.toFixed(3)}</dd>
            </div>
            <div>
              <dt>Keyword match</dt>
              <dd>{current.keyword_rank ? `yes (rank score ${current.keyword_rank.toFixed(2)})` : "no"}</dd>
            </div>
            <div>
              <dt>Fused rank score</dt>
              <dd>{current.rrf_score.toFixed(4)}</dd>
            </div>
            <div>
              <dt>Cited in answer</dt>
              <dd>{current.cited ? "yes" : "no, shown to the model only"}</dd>
            </div>
          </dl>
          <RelevanceBar sim={current.similarity} />
        </div>
      ) : (
        <DocumentPreview source={current} />
      )}
    </aside>
  );
}

function DocumentPreview({ source }: { source: Source }) {
  const [chunks, setChunks] = useState<Awaited<ReturnType<typeof api.documentChunks>> | null>(null);
  const [error, setError] = useState(false);
  const hitRef = useRef<HTMLLIElement>(null);

  useEffect(() => {
    setChunks(null);
    setError(false);
    api.documentChunks(source.document_id).then(setChunks).catch(() => setError(true));
  }, [source.document_id]);
  useEffect(() => {
    hitRef.current?.scrollIntoView({ block: "center" });
  }, [chunks, source.chunk_id]);

  const open = async () => {
    const blob = await api.fileBlob(source.document_id);
    window.open(URL.createObjectURL(blob), "_blank", "noopener");
  };

  if (error) return <div className="callout danger">You no longer have access to this document.</div>;
  if (!chunks) return <div className="muted pad">Loading…</div>;
  const isPdf = chunks.mime_type === "application/pdf" && source.page_start != null;
  return (
    <div className="explorer-body">
      {isPdf ? (
        <Suspense fallback={<div className="muted pad">Loading preview…</div>}>
          <PdfPreview documentId={source.document_id} page={source.page_start!} excerpt={source.excerpt} />
        </Suspense>
      ) : (
        <ol className="doc-text">
          {chunks.chunks.map((c) => (
            <li key={c.id} ref={c.id === source.chunk_id ? hitRef : undefined} className={c.id === source.chunk_id ? "hit" : ""}>
              {c.section && <small className="muted">{c.section}</small>}
              {c.text}
            </li>
          ))}
        </ol>
      )}
      <button className="ghost" onClick={open}>
        Open original file
      </button>
    </div>
  );
}
