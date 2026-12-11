import type {
  AgentRun,
  AgentRunDetail,
  AppSettings,
  ApplicationRecord,
  AuthStatus,
  ChatState,
  DashboardData,
  DiscoveredJob,
  LiveEvent,
  PendingQuestion,
  ProfileUpdateRecord,
  QaEntry,
  SchedulerStatus,
  SearchHistoryRecord,
  UserProfileData,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 8000);
  let resp: Response;
  try {
    resp = await fetch(`${API_BASE}${path}`, {
      credentials: "include",
      signal: controller.signal,
      headers: {
        "Content-Type": "application/json",
        ...(init?.headers ?? {}),
      },
      ...init,
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") {
      throw new Error(
        API_BASE
          ? `Backend request timed out (${API_BASE}).`
          : "Backend request timed out. Is the FastAPI server running on port 8000?"
      );
    }
    throw new Error(
      API_BASE ? `Cannot reach backend server (${API_BASE}).` : "Cannot reach backend server on port 8000."
    );
  } finally {
    clearTimeout(timeout);
  }
  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      msg = data.detail || data.message || msg;
    } catch {
      // ignore parse failure
    }
    throw new Error(msg);
  }
  return resp.json() as Promise<T>;
}

export const api = {
  getAuthStatus: () => request<AuthStatus>("/api/auth/status"),
  restoreAuth: () => request<{ authenticated: boolean; user_data: UserProfileData | null }>("/api/auth/restore", { method: "POST" }),
  login: (username: string, password: string) =>
    request<{ authenticated: boolean; otp_required?: boolean; message?: string }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    }),
  verifyOtp: (username: string, otp: string) =>
    request<{ authenticated: boolean }>("/api/auth/verify-otp", {
      method: "POST",
      body: JSON.stringify({ username, otp }),
    }),
  cookieLogin: (nauk_at: string, nauk_rt = "", email = "") =>
    request<{ authenticated: boolean }>("/api/auth/cookie", {
      method: "POST",
      body: JSON.stringify({ nauk_at, nauk_rt, email }),
    }),
  switchAccount: (userId: number) =>
    request<{ switched: boolean; user_id: number }>("/api/auth/switch", {
      method: "POST",
      body: JSON.stringify({ user_id: userId }),
    }),
  logout: () => request<{ authenticated: boolean }>("/api/auth/logout", { method: "POST" }),

  getDashboard: () => request<DashboardData>("/api/dashboard"),

  runAgent: (body: {
    auto_apply?: boolean;
    max_applies?: number;
    job_age_days?: number;
    keywords?: string[];
    locations?: string[];
  }) => request<{ started: boolean }>("/api/agent/run", { method: "POST", body: JSON.stringify(body) }),
  getAgentRuns: () =>
    request<{ runs: AgentRun[]; recent_events: LiveEvent[]; scheduler: SchedulerStatus }>("/api/agent/runs"),
  getAgentRunDetail: (runId: string) =>
    request<{ run: AgentRunDetail }>(`/api/agent/runs/${encodeURIComponent(runId)}`),
  getJobs: (minScore = 0) => request<{ jobs: DiscoveredJob[] }>(`/api/jobs?min_score=${minScore}`),
  applySingleJob: (jobId: string) =>
    request<{ success: boolean; already_applied?: boolean; question_needed?: boolean; error?: string; message?: string }>(
      `/api/jobs/${encodeURIComponent(jobId)}/apply`,
      { method: "POST" }
    ),

  getQuestions: (status = "pending") => request<{ questions: PendingQuestion[] }>(`/api/questions?status=${status}`),
  answerQuestion: (questionId: number, answer: string, retryApply = true) =>
    request<{ question: PendingQuestion; apply_result: { success: boolean; error?: string } | null }>(
      `/api/questions/${questionId}/answer`,
      { method: "POST", body: JSON.stringify({ answer, retry_apply: retryApply }) }
    ),
  skipQuestion: (questionId: number) =>
    request<{ question: PendingQuestion }>(`/api/questions/${questionId}/skip`, { method: "POST" }),

  getApplications: (status?: string) =>
    request<{ applications: ApplicationRecord[] }>(status ? `/api/applications?status=${status}` : "/api/applications"),
  getSearches: () => request<{ searches: SearchHistoryRecord[] }>("/api/searches"),

  getQaCache: () => request<{ entries: QaEntry[] }>("/api/qa-cache"),
  upsertQaCache: (question: string, answer: string) =>
    request<{ entries: QaEntry[] }>("/api/qa-cache", { method: "PUT", body: JSON.stringify({ question, answer }) }),
  deleteQaCache: (question: string) =>
    request<{ entries: QaEntry[] }>(`/api/qa-cache?question=${encodeURIComponent(question)}`, { method: "DELETE" }),

  getProfile: () => request<{ user_data: UserProfileData; profile_updates: ProfileUpdateRecord[] }>("/api/profile"),
  syncProfile: () => request<{ user_data: UserProfileData }>("/api/profile/sync", { method: "POST" }),
  refreshProfile: (headline_mode?: string, custom_headline?: string) =>
    request<{ status: string; headline?: string; mode?: string; profile_updates: ProfileUpdateRecord[] }>("/api/profile/refresh", {
      method: "POST",
      body: JSON.stringify({ headline_mode, custom_headline }),
    }),
  uploadResume: (filename: string, content_base64: string) =>
    request<{ success: boolean; filename: string }>("/api/profile/resume", {
      method: "POST",
      body: JSON.stringify({ filename, content_base64 }),
    }),

  getSettings: () =>
    request<{
      settings: AppSettings;
      scheduler: SchedulerStatus;
      has_gemini_key: boolean;
      has_personal_gemini_key?: boolean;
      has_server_gemini_key?: boolean;
      gemini_key_preview?: string;
    }>("/api/settings"),
  updateSettings: (payload: Omit<AppSettings, "user_data"> & { gemini_api_key?: string }) =>
    request<{
      settings: AppSettings;
      scheduler: SchedulerStatus;
      has_gemini_key?: boolean;
      has_personal_gemini_key?: boolean;
      has_server_gemini_key?: boolean;
      gemini_key_preview?: string;
    }>("/api/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),
  saveGeminiKey: (gemini_api_key: string) =>
    request<{
      has_gemini_key: boolean;
      has_personal_gemini_key: boolean;
      has_server_gemini_key: boolean;
      gemini_key_preview: string;
    }>("/api/settings/gemini-key", {
      method: "PUT",
      body: JSON.stringify({ gemini_api_key }),
    }),
  testGeminiKey: (gemini_api_key?: string) =>
    request<{ ok: boolean; model: string; message: string }>("/api/settings/gemini-key/test", {
      method: "POST",
      body: JSON.stringify({ gemini_api_key: gemini_api_key || null }),
    }),
  runSearchScheduleNow: () => request<{ started: boolean }>("/api/schedules/search/run", { method: "POST" }),
  runProfileScheduleNow: () => request<{ started: boolean }>("/api/schedules/profile/run", { method: "POST" }),

  getChatState: () => request<ChatState>("/api/chat"),
  sendChatMessage: (message: string) =>
    request<ChatState>("/api/chat/message", { method: "POST", body: JSON.stringify({ message }) }),
  clearChat: () => request<ChatState>("/api/chat/clear", { method: "POST" }),
};

