import { FormEvent, KeyboardEvent, useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api, ApiError, Source, streamChat, StoredMessage, SupportLevel } from "../api";
import type { Session } from "../App";
import { AnswerText, RelevanceBar, SupportBadge, where } from "../components/bits";
import Nav from "../components/Nav";
import SourceExplorer from "../components/SourceExplorer";

type UserItem = { kind: "user"; text: string };
type AssistantItem = {
  kind: "assistant";
  messageId?: string;
  text: string;
  level?: SupportLevel;
  note?: string | null;
  sources: Source[];
  streaming: boolean;
  status?: string;
  error?: string;
  rating?: 1 | -1;
  invalid?: number[];
};
type Item = UserItem | AssistantItem;

function fromStored(messages: StoredMessage[]): Item[] {
  return messages.map((m): Item => {
    if (m.role === "user") return { kind: "user", text: m.content };
    const sources: Source[] = [];
    for (const s of m.sources) {
      if (!s.available || (s as { id?: number | null }).id == null) continue;
      sources.push({
        id: (s as unknown as { id: number }).id,
        chunk_id: s.chunk_id,
        document_id: s.document_id,
        document_name: s.document_name,
        version: 0,
        page_start: s.page_start,
        page_end: s.page_end,
        section: s.section,
        excerpt: s.excerpt,
        similarity: null,
        keyword_rank: null,
        rrf_score: s.score,
        cited: s.cited,
      });
    }
    const hidden = m.sources.some((s) => !s.available);
    return {
      kind: "assistant",
      messageId: m.id,
      text: m.content,
      level: m.support_level ?? undefined,
      note: hidden ? "Some sources are no longer available to you." : null,
      sources,
      streaming: false,
    };
  });
}

function followUps(sources: Source[]): string[] {
  const cited = sources.filter((s) => s.cited);
  const first = cited[0];
  if (!first) return [];
  const doc = first.document_name.replace(/\.[^.]+$/, "").replace(/[_-]/g, " ");
  const out = [`What else does ${doc} cover?`];
  if (first.section) out.unshift(`Tell me more about "${first.section}".`);
  if (new Set(cited.map((s) => s.document_id)).size > 1) out.push("Where do these documents differ?");
  return out.slice(0, 3);
}

