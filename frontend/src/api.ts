// API client. Identity is currently the dev persona header (see auth.tsx); Phase 8 swaps this
// for cookie sessions without touching callers.

export type Source = {
  id: number;
  chunk_id: string;
  document_id: string;
  document_name: string;
  version: number;
  page_start: number | null;
  page_end: number | null;
  section: string | null;
  excerpt: string;
  similarity: number | null;
  keyword_rank: number | null;
  rrf_score: number;
  cited: boolean | null;
};

export type SupportLevel = "supported" | "partial" | "not_found" | "unverified";

export type StoredSource =
  | { available: false; rank: number }
  | {
      available: true;
      rank: number;
      cited: boolean;
      score: number;
      chunk_id: string;
      document_id: string;
      document_name: string;
      page_start: number | null;
      page_end: number | null;
      section: string | null;
      excerpt: string;
    };

export type StoredMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  support_level: SupportLevel | null;
  created_at: string;
  sources: StoredSource[];
};

export type Persona = { id: string; name: string; email: string; role: string; org: string };

let userId: string | null = localStorage.getItem("atlas.user");
export const setUser = (id: string | null) => {
  userId = id;
  if (id) localStorage.setItem("atlas.user", id);
  else localStorage.removeItem("atlas.user");
};
export const getUser = () => userId;

const headers = (extra: Record<string, string> = {}) => ({
  ...(userId ? { "X-Dev-User": userId } : {}),
  ...extra,
});

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function json<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: headers(init.body ? { "Content-Type": "application/json" } : {}),
  });
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = body?.detail;
    throw new ApiError(res.status, typeof d === "string" ? d : d?.message ?? "Request failed");
  }
  return body as T;
}

export const api = {
  health: () => json<{ llm_mode: "live" | "extractive" | "fake" }>("/api/health"),
  personas: () => json<Persona[]>("/api/dev/users"),
  suggested: () => json<string[]>("/api/suggested-questions"),
  conversations: (q?: string) =>
    json<{ id: string; title: string; updated_at: string }[]>(
      "/api/conversations" + (q ? `?q=${encodeURIComponent(q)}` : ""),
    ),
  conversation: (id: string) =>
    json<{ id: string; title: string; messages: StoredMessage[] }>(`/api/conversations/${id}`),
  deleteConversation: (id: string) => json<void>(`/api/conversations/${id}`, { method: "DELETE" }),
  feedback: (messageId: string, rating: 1 | -1, reason?: string) =>
    json<void>(`/api/messages/${messageId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ rating, reason }),
    }),
  documentChunks: (id: string) =>
    json<{
      document: { id: string; name: string };
      mime_type: string;
      chunks: { id: string; ordinal: number; page_start: number | null; section: string | null; text: string }[];
    }>(`/api/documents/${id}/chunks`),
  fileBlob: async (id: string): Promise<Blob> => {
    const res = await fetch(`/api/documents/${id}/file`, { headers: headers() });
    if (!res.ok) throw new ApiError(res.status, "File unavailable");
    return res.blob();
  },
};

export type ChatEvent =
  | { event: "conversation"; id: string }
  | { event: "sources"; sources: Source[]; search_query: string; excluded_flagged: number }
  | { event: "token"; text: string }
  | {
      event: "done";
      message_id: string;
      answer: string;
      support_level: SupportLevel;
      cited: number[];
      invalid_citations: number[];
      unverified_note: string | null;
      sources: Source[];
      latency_ms: number;
    }
  | { event: "error"; code: string; message: string };

/** POST /api/chat and yield server-sent events as they arrive. */
export async function* streamChat(
  body: { question: string; conversation_id?: string },
  signal: AbortSignal,
): AsyncGenerator<ChatEvent> {
  const res = await fetch("/api/chat", {
    method: "POST",
    headers: headers({ "Content-Type": "application/json" }),
    body: JSON.stringify({ ...body, stream: true }),
    signal,
  });
  if (!res.ok || !res.body) {
    const b = await res.json().catch(() => ({}));
    throw new ApiError(res.status, b?.detail?.message ?? b?.detail ?? "Request failed");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let idx: number;
    while ((idx = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, idx);
      buffer = buffer.slice(idx + 2);
      const data = frame.split("\n").find((l) => l.startsWith("data: "));
      if (data) yield JSON.parse(data.slice(6)) as ChatEvent;
    }
  }
}
