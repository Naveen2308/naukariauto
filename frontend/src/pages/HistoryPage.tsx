import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { CheckCircle2, Clock, Search, XCircle } from "lucide-react";
import { api } from "../api";
import type {
  AgentRun,
  AgentRunDetail,
  ApplicationRecord,
  SearchHistoryRecord,
} from "../types";

export function HistoryPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const initialRunId = searchParams.get("run") || "";
  const [tab, setTab] = useState<"runs" | "applications" | "searches">("runs");
  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>(initialRunId);
  const [runDetail, setRunDetail] = useState<AgentRunDetail | null>(null);
  const [applications, setApplications] = useState<ApplicationRecord[]>([]);
  const [searches, setSearches] = useState<SearchHistoryRecord[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>("");
  const [queryFilter, setQueryFilter] = useState("");

  async function load() {
    const [runsRes, appsRes, searchesRes] = await Promise.all([
      api.getAgentRuns(),
      api.getApplications(statusFilter || undefined),
      api.getSearches(),
    ]);
    setRuns(runsRes.runs);
    setApplications(appsRes.applications);
    setSearches(searchesRes.searches);

    if (!selectedRunId && runsRes.runs.length > 0) {
      setSelectedRunId(runsRes.runs[0].id);
    }
  }

  useEffect(() => {
    void load();
  }, [statusFilter]);

  useEffect(() => {
    const qRun = searchParams.get("run");
    if (qRun) {
      setTab("runs");
      setSelectedRunId(qRun);
    }
  }, [searchParams]);

  useEffect(() => {
    if (!selectedRunId) {
      setRunDetail(null);
      return;
    }
    void api
      .getAgentRunDetail(selectedRunId)
      .then((res) => setRunDetail(res.run))
      .catch(() => setRunDetail(null));
  }, [selectedRunId]);

  const filteredApps = applications.filter((a) => {
    if (!queryFilter.trim()) return true;
    const q = queryFilter.toLowerCase();
    return a.title.toLowerCase().includes(q) || a.company.toLowerCase().includes(q);
  });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">History</h1>
        <p className="text-xs sm:text-sm text-slate-500 mt-0.5">
          Complete per-run audit trail, application timestamps, and AI search history.
        </p>
      </div>

      <div className="flex overflow-x-auto gap-1 sm:gap-2 border-b border-slate-200">
        {[
          { id: "runs", label: `Per-Run History (${runs.length})` },
          { id: "applications", label: `Applications (${applications.length})` },
          { id: "searches", label: `Searches (${searches.length})` },
        ].map((t) => (
          <button
            key={t.id}
            onClick={() => setTab(t.id as typeof tab)}
            className={`px-3 sm:px-4 py-2.5 text-xs sm:text-sm font-medium border-b-2 transition-colors cursor-pointer whitespace-nowrap shrink-0 ${
              tab === t.id
                ? "border-indigo-600 text-indigo-700"
                : "border-transparent text-slate-500 hover:text-slate-900"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "runs" && (
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div className="bg-white rounded-xl border border-slate-200 overflow-hidden divide-y divide-slate-100 max-h-[42vh] lg:max-h-[75vh] overflow-y-auto">
            {runs.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-500">No runs recorded yet.</div>
            ) : (
              runs.map((run) => {
                const active = run.id === selectedRunId;
                return (
                  <button
                    key={run.id}
                    type="button"
                    onClick={() => {
                      setSelectedRunId(run.id);
                      setSearchParams({ run: run.id });
                    }}
                    className={`w-full text-left px-4 py-3.5 transition-colors cursor-pointer ${
                      active ? "bg-indigo-50/70 border-l-4 border-indigo-600" : "hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-semibold text-slate-900 capitalize">
                        {run.run_type.replace(/_/g, " ")}
                      </span>
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-medium ${
                          run.status === "completed"
                            ? "bg-emerald-50 text-emerald-700"
                            : run.status === "running"
                            ? "bg-indigo-100 text-indigo-700"
                            : "bg-rose-50 text-rose-700"
                        }`}
                      >
                        {run.status}
                      </span>
                    </div>
                    <div className="text-xs text-slate-600 mt-1 line-clamp-2">{run.summary || "In progress..."}</div>
                    <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400">
                      <span>{run.started_at}</span>
                      <span>
                        F:{run.jobs_found} · A:{run.jobs_applied} · E:{run.jobs_failed}
                      </span>
                    </div>
                  </button>
                );
              })
            )}
          </div>

          <div className="lg:col-span-2 space-y-4">
            {!runDetail ? (
              <div className="bg-white rounded-xl border border-slate-200 p-8 text-center text-xs text-slate-500">
                Select a run on the left to view its full timeline, searches, and applied jobs.
              </div>
            ) : (
              <>
                <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h2 className="text-sm font-semibold text-slate-900 capitalize">
                        {runDetail.run_type.replace(/_/g, " ")}{" "}
                        <span className="font-mono text-xs text-slate-400">#{runDetail.id}</span>
                      </h2>
                      <p className="text-xs text-slate-600 mt-0.5">{runDetail.summary}</p>
                    </div>
                    <span
                      className={`px-2.5 py-1 rounded-full text-xs font-medium ${
                        runDetail.status === "completed"
                          ? "bg-emerald-50 text-emerald-700"
                          : runDetail.status === "running"
                          ? "bg-indigo-50 text-indigo-700"
                          : "bg-rose-50 text-rose-700"
                      }`}
                    >
                      {runDetail.status}
                    </span>
                  </div>

                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 pt-2 border-t border-slate-100 text-xs">
                    <div>
                      <div className="text-slate-400">Started</div>
                      <div className="font-medium text-slate-800">{runDetail.started_at}</div>
                    </div>
                    <div>
                      <div className="text-slate-400">Finished</div>
                      <div className="font-medium text-slate-800">{runDetail.finished_at || "Running"}</div>
                    </div>
                    <div>
                      <div className="text-slate-400">Found / Skipped</div>
                      <div className="font-medium text-slate-800">
                        {runDetail.jobs_found} / {runDetail.jobs_skipped}
                      </div>
                    </div>
                    <div>
                      <div className="text-slate-400">Applied / Failed</div>
                      <div className="font-medium text-emerald-700">
                        {runDetail.jobs_applied}{" "}
                        <span className="text-rose-600">/ {runDetail.jobs_failed}</span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
                  <div className="px-4 py-3 border-b border-slate-200 text-xs font-semibold text-slate-900">
                    Jobs Applied / Attempted in This Run ({runDetail.applications.length})
                  </div>
                  {runDetail.applications.length === 0 ? (
                    <div className="p-4 text-xs text-slate-500">No applications attempted in this run.</div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-left text-xs">
                        <thead className="bg-slate-50 border-b border-slate-200 text-slate-500">
                          <tr>
                            <th className="px-4 py-2 font-medium">Status</th>
                            <th className="px-4 py-2 font-medium">Role &amp; Company</th>
                            <th className="px-4 py-2 font-medium">Score</th>
                            <th className="px-4 py-2 font-medium">Applied At</th>
                            <th className="px-4 py-2 font-medium">Note</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-slate-100">
                          {runDetail.applications.map((app) => (
                            <tr key={app.id}>
                              <td className="px-4 py-2.5">
                                {app.status === "applied" ? (
                                  <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                                    <CheckCircle2 className="w-3.5 h-3.5" /> Applied
                                  </span>
                                ) : (
                                  <span className="inline-flex items-center gap-1 text-rose-600 font-medium">
                                    <XCircle className="w-3.5 h-3.5" /> {app.status}
                                  </span>
                                )}
                              </td>
                              <td className="px-4 py-2.5">
                                <div className="font-medium text-slate-900">{app.title}</div>
                                <div className="text-slate-500">{app.company || app.job_id}</div>
                              </td>
                              <td className="px-4 py-2.5 font-semibold text-slate-700">
                                {app.ai_score > 0 ? Math.round(app.ai_score) : "—"}
                              </td>
                              <td className="px-4 py-2.5 text-slate-600 whitespace-nowrap">
                                <span className="inline-flex items-center gap-1">
                                  <Clock className="w-3 h-3 text-slate-400" />
                                  {app.applied_at}
                                </span>
                              </td>
                              <td className="px-4 py-2.5 text-slate-500 max-w-xs truncate">
                                {app.error_message || app.score_reason || "—"}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>

                {(runDetail.searches.length > 0 || runDetail.questions.length > 0) && (
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-2">
                      <div className="text-xs font-semibold text-slate-900">
                        Searches ({runDetail.searches.length})
                      </div>
                      <div className="space-y-1.5 text-xs">
                        {runDetail.searches.map((s) => (
                          <div key={s.id} className="flex items-center justify-between gap-2 text-slate-600">
                            <span className="truncate">
                              {s.query} · {s.location || "All"}
                            </span>
                            <span className="font-semibold text-indigo-700 shrink-0">{s.results_count} jobs</span>
                          </div>
                        ))}
                      </div>
                    </div>

                    <div className="bg-white rounded-xl border border-slate-200 p-4 space-y-2">
                      <div className="text-xs font-semibold text-slate-900">
                        Screening Questions ({runDetail.questions.length})
                      </div>
                      {runDetail.questions.length === 0 ? (
                        <div className="text-xs text-slate-400">None asked to user in this run.</div>
                      ) : (
                        <div className="space-y-2 text-xs">
                          {runDetail.questions.map((q) => (
                            <div key={q.id} className="rounded bg-slate-50 border border-slate-200 p-2">
                              <div className="font-medium text-slate-800">{q.question_text}</div>
                              <div className="text-slate-500 mt-0.5">
                                {q.answer ? `Answer: ${q.answer}` : `Status: ${q.status}`}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </div>
                )}

                <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
                  <div className="px-4 py-3 border-b border-slate-200 text-xs font-semibold text-slate-900">
                    Step-by-Step Timeline ({runDetail.logs.length} events)
                  </div>
                  <div className="p-4 max-h-72 overflow-y-auto space-y-2 bg-slate-50/50">
                    {runDetail.logs.length === 0 ? (
                      <div className="text-xs text-slate-400">No detailed logs recorded.</div>
                    ) : (
                      runDetail.logs.map((ev, i) => (
                        <div key={i} className="flex items-start gap-2.5 text-xs">
                          <span className="font-mono text-[11px] text-slate-400 shrink-0 mt-0.5">
                            {ev.ts ? (ev.ts.split("T")[1] || ev.ts.split(" ")[1] || ev.ts) : ""}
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
                          <span className="text-slate-700 leading-relaxed min-w-0 break-words">{ev.message}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {tab === "applications" && (
        <div className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="relative flex-1 w-full sm:max-w-sm">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                value={queryFilter}
                onChange={(e) => setQueryFilter(e.target.value)}
                placeholder="Filter by role or company..."
                className="w-full pl-9 pr-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
              />
            </div>

            <div className="flex items-center gap-1.5">
              {[
                { val: "", label: "All" },
                { val: "applied", label: "Applied" },
                { val: "failed", label: "Failed" },
              ].map((opt) => (
                <button
                  key={opt.val}
                  onClick={() => setStatusFilter(opt.val)}
                  className={`px-3 py-1.5 rounded-lg text-xs font-medium border cursor-pointer ${
                    statusFilter === opt.val
                      ? "bg-indigo-50 border-indigo-300 text-indigo-700"
                      : "bg-white border-slate-200 text-slate-600 hover:bg-slate-50"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>

          <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[640px] text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium">Job Title &amp; Company</th>
                    <th className="px-4 py-2.5 font-medium">Score</th>
                    <th className="px-4 py-2.5 font-medium">Applied At</th>
                    <th className="px-4 py-2.5 font-medium">Run / Notes</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {filteredApps.length === 0 ? (
                    <tr>
                      <td colSpan={5} className="px-4 py-8 text-center text-slate-500">
                        No applications match your filter.
                      </td>
                    </tr>
                  ) : (
                    filteredApps.map((app) => (
                      <tr key={app.id} className="hover:bg-slate-50/70">
                        <td className="px-4 py-3">
                          {app.status === "applied" ? (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 font-medium">
                              <CheckCircle2 className="w-3.5 h-3.5" />
                              Applied
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-rose-50 text-rose-700 font-medium">
                              <XCircle className="w-3.5 h-3.5" />
                              {app.status}
                            </span>
                          )}
                        </td>
                        <td className="px-4 py-3">
                          <div className="font-medium text-slate-900">{app.title}</div>
                          <div className="text-slate-500">
                            {app.company || `ID: ${app.job_id}`} {app.location ? `· ${app.location}` : ""}
                          </div>
                        </td>
                        <td className="px-4 py-3 font-semibold text-slate-700">
                          {app.ai_score > 0 ? Math.round(app.ai_score) : "—"}
                        </td>
                        <td className="px-4 py-3 text-slate-500">{app.applied_at}</td>
                        <td className="px-4 py-3 text-slate-500 max-w-xs truncate">
                          {app.run_id ? (
                            <button
                              type="button"
                              onClick={() => {
                                setTab("runs");
                                setSelectedRunId(app.run_id!);
                                setSearchParams({ run: app.run_id! });
                              }}
                              className="text-indigo-600 hover:underline font-mono mr-2 cursor-pointer"
                            >
                              #{app.run_id}
                            </button>
                          ) : null}
                          {app.error_message || app.score_reason || "—"}
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === "searches" && (
        <div className="bg-white rounded-xl border border-slate-200 overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full min-w-[540px] text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Keyword Query</th>
                  <th className="px-4 py-2.5 font-medium">Location</th>
                  <th className="px-4 py-2.5 font-medium">New Jobs Found</th>
                  <th className="px-4 py-2.5 font-medium">Searched At</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {searches.length === 0 ? (
                  <tr>
                    <td colSpan={4} className="px-4 py-8 text-center text-slate-500">
                      No search history yet.
                    </td>
                  </tr>
                ) : (
                  searches.map((s) => (
                    <tr key={s.id} className="hover:bg-slate-50/70">
                      <td className="px-4 py-3 font-medium text-slate-900">{s.query}</td>
                      <td className="px-4 py-3 text-slate-600">{s.location || "All"}</td>
                      <td className="px-4 py-3 font-semibold text-indigo-700">{s.results_count}</td>
                      <td className="px-4 py-3 text-slate-500">{s.searched_at}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

