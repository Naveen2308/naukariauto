import { useEffect, useRef, useState } from "react";
import { Bot, HelpCircle, Send, Sparkles, Trash2, User } from "lucide-react";
import { api } from "../api";
import type { ChatState, LiveEvent } from "../types";

interface ChatPageProps {
  liveEvents: LiveEvent[];
  onRefreshDashboard: () => Promise<void>;
}

const QUICK_PROMPTS = [
  "Search latest jobs matching my profile and apply to the best ones",
  "Show today's apply summary and recent applications",
  "Refresh my Naukri profile headline with AI",
];

export function ChatPage({ liveEvents, onRefreshDashboard }: ChatPageProps) {
  const [state, setState] = useState<ChatState | null>(null);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [bgAnswers, setBgAnswers] = useState<Record<number, string>>({});
  const bottomRef = useRef<HTMLDivElement | null>(null);

  async function loadChat() {
    try {
      const res = await api.getChatState();
      setState(res);
    } catch {
      // ignore transient poll error
    }
  }

  useEffect(() => {
    void loadChat();
  }, []);

  useEffect(() => {
    const last = liveEvents[liveEvents.length - 1];
    if (!last || last.replay) return;
    if (
      last.kind === "chat_message" ||
      last.kind === "chat_done" ||
      last.kind === "question_needed" ||
      last.kind === "applied"
    ) {
      void loadChat();
    }
  }, [liveEvents]);

  useEffect(() => {
    if (!state?.busy && !state?.waiting_question) return;
    const timer = setInterval(() => {
      void loadChat();
    }, 2000);
    return () => clearInterval(timer);
  }, [state?.busy, state?.waiting_question]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [state?.messages.length]);

  async function sendText(text: string) {
    const trimmed = text.trim();
    if (!trimmed || sending) return;
    setSending(true);
    setInput("");
    try {
      const next = await api.sendChatMessage(trimmed);
      setState(next);
      await onRefreshDashboard();
    } finally {
      setSending(false);
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    await sendText(input);
  }

  async function handleClear() {
    const next = await api.clearChat();
    setState(next);
  }

  async function handleAnswerBgQuestion(qId: number) {
    const val = (bgAnswers[qId] || "").trim();
    if (!val) return;
    await api.answerQuestion(qId, val, true);
    await loadChat();
    await onRefreshDashboard();
  }

  const waiting = state?.waiting_question;
  const bgPending = (state?.pending_questions || []).filter(
    (q) => !waiting || q.id !== waiting.question_id
  );

  return (
    <div className="flex flex-col h-[calc(100dvh-8.75rem)] sm:h-[calc(100dvh-10rem)] lg:h-[calc(100vh-7.5rem)] bg-white rounded-2xl border border-slate-200/80 overflow-hidden shadow-sm">
      {/* Header */}
      <div className="px-3.5 sm:px-5 py-3 sm:py-3.5 border-b border-slate-100 flex items-center justify-between gap-2 bg-white">
        <div className="flex items-center gap-2.5 min-w-0">
          <div className="w-8 h-8 sm:w-9 sm:h-9 rounded-xl bg-gradient-to-br from-indigo-50 to-violet-50 text-indigo-600 flex items-center justify-center shrink-0">
            <Bot className="w-4 h-4 sm:w-4.5 sm:h-4.5" />
          </div>
          <div className="min-w-0">
            <h1 className="text-sm font-bold text-slate-900 truncate">AI Job Assistant Chat</h1>
            <p className="hidden sm:block text-xs text-slate-500 truncate">
              Auto-answers known Naukri questions from your profile &amp; asks you here for anything missing.
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2 sm:gap-3 shrink-0">
          {state?.busy && !waiting && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600">
              <Sparkles className="w-3.5 h-3.5 animate-pulse" />
              <span className="hidden sm:inline">Thinking...</span>
            </span>
          )}
          <button
            onClick={handleClear}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium text-slate-600 hover:bg-slate-100 border border-slate-200 cursor-pointer"
          >
            <Trash2 className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Clear</span>
          </button>
        </div>
      </div>

      {/* Scheduled-run Pending Questions Strip (if any) */}
      {bgPending.length > 0 && (
        <div className="px-3.5 sm:px-5 py-3 bg-amber-50 border-b border-amber-200 space-y-2">
          <div className="text-xs font-semibold text-amber-900 flex items-center gap-1.5">
            <HelpCircle className="w-4 h-4 text-amber-600 shrink-0" />
            {bgPending.length} unanswered question{bgPending.length > 1 ? "s" : ""} from background runs
          </div>
          {bgPending.slice(0, 2).map((q) => (
            <div key={q.id} className="flex flex-col sm:flex-row sm:items-center gap-2 bg-white rounded-lg border border-amber-200 p-2.5">
              <div className="flex-1 min-w-0 text-xs">
                <span className="font-medium text-slate-900 break-words">{q.question_text}</span>
                <span className="text-slate-500 ml-1.5">({q.job_title || q.job_id})</span>
              </div>
              <div className="flex items-center gap-2 w-full sm:w-auto">
                <input
                  type="text"
                  value={bgAnswers[q.id] || ""}
                  onChange={(e) => setBgAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
                  placeholder="Your answer..."
                  className="flex-1 sm:w-44 px-2.5 py-1.5 sm:py-1 rounded border border-slate-300 text-xs bg-white min-w-0"
                />
                <button
                  onClick={() => handleAnswerBgQuestion(q.id)}
                  className="px-3 py-1.5 sm:py-1 rounded bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 cursor-pointer shrink-0"
                >
                  Save &amp; Apply
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Message Stream */}
      <div className="flex-1 overflow-y-auto p-3.5 sm:p-5 space-y-4 bg-slate-50/50">
        {(state?.messages || []).map((msg) => {
          if (msg.kind === "status") {
            return (
              <div key={msg.id} className="flex justify-center">
                <div className="px-3 py-1 rounded-full bg-white border border-slate-200 text-[11px] text-slate-600 shadow-2xs">
                  {msg.content}
                </div>
              </div>
            );
          }

          if (msg.kind === "search_results" && msg.meta?.jobs) {
            return (
              <div key={msg.id} className="flex items-start gap-2.5">
                <div className="w-7 h-7 rounded-full bg-indigo-100 text-indigo-700 flex items-center justify-center shrink-0">
                  <Bot className="w-4 h-4" />
                </div>
                <div className="max-w-2xl w-full rounded-2xl rounded-tl-sm bg-white border border-slate-200 overflow-hidden shadow-2xs">
                  <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between text-xs">
                    <span className="font-semibold text-slate-800">{msg.content}</span>
                    <span className="text-indigo-700 font-medium">{msg.meta.total ?? msg.meta.jobs.length} total</span>
                  </div>
                  <div className="divide-y divide-slate-100">
                    {msg.meta.jobs.map((job) => (
                      <div key={job.job_id} className="px-4 py-2 flex items-center justify-between gap-3 text-xs">
                        <div className="min-w-0">
                          <div className="font-medium text-slate-900 truncate">{job.title}</div>
                          <div className="text-slate-500 truncate">
                            {job.company} · {job.location || "—"} {job.salary ? `· ${job.salary}` : ""}
                          </div>
                          {job.score_reason && (
                            <div className="text-[11px] text-slate-400 truncate">{job.score_reason}</div>
                          )}
                        </div>
                        <span className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 font-semibold shrink-0">
                          {job.ai_score ?? 0}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            );
          }

          if (msg.role === "user") {
            return (
              <div key={msg.id} className="flex justify-end items-start gap-2 sm:gap-2.5">
                <div className="max-w-[85%] sm:max-w-xl rounded-2xl rounded-tr-sm bg-indigo-600 text-white px-3.5 sm:px-4 py-2 sm:py-2.5 text-sm whitespace-pre-wrap break-words shadow-xs">
                  {msg.content}
                </div>
                <div className="w-7 h-7 rounded-full bg-indigo-100 text-indigo-700 flex items-center justify-center shrink-0">
                  <User className="w-3.5 h-3.5" />
                </div>
              </div>
            );
          }

          const isQuestion = msg.kind === "question";
          const isActiveQuestion = isQuestion && waiting && msg.meta?.question_id === waiting.question_id;

          return (
            <div key={msg.id} className="flex items-start gap-2 sm:gap-2.5">
              <div
                className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${
                  isQuestion ? "bg-amber-100 text-amber-700" : "bg-slate-200 text-slate-700"
                }`}
              >
                {isQuestion ? <HelpCircle className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
              </div>
              <div
                className={`max-w-[85%] sm:max-w-2xl rounded-2xl rounded-tl-sm px-3.5 sm:px-4 py-2.5 sm:py-3 text-sm whitespace-pre-wrap break-words border shadow-2xs ${
                  isQuestion
                    ? "bg-amber-50 border-amber-200 text-slate-900"
                    : "bg-white border-slate-200 text-slate-800"
                }`}
              >
                <div>{msg.content}</div>
                {isActiveQuestion && waiting.options.length > 0 && (
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {waiting.options.map((opt) => (
                      <button
                        key={opt}
                        type="button"
                        onClick={() => void sendText(opt)}
                        className="px-3 py-1 rounded-lg bg-white border border-amber-300 text-xs font-medium text-slate-800 hover:bg-indigo-50 hover:border-indigo-400 cursor-pointer"
                      >
                        {opt}
                      </button>
                    ))}
                    <button
                      type="button"
                      onClick={() => void sendText("skip")}
                      className="px-3 py-1 rounded-lg bg-slate-100 border border-slate-200 text-xs text-slate-600 hover:bg-slate-200 cursor-pointer"
                    >
                      Skip Job
                    </button>
                  </div>
                )}
              </div>
            </div>
          );
        })}
        <div ref={bottomRef} />
      </div>

      {/* Quick Prompts & Input */}
      <div className="p-3 sm:p-4 border-t border-slate-200 bg-white space-y-2.5">
        {!waiting && (
          <div className="flex flex-wrap gap-1.5">
            {QUICK_PROMPTS.map((p) => (
              <button
                key={p}
                type="button"
                disabled={state?.busy}
                onClick={() => void sendText(p)}
                className="px-2.5 py-1 rounded-full bg-slate-100 hover:bg-slate-200 text-[11px] sm:text-xs text-slate-700 text-left disabled:opacity-50 cursor-pointer"
              >
                {p}
              </button>
            ))}
          </div>
        )}

        <form onSubmit={handleSubmit} className="flex items-center gap-2">
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={
              waiting
                ? `Answer: "${waiting.question_text}" (or type "skip")...`
                : "Ask AI to search jobs, auto-apply, check history..."
            }
            className={`flex-1 min-w-0 px-3 sm:px-4 py-2 sm:py-2.5 rounded-xl border text-sm bg-white focus:outline-none focus:ring-2 ${
              waiting
                ? "border-amber-400 focus:ring-amber-500"
                : "border-slate-300 focus:ring-indigo-500"
            }`}
          />
          <button
            type="submit"
            disabled={sending || !input.trim()}
            className="inline-flex items-center gap-1.5 px-3 sm:px-4 py-2 sm:py-2.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 text-white text-sm font-semibold hover:from-indigo-700 hover:to-violet-700 disabled:opacity-50 cursor-pointer shadow-sm transition-all shrink-0"
          >
            <Send className="w-4 h-4" />
            <span className="hidden sm:inline">{waiting ? "Reply" : "Send"}</span>
          </button>
        </form>
      </div>
    </div>
  );
}
