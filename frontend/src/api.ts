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

// Authentication is a server-side session in an HttpOnly cookie (JavaScript cannot read it).
// The per-session CSRF token is kept in memory only and sent on every request.
let csrf = "";
export const setCsrf = (t: string) => {
  csrf = t;
};

const headers = (extra: Record<string, string> = {}) => ({
  ...(csrf ? { "X-CSRF-Token": csrf } : {}),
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

export type Doc = {
  id: string;
  name: string;
  collection_id: string;
  tags: string[];
  created_at: string;
  latest: VersionInfo | null;
  versions?: VersionInfo[];
};
export type VersionInfo = {
  id: string;
  version: number;
  status: "queued" | "processing" | "ready" | "failed";
  progress: number | null;
  error_code: string | null;
  error_message: string | null;
  mime_type: string;
  size_bytes: number;
  page_count: number | null;
  chunk_count: number;
  injection_flags: number;
  embedding_model: string | null;
  chunking_config: { strategy?: string; size?: number; overlap?: number };
  created_at: string;
};
export type Collection = {
  id: string;
  name: string;
  description: string;
  chunk_strategy: string;
  chunk_size: number;
  chunk_overlap: number;
  document_count?: number;
};
export type AgentTool = {
  name: string;
  description: string;
  kind: "read" | "write_internal" | "consequential";
  enabled: boolean;
  schema: Record<string, { type?: string; title?: string; items?: { type?: string }; description?: string }>;
};
export type AgentStatus = {
  enabled: boolean;
  planning_available: boolean;
  webhook_configured: boolean;
  tools: AgentTool[];
};
export type PendingAction = {
  id: string;
  action: string;
  payload: { subject: string; body: string; result?: { executed: boolean; reason?: string } };
  status: string;
  requested_by: string;
  created_at: string;
};
export type ToolCallRow = {
  id: string;
  tool: string;
  arguments: Record<string, unknown>;
  status: string;
  summary: string | null;
  created_at: string;
};
export type AgentEvent =
  | { event: "step"; tool: string; arguments: Record<string, unknown>; status: string; summary: string; data?: Record<string, unknown> }
  | { event: "pending_action"; id: string }
  | { event: "final"; text: string }
  | { event: "error"; message: string };

async function sse<T>(path: string, body: unknown, signal?: AbortSignal): Promise<AsyncGenerator<T>> {
  const res = await fetch(path, {
    method: "POST",
    headers: headers({ "Content-Type": "application/json" }),
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) {
    const b = await res.json().catch(() => ({}));
    const d = b?.detail;
    throw new ApiError(res.status, typeof d === "string" ? d : d?.message ?? "Request failed");
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  return (async function* () {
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
        if (data) yield JSON.parse(data.slice(6)) as T;
      }
    }
  })();
}

export const library = {
  collections: () => json<Collection[]>("/api/collections"),
  createCollection: (c: Omit<Collection, "id" | "document_count">) =>
    json<Collection>("/api/collections", { method: "POST", body: JSON.stringify(c) }),
  documents: (collectionId?: string) =>
    json<Doc[]>("/api/documents" + (collectionId ? `?collection_id=${collectionId}` : "")),
  document: (id: string) => json<Doc>(`/api/documents/${id}`),
  upload: async (file: File, collectionId: string, tags: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("collection_id", collectionId);
    form.append("tags", tags);
    const res = await fetch("/api/documents", { method: "POST", headers: headers(), body: form });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      const d = body?.detail;
      throw new ApiError(res.status, typeof d === "string" ? d : d?.message ?? "Upload failed");
    }
    return body as { outcome: "created" | "new_version" | "duplicate"; document: Doc };
  },
  reindex: (id: string, cfg?: { chunk_size?: number; chunk_overlap?: number; chunk_strategy?: string }) =>
    json<Doc>(`/api/documents/${id}/reindex`, { method: "POST", body: JSON.stringify(cfg ?? {}) }),
  remove: (id: string) => json<void>(`/api/documents/${id}`, { method: "DELETE" }),
  setTags: (id: string, tags: string[]) =>
    json<Doc>(`/api/documents/${id}`, { method: "PATCH", body: JSON.stringify({ tags }) }),
};

export const agent = {
  status: () => json<AgentStatus>("/api/agent/status"),
  configure: (enabled: boolean, enabled_tools: string[]) =>
    json<unknown>("/api/admin/agent", { method: "PUT", body: JSON.stringify({ enabled, enabled_tools }) }),
  runTool: (name: string, args: Record<string, unknown>) =>
    json<{ summary: string; data: Record<string, unknown>; pending_action_id: string | null }>(
      `/api/agent/tools/${name}`,
      { method: "POST", body: JSON.stringify(args) },
    ),
  run: (task: string, signal: AbortSignal) => sse<AgentEvent>("/api/agent/run", { task }, signal),
  calls: () => json<ToolCallRow[]>("/api/agent/calls"),
  actions: () => json<PendingAction[]>("/api/agent/actions"),
  decide: (id: string, approve: boolean) =>
    json<{ status: string; result: { executed: boolean; reason?: string } | null }>(
      `/api/agent/actions/${id}/${approve ? "approve" : "reject"}`,
      { method: "POST" },
    ),
  reports: () => json<{ id: string; title: string; created_at: string }[]>("/api/reports"),
  report: (id: string) =>
    json<{ id: string; title: string; body_md: string; sources: { id: number; document: string; page: number | null }[] }>(
      `/api/reports/${id}`,
    ),
};

export type Me = {
  user: { id: string; name: string; email: string };
  org: { id: string; name: string; slug: string };
  role: "admin" | "employee";
  csrf_token: string;
};
export type Member = { id: string; name: string; email: string; role: string; is_active: boolean };
export type Grant = { principal_type: "user" | "org"; principal_id: string; name: string; permission: string };

export const auth = {
  me: () => json<Me>("/api/auth/me"),
  /** Current session, or null for visitors (a 200, so no red error in the console). */
  session: async () => {
    const r = await json<Me | { signed_in: false }>("/api/auth/session");
    return "user" in r ? r : null;
  },
  login: (email: string, password: string) =>
    json<Me>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  logout: () => json<void>("/api/auth/logout", { method: "POST" }),
};

export type Overview = {
  role: "admin" | "employee";
  documents_available: number;
  collections: number | null;
  recent_conversations: { id: string; title: string; updated_at: string }[];
  questions_today: number;
  documents_total?: number;
  processing?: Record<string, number>;
  chunks?: number;
  members?: number;
  conversations?: number;
  searches_today?: number;
  question_limit?: number;
  storage_used_mb?: number;
  storage_limit_mb?: number;
  pending_approvals?: number;
};
export type Analytics = {
  days: number;
  daily: Record<string, number | string>[];
  totals: Record<string, number>;
  rates: { answered: number; failed: number; success_rate: number | null; abstain_rate: number | null; failure_rate: number | null; definition: string };
  latency_ms: { count: number; avg: number | null; p50: number | null; p95: number | null };
  models: Record<string, number>;
  feedback: {
    daily: { day: string; up: number; down: number }[];
    up: number;
    down: number;
    helpful_rate: number | null;
    by_support_level: { support_level: string; up: number; down: number }[];
    recent_negative: { message_id: string; reason: string | null; support_level: string | null; created_at: string }[];
  };
  top_cited_documents: { document: string; citations: number }[];
  indexing: { jobs_succeeded: number; avg_seconds: number | null; failures_by_code: Record<string, number> };
  agent: { tool_usage: Record<string, number>; tool_status: Record<string, number> };
};
export type HealthCheck = { name: string; status: "ok" | "warn" | "down"; detail: string };
export type AuditEntry = {
  id: string;
  action: string;
  target_type: string | null;
  target_id: string | null;
  meta: Record<string, unknown>;
  ip: string | null;
  created_at: string;
  actor_name: string | null;
  actor_email: string | null;
};
export type OrgSettings = { retention_days: number | null; daily_question_limit: number; max_storage_mb: number; storage_used_mb: number };

export const admin = {
  overview: () => json<Overview>("/api/overview"),
  analytics: (days: number) => json<Analytics>(`/api/admin/analytics?days=${days}`),
  processing: () =>
    json<{
      failed_documents: { document_id: string; name: string; version: number; error_code: string | null; error_message: string | null; created_at: string }[];
      queue: Record<string, number>;
    }>("/api/admin/processing"),
  health: () => json<{ checks: HealthCheck[]; overall: string; version: string }>("/api/admin/health"),
  audit: (action?: string) => json<AuditEntry[]>("/api/admin/audit?limit=100" + (action ? `&action=${encodeURIComponent(action)}` : "")),
  settings: () => json<OrgSettings>("/api/admin/settings"),
  saveSettings: (s: Omit<OrgSettings, "storage_used_mb">) => json<OrgSettings>("/api/admin/settings", { method: "PUT", body: JSON.stringify(s) }),
  runRetention: () => json<{ conversations_deleted: number }>("/api/admin/retention/run", { method: "POST" }),
  addMember: (m: { email: string; name: string; role: string; password: string }) =>
    json<Member>("/api/org/members", { method: "POST", body: JSON.stringify(m) }),
  setRole: (id: string, role: string) => json<unknown>(`/api/org/members/${id}`, { method: "PATCH", body: JSON.stringify({ role }) }),
  removeMember: (id: string) => json<void>(`/api/org/members/${id}`, { method: "DELETE" }),
  members: () => json<Member[]>("/api/org/members"),
  access: (kind: "collections" | "documents", id: string) =>
    json<{ restricted?: boolean; grants: Grant[] }>(`/api/${kind}/${id}/access`),
  setAccess: (
    kind: "collections" | "documents",
    id: string,
    grants: { principal_type: "user" | "org"; principal_id?: string }[],
    restricted?: boolean,
  ) =>
    json<{ restricted?: boolean; grants: Grant[] }>(`/api/${kind}/${id}/access`, {
      method: "PUT",
      body: JSON.stringify({ grants, restricted }),
    }),
};

export const api = {
  health: () => json<{ llm_mode: "live" | "extractive" | "fake"; demo_readonly?: boolean }>("/api/health"),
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
