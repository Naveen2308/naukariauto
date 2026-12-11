import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  BookOpenCheck,
  Bot,
  ChevronRight,
  History,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Play,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  UserCircle,
  X,
  Zap,
} from "lucide-react";
import type { AuthStatus } from "../types";

interface LayoutProps {
  auth: AuthStatus | null;
  appliedToday: number;
  dailyLimit: number;
  pendingQuestions: number;
  agentRunning: boolean;
  onRunAgent: () => void;
  onLogout: () => void;
}

const navItems = [
  { to: "/dashboard", label: "Command Center", shortLabel: "Home", icon: LayoutDashboard },
  { to: "/chat", label: "AI Chat", shortLabel: "Chat", icon: MessageSquare },
  { to: "/agent", label: "Live AI Agent", shortLabel: "Agent", icon: Bot },
  { to: "/history", label: "History", shortLabel: "History", icon: History },
  { to: "/qa", label: "Q&A Memory", shortLabel: "Q&A", icon: BookOpenCheck },
  { to: "/profile", label: "Profile & Booster", shortLabel: "Profile", icon: UserCircle },
  { to: "/settings", label: "Settings & Schedulers", shortLabel: "Settings", icon: Settings },
];

const mobileBottomItems = [navItems[0], navItems[1], navItems[2], navItems[3], navItems[6]];

