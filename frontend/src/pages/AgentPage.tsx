import { useEffect, useState } from "react";
import { Bot, CheckCircle2, HelpCircle, Play, Send, Sparkles } from "lucide-react";
import { api } from "../api";
import type { AgentRun, DiscoveredJob, LiveEvent, PendingQuestion } from "../types";

interface AgentPageProps {
  liveEvents: LiveEvent[];
  agentRunning: boolean;
  onRefreshDashboard: () => Promise<void>;
}

export function AgentPage({ liveEvents, agentRunning, onRefreshDashboard }: AgentPageProps) {
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [jobs, setJobs] = useState<DiscoveredJob[]>([]);
  const [questions, setQuestions] = useState<PendingQuestion[]>([]);
  const [autoApply, setAutoApply] = useState(true);
  const [maxApplies, setMaxApplies] = useState(10);
  const [jobAgeDays, setJobAgeDays] = useState(3);
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [busyJobId, setBusyJobId] = useState<string | null>(null);
  const [busyQId, setBusyQId] = useState<number | null>(null);
  const [statusMsg, setStatusMsg] = useState("");

  async function loadAll() {
    try {
      const [runsRes, jobsRes, qRes] = await Promise.all([
        api.getAgentRuns(),
        api.getJobs(0),
        api.getQuestions("pending"),
      ]);
      setRuns(runsRes.runs);
      setJobs(jobsRes.jobs);
      setQuestions(qRes.questions);
    } catch {
      // handled gracefully
    }
  }

  useEffect(() => {
    void loadAll();
  }, [liveEvents.length]);

  async function handleStartRun() {
    setStatusMsg("");
    try {
      await api.runAgent({
        auto_apply: autoApply,
        max_applies: maxApplies,
        job_age_days: jobAgeDays,
      });
      setStatusMsg("Autonomous AI run started.");
      await loadAll();
      await onRefreshDashboard();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Could not start run.");
    }
  }

  async function handleApplyOne(jobId: string) {
    setBusyJobId(jobId);
    setStatusMsg("");
    try {
      const res = await api.applySingleJob(jobId);
      if (res.question_needed) {
        setStatusMsg("Job requires answering a screening question (added to Inbox above).");
      } else if (res.success) {
        setStatusMsg(`Applied to job ${jobId}!`);
      } else {
        setStatusMsg(res.error || "Apply failed.");
      }
      await loadAll();
      await onRefreshDashboard();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Apply error");
    } finally {
      setBusyJobId(null);
    }
  }

  async function handleAnswerQuestion(q: PendingQuestion) {
    const val = (answers[q.id] || "").trim();
    if (!val) return;
    setBusyQId(q.id);
    setStatusMsg("");
    try {
      const res = await api.answerQuestion(q.id, val, true);
      if (res.apply_result?.success) {
        setStatusMsg(`Cached answer & applied to ${q.job_title || q.job_id}!`);
      } else if (res.apply_result?.error) {
        setStatusMsg(`Answer cached, but apply returned: ${res.apply_result.error}`);
      } else {
        setStatusMsg("Answer cached for future AI runs.");
      }
      await loadAll();
      await onRefreshDashboard();
    } catch (err) {
      setStatusMsg(err instanceof Error ? err.message : "Failed to save answer.");
    } finally {
      setBusyQId(null);
    }
  }

  async function handleSkipQuestion(id: number) {
    setBusyQId(id);
    try {
      await api.skipQuestion(id);
      await loadAll();
      await onRefreshDashboard();
    } finally {
      setBusyQId(null);
    }
  }

  const displayedLogs = liveEvents.length > 0 ? liveEvents : runs[0]?.logs || [];

  // Derive live planned queries & returned batches from the latest stream/run logs
  let latestPlan: Array<{ keyword: string; location: string; experience: number; search_type?: string }> = [];
  const searchBatches: Array<{
    keyword: string;
    location: string;
    searchType?: string;
    count: number;
    jobs: NonNullable<LiveEvent["jobs"]>;
  }> = [];
  let activeSearchKey: string | null = null;
  const completedKeys = new Map<string, number>();

  for (const ev of displayedLogs) {
    if (ev.kind === "run_started") {
      latestPlan = [];
      searchBatches.length = 0;
      completedKeys.clear();
      activeSearchKey = null;
    } else if (ev.kind === "plan_ready" && ev.queries) {
      latestPlan = ev.queries;
    } else if (ev.kind === "searching" && ev.keyword) {
      activeSearchKey = `${ev.keyword}||${ev.location || ""}`;
    } else if (ev.kind === "search_result" && ev.keyword) {
      const key = `${ev.keyword}||${ev.location || ""}`;
      completedKeys.set(key, ev.count ?? ev.jobs?.length ?? 0);
      if (activeSearchKey === key) activeSearchKey = null;
      searchBatches.push({
        keyword: ev.keyword,
        location: ev.location || "All",
        searchType: ev.search_type,
        count: ev.count ?? ev.jobs?.length ?? 0,
        jobs: ev.jobs || [],
      });
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Live AI Agent</h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-0.5">
            AI reads your profile, generates search queries, scores matches, and applies automatically.
          </p>
        </div>
      </div>

      {/* Launch Bar */}
      <div className="bg-white rounded-xl border border-slate-200/80 p-4 sm:p-5 flex flex-col sm:flex-row sm:items-end justify-between gap-4 shadow-xs">
        <div className="flex flex-col sm:flex-row sm:items-center gap-3 sm:gap-4 w-full sm:w-auto">
          <label className="flex items-center gap-2 text-sm text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={autoApply}
              onChange={(e) => setAutoApply(e.target.checked)}
              className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            <span>Auto-apply to matches</span>
          </label>

          <div className="grid grid-cols-2 sm:flex items-center gap-3 sm:gap-4">
            <div>
              <label className="block text-[11px] font-medium text-slate-500 mb-1">
                Max Applies / Run <span className="text-slate-400">(0=daily)</span>
              </label>
              <input
                type="number"
                min={0}
                max={200}
                value={maxApplies}
                onChange={(e) => setMaxApplies(Math.max(0, Number(e.target.value) || 0))}
                className="w-full sm:w-24 px-2.5 py-1.5 rounded-lg border border-slate-300 text-sm bg-white"
              />
            </div>

            <div>
              <label className="block text-[11px] font-medium text-slate-500 mb-1">Latest Jobs (Days)</label>
              <input
                type="number"
                min={1}
                max={30}
                value={jobAgeDays}
                onChange={(e) => setJobAgeDays(Number(e.target.value) || 3)}
                className="w-full sm:w-24 px-2.5 py-1.5 rounded-lg border border-slate-300 text-sm bg-white"
              />
            </div>
          </div>
        </div>

        <button
          onClick={handleStartRun}
          disabled={agentRunning}
          className="w-full sm:w-auto justify-center inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold bg-gradient-to-r from-indigo-600 to-violet-600 text-white hover:from-indigo-700 hover:to-violet-700 disabled:opacity-50 cursor-pointer shadow-sm transition-all"
        >
          <Play className="w-4 h-4" />
          {agentRunning ? "AI Thinking & Applying..." : "Start Autonomous Run"}
        </button>
      </div>

      {statusMsg && (
        <div className="p-3 rounded-lg bg-indigo-50 border border-indigo-200 text-xs text-indigo-800">{statusMsg}</div>
      )}

      {/* Pending Screening Questions Inbox */}
      {questions.length > 0 && (
        <div className="bg-amber-50 rounded-xl border border-amber-200 p-5 space-y-4">
          <div className="flex items-center gap-2">
            <HelpCircle className="w-5 h-5 text-amber-600" />
            <h2 className="text-sm font-semibold text-amber-900">
              Action Required — Screening Questions ({questions.length})
            </h2>
          </div>
          <div className="space-y-3">
            {questions.map((q) => (
              <div key={q.id} className="bg-white rounded-lg border border-amber-200 p-4 space-y-3">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <div className="text-xs text-slate-500">
                      {q.job_title || `Job #${q.job_id}`} {q.company ? `at ${q.company}` : ""}
                    </div>
                    <div className="text-sm font-medium text-slate-900 mt-0.5">{q.question_text}</div>
                  </div>
                  <button
                    onClick={() => handleSkipQuestion(q.id)}
                    disabled={busyQId === q.id}
                    className="text-xs text-slate-500 hover:text-slate-800 cursor-pointer"
                  >
                    Skip
                  </button>
                </div>

                {q.options && q.options.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {q.options.map((opt, idx) => {
                      const label = typeof opt === "string" ? opt : opt.label || opt.value || "";
                      return (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => setAnswers((prev) => ({ ...prev, [q.id]: label }))}
                          className={`px-2.5 py-1 rounded-md text-xs border cursor-pointer ${
                            answers[q.id] === label
                              ? "bg-indigo-50 border-indigo-400 text-indigo-700 font-medium"
                              : "bg-slate-50 border-slate-200 text-slate-700 hover:bg-slate-100"
                          }`}
                        >
                          {label}
                        </button>
                      );
                    })}
                  </div>
                )}

                <div className="flex items-center gap-2">
                  <input
                    type="text"
                    value={answers[q.id] || ""}
                    onChange={(e) => setAnswers((prev) => ({ ...prev, [q.id]: e.target.value }))}
                    placeholder="Type your answer (cached for future runs)..."
                    className="flex-1 px-3 py-1.5 rounded-lg border border-slate-300 text-sm bg-white"
                  />
                  <button
                    onClick={() => handleAnswerQuestion(q)}
                    disabled={busyQId === q.id || !(answers[q.id] || "").trim()}
                    className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
                  >
                    <Send className="w-3.5 h-3.5" />
                    Save & Apply
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Live AI Thinking Stream */}
      <div className="bg-white rounded-xl border border-slate-200/80 overflow-hidden shadow-xs">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Bot className="w-4 h-4 text-indigo-600" />
            <h2 className="text-sm font-semibold text-slate-900">AI Thinking &amp; Live Search Feed</h2>
          </div>
          {agentRunning && (
            <span className="inline-flex items-center gap-1.5 text-xs font-medium text-indigo-600">
              <Sparkles className="w-3.5 h-3.5 animate-pulse" />
              Live
            </span>
          )}
        </div>

        {/* Planned Queries Progress */}
        {latestPlan.length > 0 && (
          <div className="px-5 py-3 border-b border-slate-200 bg-white space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              AI Planned Search Queries ({latestPlan.length})
            </div>
            <div className="flex flex-wrap gap-2">
              {latestPlan.map((q, i) => {
                const key = `${q.keyword}||${q.location || ""}`;
                const doneCount = completedKeys.get(key);
                const isSearching = activeSearchKey === key;
                return (
                  <span
                    key={i}
                    className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs border ${
                      isSearching
                        ? "bg-indigo-50 border-indigo-300 text-indigo-700 font-medium animate-pulse"
                        : doneCount !== undefined
                        ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                        : "bg-slate-50 border-slate-200 text-slate-600"
                    }`}
                  >
                    <span>
                      {q.search_type ? (
                        <span className="mr-1 px-1 py-0.2 rounded bg-white/80 text-[10px] font-semibold uppercase text-indigo-700 border border-indigo-200">
                          {q.search_type}
                        </span>
                      ) : null}
                      {q.keyword} · {q.location || "All"} ({q.experience}y)
                    </span>
                    {isSearching && <span className="text-[10px] font-semibold">Searching...</span>}
                    {doneCount !== undefined && (
                      <span className="px-1.5 py-0.2 rounded bg-white text-emerald-700 font-semibold text-[10px]">
                        {doneCount}
                      </span>
                    )}
                  </span>
                );
              })}
            </div>
          </div>
        )}

        {/* Returned Data per Search Query */}
        {searchBatches.length > 0 && (
          <div className="px-5 py-3 border-b border-slate-200 bg-slate-50/70 space-y-3 max-h-80 overflow-y-auto">
            <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-500">
              Live Data Returned by Search
            </div>
            {searchBatches.map((batch, idx) => (
              <div key={idx} className="bg-white rounded-lg border border-slate-200 overflow-hidden">
                <div className="px-3.5 py-2 bg-slate-50 border-b border-slate-200 flex items-center justify-between text-xs">
                  <span className="font-semibold text-slate-800">
                    {batch.searchType && (
                      <span className="mr-1.5 px-1.5 py-0.5 rounded bg-indigo-50 text-indigo-700 text-[10px] font-semibold uppercase">
                        {batch.searchType}
                      </span>
                    )}
                    &ldquo;{batch.keyword}&rdquo; in {batch.location}
                  </span>
                  <span className="text-indigo-700 font-medium">{batch.count} jobs returned</span>
                </div>
                {batch.jobs.length > 0 && (
                  <div className="divide-y divide-slate-100">
                    {batch.jobs.map((job) => (
                      <div key={job.job_id} className="px-3.5 py-2 flex items-center justify-between gap-3 text-xs">
                        <div className="min-w-0">
                          <div className="font-medium text-slate-900 truncate">
                            {job.title} <span className="text-slate-400 font-mono text-[10px]">#{job.job_id}</span>
                          </div>
                          <div className="text-slate-500 truncate">
                            {job.company} · {job.location || "—"} {job.salary ? `· ${job.salary}` : ""}
                          </div>
                        </div>
                        {job.tags && job.tags.length > 0 && (
                          <div className="hidden md:flex flex-wrap gap-1 shrink-0 max-w-xs justify-end">
                            {job.tags.slice(0, 3).map((tag) => (
                              <span key={tag} className="px-1.5 py-0.5 rounded bg-slate-100 text-slate-600 text-[10px]">
                                {tag}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        <div className="p-4 max-h-72 overflow-y-auto space-y-2 bg-slate-50/50">
          {displayedLogs.length === 0 ? (
            <div className="text-xs text-slate-500 text-center py-6">
              Click &ldquo;Start Autonomous Run&rdquo; to watch the AI plan queries, score jobs, and apply.
            </div>
          ) : (
            displayedLogs.map((ev, idx) => (
              <div key={idx} className="flex items-start gap-2.5 text-xs">
                <span className="font-mono text-[11px] text-slate-400 shrink-0 mt-0.5">
                  {ev.ts ? ev.ts.split("T")[1] || ev.ts : ""}
                </span>
                <span
                  className={`px-1.5 py-0.5 rounded text-[10px] font-semibold uppercase shrink-0 ${
                    ev.kind === "applied" || ev.kind === "run_finished"
                      ? "bg-emerald-100 text-emerald-700"
                      : ev.kind === "auth_required" || ev.kind === "apply_failed"
                      ? "bg-rose-100 text-rose-700"
                      : ev.kind === "question_needed" || ev.kind === "skip_summary" || ev.kind === "limit_reached"
                      ? "bg-amber-100 text-amber-800"
                      : ev.kind === "plan_ready" || ev.kind === "searching"
                      ? "bg-indigo-100 text-indigo-700"
                      : ev.kind === "scored" || ev.kind === "qa_auto" || ev.kind === "ai_review"
                      ? "bg-violet-100 text-violet-700"
                      : ev.kind === "jds_loaded"
                      ? "bg-sky-100 text-sky-700"
                      : "bg-slate-200 text-slate-700"
                  }`}
                >
                  {ev.kind}
                </span>
                <span className="text-slate-700 min-w-0 break-words">{ev.message}</span>
              </div>
            ))
          )}
        </div>
      </div>

      {/* Discovered & Scored Jobs */}
      <div className="bg-white rounded-xl border border-slate-200/80 overflow-hidden shadow-xs">
        <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900">Latest Discovered & AI-Scored Jobs ({jobs.length})</h2>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
              <tr>
                <th className="px-4 py-2.5 font-medium">Score</th>
                <th className="px-4 py-2.5 font-medium">Role & Company</th>
                <th className="px-4 py-2.5 font-medium">Location & Salary</th>
                <th className="px-4 py-2.5 font-medium">AI Reason</th>
                <th className="px-4 py-2.5 font-medium text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs.length === 0 ? (
                <tr>
                  <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                    No jobs discovered yet. Start an AI run to find matching roles.
                  </td>
                </tr>
              ) : (
                jobs.slice(0, 50).map((job) => (
                  <tr key={job.job_id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <span
                        className={`inline-flex items-center justify-center w-9 py-0.5 rounded-md font-semibold ${
                          job.ai_score >= 75
                            ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                            : job.ai_score >= 50
                            ? "bg-indigo-50 text-indigo-700 border border-indigo-200"
                            : "bg-slate-100 text-slate-600"
                        }`}
                      >
                        {Math.round(job.ai_score)}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <div className="font-medium text-slate-900">{job.title}</div>
                      <div className="text-slate-500">{job.company}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-600">
                      <div>{job.location || "—"}</div>
                      <div className="text-slate-400">{job.salary || "Not disclosed"}</div>
                    </td>
                    <td className="px-4 py-3 text-slate-600 max-w-xs">{job.score_reason || "—"}</td>
                    <td className="px-4 py-3 text-right">
                      {job.apply_status === "applied" ? (
                        <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Applied
                        </span>
                      ) : (
                        <button
                          onClick={() => handleApplyOne(job.job_id)}
                          disabled={busyJobId === job.job_id}
                          className="px-2.5 py-1 rounded-md bg-white border border-slate-300 text-slate-700 hover:bg-slate-100 font-medium cursor-pointer disabled:opacity-50"
                        >
                          {busyJobId === job.job_id ? "Applying..." : "Apply"}
                        </button>
                      )}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