export function connectEventsSocket(onEvent: (ev: LiveEvent) => void): () => void {
  const wsBase = API_BASE
    ? API_BASE.replace(/^http/i, "ws")
    : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}`;
  const url = `${wsBase}/ws/events`;
  let active = true;
  let ws: WebSocket | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let pingTimer: ReturnType<typeof setInterval> | null = null;
  let backoff = 1000;

  function connect() {
    if (!active) return;
    ws = new WebSocket(url);

    ws.onopen = () => {
      if (!active) { ws?.close(); return; }
      backoff = 1000;
      pingTimer = setInterval(() => {
        if (ws?.readyState === WebSocket.OPEN) {
          ws.send("ping");
        }
      }, 25_000);
    };

    ws.onmessage = (msg) => {
      if (!active) return;
      if (msg.data === "pong") return;
      try {
        const parsed = JSON.parse(msg.data) as LiveEvent;
        onEvent(parsed);
      } catch {
        // ignore malformed frames
      }
    };

    ws.onclose = () => {
      if (pingTimer) { clearInterval(pingTimer); pingTimer = null; }
      if (!active) return;
      reconnectTimer = setTimeout(() => { connect(); }, backoff);
      backoff = Math.min(backoff * 1.5, 10_000);
    };

    ws.onerror = () => {
      ws?.close();
    };
  }

  connect();

  return () => {
    active = false;
    if (reconnectTimer) clearTimeout(reconnectTimer);
    if (pingTimer) clearInterval(pingTimer);
    if (ws && ws.readyState === WebSocket.OPEN) ws.close();
  };
}
