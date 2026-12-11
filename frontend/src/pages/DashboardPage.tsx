import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Clock,
  Crosshair,
  RefreshCw,
  Sparkles,
  TrendingUp,
  XCircle,
  Zap,
} from "lucide-react";
import type { DashboardData } from "../types";

interface DashboardPageProps {
  data: DashboardData | null;
  loading: boolean;
  onRunAgent: () => void;
  onRefreshProfile: () => void;
  refreshingProfile: boolean;
}

function formatTime(iso: string | null | undefined) {
  if (!iso) return "Not scheduled";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString();
}

export function DashboardPage({
  data,
  loading,
  onRunAgent,
  onRefreshProfile,
  refreshingProfile,
}: DashboardPageProps) {
  if (loading && !data) {
    return (
      <div className="flex flex-col items-center justify-center py-20 gap-3">
        <div className="w-10 h-10 rounded-full border-2 border-indigo-200 border-t-indigo-600 animate-spin" />
        <span className="text-sm text-slate-500">Loading Command Center...</span>
      </div>
    );
  }
  if (!data) {
    return <div className="text-sm text-rose-600 py-12 text-center">Could not load dashboard data.</div>;
  }

  const { stats, limits, user_data, scheduler, recent_runs, recent_applications, pending_questions, auth } = data;
  const searchSched = scheduler.job_search;
  const profileSched = scheduler.profile_update;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 sm:gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Command Center</h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-0.5">
            AI-powered job search, scoring, auto-apply &amp; profile optimization
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 sm:gap-2.5 w-full sm:w-auto">
          <button
            onClick={onRefreshProfile}
            disabled={refreshingProfile || profileSched.running || !auth.authenticated}
            className="flex-1 sm:flex-initial justify-center inline-flex items-center gap-2 px-3.5 sm:px-4 py-2 sm:py-2.5 rounded-xl text-xs sm:text-sm font-medium bg-white text-slate-700 border border-slate-200/80 hover:bg-slate-50 hover:border-slate-300 disabled:opacity-50 cursor-pointer transition-all shadow-xs"
          >
            <RefreshCw className={`w-4 h-4 ${refreshingProfile ? "animate-spin" : ""}`} />
            {refreshingProfile ? "Refreshing..." : "Refresh Profile"}
          </button>
          <button
            onClick={onRunAgent}
            disabled={searchSched.running || !auth.authenticated}
            className="flex-1 sm:flex-initial justify-center inline-flex items-center gap-2 px-4 sm:px-5 py-2 sm:py-2.5 rounded-xl text-xs sm:text-sm font-semibold bg-gradient-to-r from-indigo-600 to-violet-600 text-white hover:from-indigo-700 hover:to-violet-700 disabled:opacity-50 cursor-pointer shadow-sm transition-all"
          >
            <Bot className="w-4 h-4" />
            {searchSched.running ? "Agent Running..." : "Run AI Agent"}
          </button>
        </div>
      </div>

      {/* Auth Warning */}
      {!auth.authenticated && (
        <div className="rounded-xl bg-gradient-to-r from-rose-50 to-rose-100/50 border border-rose-200/60 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-4 animate-fadeIn">
          <div className="flex items-center gap-3 text-rose-800 text-xs sm:text-sm">
            <div className="w-9 h-9 rounded-lg bg-rose-100 flex items-center justify-center shrink-0">
              <AlertTriangle className="w-5 h-5 text-rose-600" />
            </div>
            <span>
              Your Naukri session has expired. All scheduled &amp; manual runs are paused until you reconnect.
            </span>
          </div>
          <Link
            to="/login"
            className="w-full sm:w-auto text-center px-4 py-2 rounded-xl bg-rose-600 text-white text-xs font-semibold hover:bg-rose-700 shrink-0 shadow-sm transition-all"
          >
            Reconnect
          </Link>
        </div>
      )}

      {/* Pending Questions */}
      {pending_questions.length > 0 && (
        <div className="rounded-xl bg-gradient-to-r from-amber-50 to-orange-50/50 border border-amber-200/60 p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-4 animate-fadeIn">
          <div className="flex items-center gap-3 text-amber-900 text-xs sm:text-sm">
            <div className="w-9 h-9 rounded-lg bg-amber-100 flex items-center justify-center shrink-0">
              <Zap className="w-5 h-5 text-amber-600" />
            </div>
            <span>
              <strong>{pending_questions.length}</strong> screening question{pending_questions.length > 1 ? "s" : ""} need
              your input. Answer once and the AI caches it forever.
            </span>
          </div>
          <Link
            to="/agent"
            className="w-full sm:w-auto justify-center inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-amber-600 text-white text-xs font-semibold hover:bg-amber-700 shrink-0 shadow-sm transition-all"
          >
            Answer Now <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4 stagger-children">
        <div className="kpi-indigo rounded-xl border p-5 transition-all hover:shadow-md">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[11px] font-semibold text-indigo-600/80 uppercase tracking-wider">Applied Today</span>
            <div className="w-8 h-8 rounded-lg bg-indigo-100 flex items-center justify-center">
              <Crosshair className="w-4 h-4 text-indigo-600" />
            </div>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-bold text-slate-900">{stats.applied_today}</span>
            <span className="text-sm text-slate-500">/ {limits.daily_limit}</span>
          </div>
          <div className="mt-2 h-1.5 w-full bg-indigo-200/50 rounded-full overflow-hidden">
            <div
              className="h-full bg-gradient-to-r from-indigo-500 to-violet-500 rounded-full transition-all duration-500"
              style={{ width: `${Math.min(100, (stats.applied_today / Math.max(1, limits.daily_limit)) * 100)}%` }}
            />
          </div>
        </div>

        <div className="kpi-emerald rounded-xl border p-5 transition-all hover:shadow-md">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[11px] font-semibold text-emerald-600/80 uppercase tracking-wider">Total Applied</span>
            <div className="w-8 h-8 rounded-lg bg-emerald-100 flex items-center justify-center">
              <TrendingUp className="w-4 h-4 text-emerald-600" />
            </div>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-bold text-slate-900">{stats.total_applied}</span>
            <span className="text-sm text-slate-500">{stats.total_failed > 0 ? `(${stats.total_failed} failed)` : "all time"}</span>
          </div>
          <div className="text-xs text-emerald-700/70 mt-1 font-medium">{stats.total_discovered} jobs indexed</div>
        </div>

        <div className="kpi-amber rounded-xl border p-5 transition-all hover:shadow-md">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[11px] font-semibold text-amber-600/80 uppercase tracking-wider">Profile Score</span>
            <div className="w-8 h-8 rounded-lg bg-amber-100 flex items-center justify-center">
              <Sparkles className="w-4 h-4 text-amber-600" />
            </div>
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-3xl font-bold text-slate-900">{user_data.profile_score || 0}</span>
            <span className="text-sm text-slate-500">/ 100</span>
          </div>
          <div className="text-xs text-amber-700/70 mt-1 font-medium truncate">
            {user_data.name || "Not synced"} · {user_data.current_designation || "—"}
          </div>
        </div>

        <div className="kpi-rose rounded-xl border p-5 transition-all hover:shadow-md">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[11px] font-semibold text-rose-600/80 uppercase tracking-wider">Action Needed</span>
            <div className="w-8 h-8 rounded-lg bg-rose-100 flex items-center justify-center">
              <Zap className="w-4 h-4 text-rose-600" />
            </div>
          </div>
          <div className="flex items-baseline gap-2">
            <span className={`text-3xl font-bold ${stats.pending_questions > 0 ? "text-rose-600" : "text-slate-900"}`}>
              {stats.pending_questions}
            </span>
            <span className="text-sm text-slate-500">pending</span>
          </div>
          <div className="text-xs mt-1">
            <Link to="/qa" className="text-rose-600 hover:text-rose-700 font-semibold hover:underline">
              Manage Q&A Memory &rarr;
            </Link>
          </div>
        </div>
      </div>

      {/* Scheduler Summary */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-white rounded-xl border border-slate-200/80 p-5 flex flex-col justify-between shadow-xs hover:shadow-sm transition-shadow">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-indigo-50 flex items-center justify-center">
                  <Bot className="w-4 h-4 text-indigo-600" />
                </div>
                <h2 className="text-sm font-bold text-slate-900">Auto Search & Apply</h2>
              </div>
              <span
                className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold ${
                  searchSched.running
                    ? "bg-indigo-100 text-indigo-700 animate-pulse"
                    : searchSched.enabled
                    ? "bg-emerald-50 text-emerald-700 border border-emerald-200/60"
                    : "bg-slate-100 text-slate-500"
                }`}
              >
                {searchSched.running ? "Running" : searchSched.enabled ? "Active" : "Paused"}
              </span>
            </div>
            <div className="space-y-2 text-xs text-slate-600">
              <div className="flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-slate-400" />
                Next: <span className="font-semibold text-slate-800">{formatTime(searchSched.next_run_at)}</span>
              </div>
              <div>
                <span className="font-semibold text-slate-800">
                  {searchSched.config.mode === "daily"
                    ? `Daily at ${searchSched.config.daily_time}`
                    : `Every ${searchSched.config.interval_minutes} min`}
                </span>{" "}
                · Max {searchSched.config.max_applies_per_run} applies/run
              </div>
              {searchSched.last_summary && (
                <div className="text-slate-400 italic">Last: {searchSched.last_summary}</div>
              )}
            </div>
          </div>
          <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
            <Link to="/agent" className="text-indigo-600 font-semibold hover:underline">
              Live Agent Console
            </Link>
            <Link to="/settings" className="text-slate-500 hover:text-slate-700 font-medium">
              Settings &rarr;
            </Link>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200/80 p-5 flex flex-col justify-between shadow-xs hover:shadow-sm transition-shadow">
          <div>
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-lg bg-violet-50 flex items-center justify-center">
                  <Sparkles className="w-4 h-4 text-violet-600" />
                </div>
                <h2 className="text-sm font-bold text-slate-900">Auto Profile Update</h2>
              </div>
              <span
                className={`px-2.5 py-1 rounded-lg text-[11px] font-semibold ${
                  profileSched.running
                    ? "bg-violet-100 text-violet-700 animate-pulse"
                    : profileSched.enabled
                    ? "bg-emerald-50 text-emerald-700 border border-emerald-200/60"
                    : "bg-slate-100 text-slate-500"
                }`}
              >
                {profileSched.running ? "Updating" : profileSched.enabled ? "Active" : "Paused"}
              </span>
            </div>
            <div className="space-y-2 text-xs text-slate-600">
              <div className="flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-slate-400" />
                Next: <span className="font-semibold text-slate-800">{formatTime(profileSched.next_run_at)}</span>
              </div>
              <div>
                Strategy:{" "}
                <span className="font-semibold text-slate-800">
                  {profileSched.config.headline_mode === "ai_refresh" ? "AI-Optimized Headline" : "Touch Existing"}
                </span>{" "}
                ·{" "}
                {profileSched.config.mode === "daily"
                  ? `Daily at ${profileSched.config.daily_time}`
                  : `Every ${profileSched.config.interval_minutes} min`}
              </div>
              {stats.last_profile_update && (
                <div className="text-slate-400 italic">
                  Last: {stats.last_profile_update.updated_at} ({stats.last_profile_update.status})
                </div>
              )}
            </div>
          </div>
          <div className="mt-4 pt-3 border-t border-slate-100 flex items-center justify-between text-xs">
            <Link to="/profile" className="text-violet-600 font-semibold hover:underline">
              Profile & Booster
            </Link>
            <Link to="/settings" className="text-slate-500 hover:text-slate-700 font-medium">
              Settings &rarr;
            </Link>
          </div>
        </div>
      </div>

      {/* Recent Runs & Applications */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-white rounded-xl border border-slate-200/80 overflow-hidden shadow-xs">
          <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900">Recent AI Runs</h3>
            <Link to="/history" className="text-xs text-indigo-600 font-semibold hover:underline">
              View all &rarr;
            </Link>
          </div>
          <div className="divide-y divide-slate-50">
            {recent_runs.length === 0 ? (
              <div className="p-8 text-xs text-slate-400 text-center">
                No autonomous runs yet. Click "Run AI Agent" to start.
              </div>
            ) : (
              recent_runs.slice(0, 5).map((run) => (
                <Link
                  key={run.id}
                  to={`/history?run=${encodeURIComponent(run.id)}`}
                  className="px-5 py-3.5 flex items-start justify-between gap-3 hover:bg-slate-50/70 transition-colors group"
                >
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-800 capitalize group-hover:text-indigo-700 transition-colors">
                      {run.run_type.replace(/_/g, " ")}
                    </div>
                    <div className="text-xs text-slate-500 truncate mt-0.5">{run.summary || "In progress..."}</div>
                    <div className="text-[11px] text-slate-400 mt-1 flex items-center gap-3">
                      <span>{run.started_at}</span>
                      <span className="font-medium">
                        F:{run.jobs_found} A:{run.jobs_applied} E:{run.jobs_failed}
                      </span>
                    </div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-lg text-[10px] font-semibold shrink-0 ${
                      run.status === "completed"
                        ? "bg-emerald-50 text-emerald-700"
                        : run.status === "running"
                        ? "bg-indigo-50 text-indigo-700"
                        : "bg-rose-50 text-rose-700"
                    }`}
                  >
                    {run.status}
                  </span>
                </Link>
              ))
            )}
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200/80 overflow-hidden shadow-xs">
          <div className="px-5 py-4 border-b border-slate-100 flex items-center justify-between">
            <h3 className="text-sm font-bold text-slate-900">Recent Applications</h3>
            <Link to="/history" className="text-xs text-indigo-600 font-semibold hover:underline">
              Full history &rarr;
            </Link>
          </div>
          <div className="divide-y divide-slate-50">
            {recent_applications.length === 0 ? (
              <div className="p-8 text-xs text-slate-400 text-center">
                No applications submitted yet.
              </div>
            ) : (
              recent_applications.slice(0, 5).map((app) => (
                <div key={app.id} className="px-5 py-3.5 flex items-center justify-between gap-3 hover:bg-slate-50/50 transition-colors">
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-slate-800 truncate">{app.title}</div>
                    <div className="text-xs text-slate-500 truncate mt-0.5">
                      {app.company || "Naukri"} {app.location ? `· ${app.location}` : ""}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {app.ai_score > 0 && (
                      <span className="text-[11px] font-bold px-2 py-0.5 rounded-lg bg-indigo-50 text-indigo-700">
                        {Math.round(app.ai_score)}
                      </span>
                    )}
                    {app.status === "applied" ? (
                      <CheckCircle2 className="w-4 h-4 text-emerald-500" />
                    ) : (
                      <XCircle className="w-4 h-4 text-rose-400" />
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