export default function Ask({ session }: { session: Session }) {
  const { conversationId } = useParams();
  const navigate = useNavigate();
  const [items, setItems] = useState<Item[]>([]);
  const [convs, setConvs] = useState<{ id: string; title: string }[]>([]);
  const [search, setSearch] = useState("");
  const [suggestions, setSuggestions] = useState<string[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [explorer, setExplorer] = useState<{ msg: number; id: number } | null>(null);
  const [navOpen, setNavOpen] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement>(null);
  const activeConv = useRef<string | undefined>(conversationId);

  const refreshList = useCallback(
    (q?: string) => api.conversations(q).then(setConvs).catch(() => setConvs([])),
    [],
  );
  useEffect(() => {
    const t = setTimeout(() => refreshList(search || undefined), 200);
    return () => clearTimeout(t);
  }, [search, refreshList]);
  useEffect(() => {
    api.suggested().then(setSuggestions).catch(() => setSuggestions([]));
  }, [session.persona.id]);

  // load a stored conversation when the URL points at one we did not just create
  useEffect(() => {
    if (!conversationId) {
      activeConv.current = undefined;
      setItems([]);
      setExplorer(null);
      return;
    }
    if (conversationId === activeConv.current && items.length) return;
    activeConv.current = conversationId;
    setExplorer(null);
    api
      .conversation(conversationId)
      .then((c) => setItems(fromStored(c.messages)))
      .catch(() => navigate("/ask", { replace: true }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conversationId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [items]);

  const patchLast = (fn: (a: AssistantItem) => AssistantItem) =>
    setItems((prev) => {
      const copy = [...prev];
      const last = copy[copy.length - 1];
      if (last?.kind === "assistant") copy[copy.length - 1] = fn(last);
      return copy;
    });

  async function send(question: string) {
    const q = question.trim();
    if (!q || busy) return;
    setInput("");
    setBusy(true);
    setExplorer(null);
    setItems((p) => [
      ...p,
      { kind: "user", text: q },
      { kind: "assistant", text: "", sources: [], streaming: true, status: "Searching your documents…" },
    ]);
    abort.current = new AbortController();
    try {
      for await (const ev of streamChat({ question: q, conversation_id: activeConv.current }, abort.current.signal)) {
        if (ev.event === "conversation") {
          if (!activeConv.current) {
            activeConv.current = ev.id;
            window.history.replaceState(null, "", `/ask/${ev.id}`);
          }
        } else if (ev.event === "sources") {
          patchLast((a) => ({
            ...a,
            sources: ev.sources,
            status: ev.sources.length ? `Reading ${ev.sources.length} passage${ev.sources.length > 1 ? "s" : ""}…` : "Checking…",
          }));
        } else if (ev.event === "token") {
          patchLast((a) => ({ ...a, text: a.text + ev.text, status: undefined }));
        } else if (ev.event === "done") {
          patchLast((a) => ({
            ...a,
            messageId: ev.message_id,
            text: ev.answer,
            level: ev.support_level,
            note: ev.unverified_note,
            sources: ev.sources,
            invalid: ev.invalid_citations,
            streaming: false,
            status: undefined,
          }));
        } else if (ev.event === "error") {
          patchLast((a) => ({ ...a, streaming: false, status: undefined, error: ev.message }));
        }
      }
    } catch (e) {
      if ((e as Error).name !== "AbortError")
        patchLast((a) => ({
          ...a,
          streaming: false,
          status: undefined,
          error: e instanceof ApiError ? e.message : "Something went wrong. Please try again.",
        }));
      else patchLast((a) => ({ ...a, streaming: false, status: undefined, error: "Stopped." }));
    } finally {
      setBusy(false);
      refreshList(search || undefined);
    }
  }

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    send(input);
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send(input);
    }
  };

  const rate = async (idx: number, rating: 1 | -1) => {
    const it = items[idx];
    if (it.kind !== "assistant" || !it.messageId) return;
    const reason = rating === -1 ? window.prompt("What was wrong with this answer? (optional)") ?? undefined : undefined;
    await api.feedback(it.messageId, rating, reason).catch(() => undefined);
    setItems((p) => p.map((x, i) => (i === idx && x.kind === "assistant" ? { ...x, rating } : x)));
  };

  const newChat = () => {
    abort.current?.abort();
    activeConv.current = undefined;
    setItems([]);
    setExplorer(null);
    navigate("/ask");
    setNavOpen(false);
  };
  const removeConv = async (id: string) => {
    await api.deleteConversation(id);
    if (id === activeConv.current) newChat();
    refreshList(search || undefined);
  };

  const explorerSources = explorer ? (items[explorer.msg] as AssistantItem | undefined)?.sources ?? [] : [];

  return (
    <div className={`shell ${explorer ? "with-explorer" : ""}`}>
      <aside className={`sidebar ${navOpen ? "open" : ""}`}>
        <div className="brand">
          <span className="brand-mark">Atlas</span>
          <small>{session.persona.org}</small>
        </div>
        <Nav session={session} />
        <button className="primary" onClick={newChat}>
          New question
        </button>
        <input
          className="search"
          type="search"
          placeholder="Search conversations"
          aria-label="Search conversations"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <nav aria-label="Conversations" className="convs">
          {convs.length === 0 && <p className="muted small pad">{search ? "No matches." : "No conversations yet."}</p>}
          {convs.map((c) => (
            <div key={c.id} className={`conv ${c.id === conversationId || c.id === activeConv.current ? "on" : ""}`}>
              <button
                onClick={() => {
                  navigate(`/ask/${c.id}`);
                  setNavOpen(false);
                }}
              >
                {c.title}
              </button>
              <button className="icon" aria-label={`Delete ${c.title}`} onClick={() => removeConv(c.id)}>
                ×
              </button>
            </div>
          ))}
        </nav>
        <footer className="who">
          <span className="avatar">{session.persona.name[0]}</span>
          <span>
            <strong>{session.persona.name}</strong>
            <small>{session.persona.role === "admin" ? "Administrator" : "Employee"}</small>
          </span>
          <button className="ghost" onClick={session.logout}>
            Switch
          </button>
        </footer>
      </aside>

      <main className="main">
        <header className="topbar">
          <button className="icon menu" aria-label="Open menu" onClick={() => setNavOpen((o) => !o)}>
            ☰
          </button>
          <h1>Ask your documents</h1>
          {session.llmMode === "extractive" && (
            <span className="pill" title="No AI key is configured. Answers quote the best-matching passages from your documents; they are not written by a language model.">
              Offline mode · quotes passages
            </span>
          )}
        </header>

        <div className="thread" aria-live="polite">
          {items.length === 0 && (
            <section className="empty">
              <h2>What would you like to know?</h2>
              <p className="muted">
                Answers come only from documents you are allowed to read, with the source for every claim. If the
                documents don’t say, Atlas tells you so.
              </p>
              <div className="suggest">
                {suggestions.length === 0 && <p className="muted small">No documents are available to you yet.</p>}
                {suggestions.map((s) => (
                  <button key={s} onClick={() => send(s)}>
                    {s}
                  </button>
                ))}
              </div>
            </section>
          )}

          {items.map((it, i) =>
            it.kind === "user" ? (
              <div key={i} className="turn user">
                <p>{it.text}</p>
              </div>
            ) : (
              <article key={i} className="turn assistant">
                {it.status && <p className="status">{it.status}</p>}
                {it.level && <SupportBadge level={it.level} />}
                {it.level === "not_found" ? (
                  <p className="answer-text">{it.text}</p>
                ) : (
                  it.text && (
                    <AnswerText
                      text={it.text}
                      active={explorer?.msg === i ? explorer.id : null}
                      onCite={(id) => setExplorer({ msg: i, id })}
                    />
                  )
                )}
                {it.streaming && it.text && <span className="caret" aria-hidden />}
                {it.note && <p className="callout">{it.level === "partial" ? "Not covered by the documents: " : ""}{it.note}</p>}
                {it.level === "unverified" && (
                  <p className="callout danger">This answer has no valid citation, so it could not be verified against your documents.</p>
                )}
                {it.error && <p className="callout danger">{it.error}</p>}

                {!it.streaming && it.sources.length > 0 && (
                  <div className="sources">
                    <h3>Sources</h3>
                    <div className="cards">
                      {it.sources.map((s) => (
                        <button
                          key={s.id}
                          className={`card ${s.cited ? "cited" : ""} ${explorer?.msg === i && explorer.id === s.id ? "on" : ""}`}
                          onClick={() => setExplorer({ msg: i, id: s.id })}
                        >
                          <span className="num">{s.id}</span>
                          <strong>{s.document_name}</strong>
                          <small>{where(s)}{s.cited ? " · cited" : ""}</small>
                          <em>{s.excerpt}</em>
                          <RelevanceBar sim={s.similarity} />
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {!it.streaming && it.messageId && (
                  <div className="actions">
                    <button className={`thumb ${it.rating === 1 ? "on" : ""}`} aria-label="Helpful" aria-pressed={it.rating === 1} onClick={() => rate(i, 1)}>
                      👍
                    </button>
                    <button className={`thumb ${it.rating === -1 ? "on" : ""}`} aria-label="Not helpful" aria-pressed={it.rating === -1} onClick={() => rate(i, -1)}>
                      👎
                    </button>
                    {it.rating && <span className="muted small">Thanks for the feedback.</span>}
                  </div>
                )}

                {i === items.length - 1 && !busy && followUps(it.sources).length > 0 && (
                  <div className="followups">
                    {followUps(it.sources).map((f) => (
                      <button key={f} onClick={() => send(f)}>
                        {f}
                      </button>
                    ))}
                  </div>
                )}
              </article>
            ),
          )}
          <div ref={endRef} />
        </div>

        <form className="composer" onSubmit={onSubmit}>
          <textarea
            rows={1}
            value={input}
            placeholder="Ask about a policy, contract or procedure…"
            aria-label="Your question"
            maxLength={2000}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={onKey}
          />
          {busy ? (
            <button type="button" className="stop" onClick={() => abort.current?.abort()}>
              Stop
            </button>
          ) : (
            <button type="submit" className="primary" disabled={!input.trim()}>
              Ask
            </button>
          )}
        </form>
        <p className="fineprint center">
          Atlas can be wrong. Check the cited sources before acting on an answer.
        </p>
      </main>

      {explorer && explorerSources.length > 0 && (
        <SourceExplorer
          sources={explorerSources}
          selectedId={explorer.id}
          onSelect={(id) => setExplorer({ msg: explorer.msg, id })}
          onClose={() => setExplorer(null)}
        />
      )}
    </div>
  );
}