export function Layout({
  auth,
  appliedToday,
  dailyLimit,
  pendingQuestions,
  agentRunning,
  onRunAgent,
  onLogout,
}: LayoutProps) {
  const navigate = useNavigate();
  const location = useLocation();
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const quotaPct = Math.min(100, (appliedToday / Math.max(1, dailyLimit)) * 100);

  useEffect(() => {
    setMobileMenuOpen(false);
  }, [location.pathname]);

  function renderSidebarInner(showClose: boolean) {
    return (
      <>
        <div className="flex-1 overflow-y-auto">
          {/* Logo */}
          <div className="h-16 px-5 border-b border-slate-100 flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0">
              <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white flex items-center justify-center font-bold text-sm shadow-sm shrink-0">
                NA
              </div>
              <div className="min-w-0">
                <div className="text-sm font-bold text-slate-900 leading-tight tracking-tight truncate">Naukri Autopilot</div>
                <div className="text-[11px] text-slate-400 font-medium">AI Job Automation</div>
              </div>
            </div>
            {showClose && (
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 cursor-pointer"
                aria-label="Close navigation menu"
              >
                <X className="w-5 h-5" />
              </button>
            )}
          </div>

          {/* Navigation */}
          <nav className="p-3 space-y-0.5">
            {navItems.map((item) => {
              const Icon = item.icon;
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={() => setMobileMenuOpen(false)}
                  className={({ isActive }) =>
                    `nav-item flex items-center justify-between px-3 py-2.5 rounded-xl text-[13px] font-medium transition-all ${
                      isActive
                        ? "active bg-indigo-50/80 text-indigo-700 shadow-xs shadow-indigo-100"
                        : "text-slate-500 hover:bg-slate-50 hover:text-slate-800"
                    }`
                  }
                >
                  {({ isActive }) => (
                    <>
                      <span className="flex items-center gap-2.5">
                        <Icon className={`w-[18px] h-[18px] ${isActive ? "text-indigo-600" : ""}`} />
                        {item.label}
                      </span>
                      {item.to === "/agent" && pendingQuestions > 0 ? (
                        <span className="min-w-[20px] h-5 px-1.5 flex items-center justify-center text-[10px] font-bold rounded-full bg-amber-400 text-white animate-pulse">
                          {pendingQuestions}
                        </span>
                      ) : isActive ? (
                        <ChevronRight className="w-3.5 h-3.5 text-indigo-400" />
                      ) : null}
                    </>
                  )}
                </NavLink>
              );
            })}
          </nav>
        </div>

        {/* Bottom Section — pinned */}
        <div className="shrink-0 p-4 space-y-3 border-t border-slate-100">
          {/* Quota Card */}
          <div className="rounded-xl bg-gradient-to-br from-slate-50 to-slate-100/80 border border-slate-200/80 p-3.5">
            <div className="flex items-center justify-between mb-2">
              <span className="text-[11px] font-semibold text-slate-500 uppercase tracking-wider">Daily Quota</span>
              <span className={`text-xs font-bold ${quotaPct >= 90 ? "text-rose-600" : quotaPct >= 60 ? "text-amber-600" : "text-indigo-600"}`}>
                {appliedToday}/{dailyLimit}
              </span>
            </div>
            <div className="h-2 w-full bg-slate-200/80 rounded-full overflow-hidden">
              <div
                className={`h-full rounded-full transition-all duration-500 ${
                  quotaPct >= 90
                    ? "bg-gradient-to-r from-rose-400 to-rose-500"
                    : quotaPct >= 60
                    ? "bg-gradient-to-r from-amber-400 to-amber-500"
                    : "bg-gradient-to-r from-indigo-500 to-violet-500"
                }`}
                style={{ width: `${quotaPct}%` }}
              />
            </div>
            <div className="text-[10px] text-slate-400 mt-1.5">
              {dailyLimit - appliedToday > 0
                ? `${dailyLimit - appliedToday} remaining today`
                : "Daily limit reached"}
            </div>
          </div>

          <button
            onClick={() => {
              setMobileMenuOpen(false);
              navigate("/login");
            }}
            className="w-full flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50 rounded-xl border border-slate-200/80 transition-all cursor-pointer"
          >
            Switch / Add Account
          </button>
          <button
            onClick={() => {
              setMobileMenuOpen(false);
              onLogout();
            }}
            className="w-full flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-medium text-slate-500 hover:text-rose-600 hover:bg-rose-50 rounded-xl border border-slate-200/80 transition-all cursor-pointer"
          >
            <LogOut className="w-3.5 h-3.5" />
            Sign Out
          </button>
        </div>
      </>
    );
  }

  return (
    <div className="h-[100dvh] bg-slate-50 text-slate-900 flex overflow-hidden">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex w-[260px] shrink-0 bg-white border-r border-slate-200/80 flex-col h-full">
        {renderSidebarInner(false)}
      </aside>

      {/* Mobile Slide-Over Drawer */}
      {mobileMenuOpen && (
        <div className="fixed inset-0 z-50 lg:hidden flex">
          <div
            className="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px]"
            onClick={() => setMobileMenuOpen(false)}
          />
          <aside className="relative z-10 w-[280px] max-w-[85vw] bg-white border-r border-slate-200 flex flex-col h-full shadow-2xl animate-fadeIn">
            {renderSidebarInner(true)}
          </aside>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0 h-full">
        {/* Header */}
        <header className="h-14 sm:h-16 shrink-0 bg-white/85 backdrop-blur-sm border-b border-slate-200/60 px-3 sm:px-6 flex items-center justify-between gap-2 sm:gap-4 sticky top-0 z-30">
          <div className="flex items-center gap-2 sm:gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setMobileMenuOpen(true)}
              className="lg:hidden relative p-2 -ml-1 rounded-lg text-slate-600 hover:bg-slate-100 cursor-pointer shrink-0"
              aria-label="Open navigation menu"
            >
              <Menu className="w-5 h-5" />
              {pendingQuestions > 0 && (
                <span className="absolute top-1.5 right-1.5 w-2 h-2 rounded-full bg-amber-500" />
              )}
            </button>

            {auth?.authenticated ? (
              <span className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1 sm:py-1.5 rounded-full text-[11px] sm:text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200/60 max-w-[165px] sm:max-w-none truncate">
                <ShieldCheck className="w-3.5 h-3.5 shrink-0" />
                <span className="truncate">
                  <span className="sm:hidden">{auth.username || "Connected"}</span>
                  <span className="hidden sm:inline">Naukri Connected{auth.username ? ` · ${auth.username}` : ""}</span>
                </span>
              </span>
            ) : (
              <button
                onClick={() => navigate("/login")}
                className="inline-flex items-center gap-1.5 px-2.5 sm:px-3 py-1 sm:py-1.5 rounded-full text-[11px] sm:text-xs font-semibold bg-rose-50 text-rose-700 border border-rose-200 hover:bg-rose-100 cursor-pointer animate-pulseGlow shrink-0"
              >
                <ShieldAlert className="w-3.5 h-3.5 shrink-0" />
                <span className="sm:hidden">Reconnect</span>
                <span className="hidden sm:inline">Session Expired — Reconnect</span>
              </button>
            )}

            {auth?.has_gemini_key ? (
              <span className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-violet-50 text-violet-700 border border-violet-200/60">
                <Sparkles className="w-3 h-3" />
                Gemini AI
              </span>
            ) : (
              <span className="hidden md:inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium bg-amber-50 text-amber-700 border border-amber-200/60">
                <Zap className="w-3 h-3" />
                Fallback Scorer
              </span>
            )}
          </div>

          <div className="flex items-center gap-2 sm:gap-3 shrink-0">
            {pendingQuestions > 0 && (
              <button
                onClick={() => navigate("/agent")}
                className="px-2.5 sm:px-3 py-1.5 rounded-lg text-[11px] sm:text-xs font-semibold bg-amber-50 text-amber-800 border border-amber-200 hover:bg-amber-100 cursor-pointer transition-all"
              >
                <span className="sm:hidden">{pendingQuestions} Q</span>
                <span className="hidden sm:inline">{pendingQuestions} Question{pendingQuestions > 1 ? "s" : ""} Need Answer</span>
              </button>
            )}
            <button
              onClick={onRunAgent}
              disabled={agentRunning || !auth?.authenticated}
              className={`inline-flex items-center gap-1.5 sm:gap-2 px-3 sm:px-5 py-2 sm:py-2.5 rounded-xl text-xs sm:text-sm font-semibold text-white transition-all cursor-pointer shadow-sm ${
                agentRunning
                  ? "bg-gradient-to-r from-indigo-500 to-violet-500 animate-pulseGlow"
                  : "bg-gradient-to-r from-indigo-600 to-violet-600 hover:from-indigo-700 hover:to-violet-700 hover:shadow-md"
              } disabled:opacity-50 disabled:cursor-not-allowed disabled:shadow-none`}
            >
              <Play className="w-3.5 h-3.5 sm:w-4 sm:h-4" />
              <span className="sm:hidden">{agentRunning ? "Running" : "Run AI"}</span>
              <span className="hidden sm:inline">{agentRunning ? "AI Running..." : "Run AI Agent"}</span>
            </button>
          </div>
        </header>

        {/* Page Content */}
        <main className="flex-1 overflow-y-auto overflow-x-hidden">
          <div className="max-w-[1280px] mx-auto p-3.5 sm:p-6 animate-fadeIn">
            <Outlet />
          </div>
        </main>

        {/* Mobile Bottom Navigation */}
        <nav className="lg:hidden shrink-0 bg-white/95 backdrop-blur-sm border-t border-slate-200/80 grid grid-cols-5 px-1 py-1 z-30">
          {mobileBottomItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `relative flex flex-col items-center justify-center gap-0.5 py-1.5 rounded-lg text-[10px] font-medium transition-colors ${
                    isActive ? "text-indigo-700 bg-indigo-50/70 font-semibold" : "text-slate-500 hover:text-slate-800"
                  }`
                }
              >
                <Icon className="w-4 h-4" />
                <span>{item.shortLabel}</span>
                {item.to === "/agent" && pendingQuestions > 0 && (
                  <span className="absolute top-1 right-3 min-w-[14px] h-3.5 px-1 flex items-center justify-center text-[9px] font-bold rounded-full bg-amber-500 text-white">
                    {pendingQuestions}
                  </span>
                )}
              </NavLink>
            );
          })}
        </nav>
      </div>
    </div>
  );
}
