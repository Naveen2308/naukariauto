import { Component, type ReactNode, useCallback, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { api, connectEventsSocket } from "./api";
import { Layout } from "./components/Layout";
import { ActivityPage } from "./pages/ActivityPage";
import { AgentPage } from "./pages/AgentPage";
import { ChatPage } from "./pages/ChatPage";
import { DashboardPage } from "./pages/DashboardPage";
import { HistoryPage } from "./pages/HistoryPage";
import { LoginPage } from "./pages/LoginPage";
import { ProfilePage } from "./pages/ProfilePage";
import { SettingsPage } from "./pages/SettingsPage";
import type { AuthStatus, DashboardData, LiveEvent } from "./types";

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="min-h-screen bg-slate-50 flex items-center justify-center p-6">
          <div className="max-w-md w-full bg-white rounded-xl border border-rose-200 p-6 space-y-3">
            <h1 className="text-base font-semibold text-rose-700">UI Error</h1>
            <p className="text-xs text-slate-600 font-mono break-words">{this.state.error.message}</p>
            <button
              onClick={() => window.location.reload()}
              className="px-4 py-2 rounded-lg bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 cursor-pointer"
            >
              Reload Page
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

export function App() {
  const [authStatus, setAuthStatus] = useState<AuthStatus | null>(null);
  const [dashboard, setDashboard] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [backendError, setBackendError] = useState<string>("");
  const [liveEvents, setLiveEvents] = useState<LiveEvent[]>([]);
  const [refreshingProfile, setRefreshingProfile] = useState(false);

  const loadAll = useCallback(async () => {
    setBackendError("");
    try {
      const auth = await api.getAuthStatus();
      setAuthStatus(auth);
      if (auth.user_id) {
        try {
          const dash = await api.getDashboard();
          setDashboard(dash);
        } catch {
          setDashboard(null);
        }
      } else {
        setDashboard(null);
      }
    } catch (err) {
      setBackendError(
        err instanceof Error ? err.message : "Could not connect to backend server on port 8000."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const activeUserId = authStatus?.user_id ?? null;

  useEffect(() => {
    if (!activeUserId) return;
    const disconnect = connectEventsSocket((ev) => {
      setLiveEvents((prev) => [...prev.slice(-80), ev]);
      if (
        !ev.replay &&
        (ev.kind === "applied" ||
          ev.kind === "run_finished" ||
          ev.kind === "question_needed" ||
          ev.kind === "profile_updated" ||
          ev.kind === "auth_required")
      ) {
        void loadAll();
      }
    });
    return disconnect;
  }, [activeUserId, loadAll]);

  async function handleRunAgent() {
    try {
      await api.runAgent({ auto_apply: true });
      await loadAll();
    } catch {
      // handled in UI state
    }
  }

  async function handleRefreshProfile() {
    setRefreshingProfile(true);
    try {
      await api.refreshProfile();
      await loadAll();
    } finally {
      setRefreshingProfile(false);
    }
  }

  async function handleLogout() {
    await api.logout();
    await loadAll();
  }

  if (loading && !authStatus && !backendError) {
    return (
      <div className="min-h-screen bg-slate-50 flex flex-col items-center justify-center gap-4">
        <div className="w-11 h-11 rounded-full border-[3px] border-indigo-200 border-t-indigo-600 animate-spin" />
        <span className="text-sm text-slate-500 font-medium">Starting Naukri Autopilot...</span>
      </div>
    );
  }

  if (backendError && !authStatus) {
    return (
      <div className="min-h-screen bg-gradient-to-br from-slate-50 via-indigo-50/20 to-slate-50 flex items-center justify-center p-6">
        <div className="max-w-md w-full bg-white rounded-2xl border border-slate-200/80 p-8 space-y-4 shadow-lg shadow-slate-200/50 text-center">
          <div className="w-12 h-12 rounded-xl bg-rose-50 text-rose-500 flex items-center justify-center mx-auto mb-2">
            <svg className="w-6 h-6" fill="none" stroke="currentColor" viewBox="0 0 24 24"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 9v2m0 4h.01M5.07 19h13.86c1.5 0 2.47-1.6 1.73-2.88l-6.93-12a2 2 0 00-3.46 0l-6.93 12C2.6 17.4 3.57 19 5.07 19z" /></svg>
          </div>
          <div className="text-lg font-bold text-slate-900">Backend Not Running</div>
          <p className="text-sm text-slate-500">{backendError}</p>
          <div className="rounded-xl bg-slate-50 border border-slate-200/80 p-3.5 text-xs font-mono text-slate-700 text-left">
            .\env\Scripts\python.exe -m src.api.server
          </div>
          <button
            onClick={() => {
              setLoading(true);
              void loadAll();
            }}
            className="w-full py-2.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 text-white text-sm font-semibold hover:from-indigo-700 hover:to-violet-700 cursor-pointer shadow-sm transition-all"
          >
            Retry Connection
          </button>
        </div>
      </div>
    );
  }

  const appliedToday = dashboard?.stats.applied_today ?? 0;
  const dailyLimit = dashboard?.limits.daily_limit ?? 50;
  const pendingQuestions = dashboard?.stats.pending_questions ?? 0;
  const agentRunning = dashboard?.scheduler.job_search.running ?? false;

  return (
    <ErrorBoundary>
      <BrowserRouter>
        <Routes>
          <Route
            path="/login"
            element={<LoginPage authStatus={authStatus} onAuthenticated={loadAll} />}
          />

          <Route
            element={
              <Layout
                auth={authStatus}
                appliedToday={appliedToday}
                dailyLimit={dailyLimit}
                pendingQuestions={pendingQuestions}
                agentRunning={agentRunning}
                onRunAgent={handleRunAgent}
                onLogout={handleLogout}
              />
            }
          >
            <Route
              path="/dashboard"
              element={
                <DashboardPage
                  data={dashboard}
                  loading={loading}
                  onRunAgent={handleRunAgent}
                  onRefreshProfile={handleRefreshProfile}
                  refreshingProfile={refreshingProfile}
                />
              }
            />
            <Route
              path="/chat"
              element={<ChatPage liveEvents={liveEvents} onRefreshDashboard={loadAll} />}
            />
            <Route
              path="/agent"
              element={
                <AgentPage
                  liveEvents={liveEvents}
                  agentRunning={agentRunning}
                  onRefreshDashboard={loadAll}
                />
              }
            />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/qa" element={<ActivityPage />} />
            <Route path="/activity" element={<Navigate to="/history" replace />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/settings" element={<SettingsPage onSettingsSaved={loadAll} />} />
          </Route>

          <Route
            path="*"
            element={<Navigate to={authStatus?.authenticated ? "/dashboard" : "/login"} replace />}
          />
        </Routes>
      </BrowserRouter>
    </ErrorBoundary>
  );
}

export default App;
