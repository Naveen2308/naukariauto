import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Bot, Cookie, KeyRound, Lock, RefreshCw, ShieldCheck, Sparkles, Users } from "lucide-react";
import { api } from "../api";
import type { AuthStatus } from "../types";

interface LoginPageProps {
  authStatus: AuthStatus | null;
  onAuthenticated: () => Promise<void>;
}

export function LoginPage({ authStatus, onAuthenticated }: LoginPageProps) {
  const navigate = useNavigate();
  const [tab, setTab] = useState<"credentials" | "cookie">("credentials");
  const [username, setUsername] = useState(authStatus?.username || "");
  const [password, setPassword] = useState("");
  const [otpRequired, setOtpRequired] = useState(false);
  const [otp, setOtp] = useState("");
  const [naukAt, setNaukAt] = useState("");
  const [naukRt, setNaukRt] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  async function handleSwitchAccount(userId: number) {
    setError("");
    setLoading(true);
    try {
      await api.switchAccount(userId);
      await onAuthenticated();
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not switch account.");
    } finally {
      setLoading(false);
    }
  }

  async function handleRestore() {
    setError("");
    setLoading(true);
    try {
      await api.restoreAuth();
      await onAuthenticated();
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not restore stored session.");
    } finally {
      setLoading(false);
    }
  }

  async function handleCredentialsSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setNotice("");
    setLoading(true);
    try {
      if (otpRequired) {
        await api.verifyOtp(username, otp);
        await onAuthenticated();
        navigate("/dashboard");
      } else {
        const res = await api.login(username, password);
        if (res.authenticated) {
          await onAuthenticated();
          navigate("/dashboard");
        } else if (res.otp_required) {
          setOtpRequired(true);
          setNotice(res.message || "Enter the OTP sent to your email/mobile.");
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleCookieSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      await api.cookieLogin(naukAt, naukRt);
      await onAuthenticated();
      navigate("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Invalid cookie");
    } finally {
      setLoading(false);
    }
  }

  const accounts = authStatus?.accounts || [];

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 via-indigo-50/30 to-violet-50/40 flex">
      {/* Left decorative panel */}
      <div className="hidden lg:flex lg:w-[45%] bg-gradient-to-br from-indigo-600 via-violet-600 to-purple-700 relative overflow-hidden flex-col justify-between p-12 text-white">
        <div className="absolute inset-0 opacity-10">
          <div className="absolute top-20 -left-20 w-80 h-80 bg-white rounded-full blur-3xl" />
          <div className="absolute bottom-20 right-10 w-64 h-64 bg-indigo-300 rounded-full blur-3xl" />
          <div className="absolute top-1/2 left-1/3 w-48 h-48 bg-violet-300 rounded-full blur-3xl" />
        </div>

        <div className="relative z-10">
          <div className="flex items-center gap-3 mb-12">
            <div className="w-11 h-11 rounded-xl bg-white/20 backdrop-blur-sm flex items-center justify-center font-bold text-lg">
              NA
            </div>
            <div>
              <div className="text-lg font-bold tracking-tight">Naukri Autopilot</div>
              <div className="text-sm text-indigo-200">AI Job Automation</div>
            </div>
          </div>

          <h2 className="text-3xl font-bold leading-tight mb-4">
            Your AI-powered<br />job search engine
          </h2>
          <p className="text-indigo-200 text-sm leading-relaxed max-w-sm">
            Automatically search, score, and apply to the best matching jobs on Naukri.com.
            AI reads your profile and handles everything.
          </p>
        </div>

        <div className="relative z-10 space-y-4">
          {[
            { icon: Bot, text: "AI scans jobs, scores relevance, applies instantly" },
            { icon: Sparkles, text: "Gemini-powered profile optimization & headline refresh" },
            { icon: ShieldCheck, text: "Multi-user workspace with isolated settings & history" },
          ].map(({ icon: Icon, text }) => (
            <div key={text} className="flex items-center gap-3">
              <div className="w-8 h-8 rounded-lg bg-white/10 flex items-center justify-center shrink-0">
                <Icon className="w-4 h-4" />
              </div>
              <span className="text-sm text-indigo-100">{text}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Right login panel */}
      <div className="flex-1 flex items-center justify-center p-6">
        <div className="w-full max-w-md animate-scaleIn">
          {/* Mobile logo */}
          <div className="lg:hidden flex items-center gap-3 mb-8">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white flex items-center justify-center font-bold shadow-sm">
              NA
            </div>
            <div>
              <div className="text-lg font-bold text-slate-900">Naukri Autopilot</div>
              <div className="text-xs text-slate-500">AI Job Automation</div>
            </div>
          </div>

          <div className="bg-white rounded-2xl border border-slate-200/80 shadow-lg shadow-slate-200/50 overflow-hidden">
            {/* Header */}
            <div className="px-6 pt-6 pb-4">
              <h1 className="text-xl font-bold text-slate-900">Connect Account</h1>
              <p className="text-xs text-slate-500 mt-1">
                Multi-user workspace — each account has isolated settings & history.
              </p>

              {/* Saved Accounts */}
              {accounts.length > 0 && (
                <div className="mt-4 space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
                    <Users className="w-3.5 h-3.5" />
                    Saved Accounts
                  </div>
                  <div className="space-y-1.5 max-h-36 overflow-y-auto">
                    {accounts.map((acc) => (
                      <button
                        key={acc.id}
                        type="button"
                        disabled={loading}
                        onClick={() => handleSwitchAccount(acc.id)}
                        className="w-full flex items-center justify-between px-3.5 py-2.5 rounded-xl text-left text-xs bg-slate-50/80 hover:bg-indigo-50 border border-slate-200/80 hover:border-indigo-300 transition-all cursor-pointer group"
                      >
                        <div className="min-w-0 flex items-center gap-2.5">
                          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-100 to-violet-100 text-indigo-600 flex items-center justify-center font-bold text-xs shrink-0">
                            {(acc.display_name || acc.email || "?")[0].toUpperCase()}
                          </div>
                          <div className="min-w-0">
                            <div className="font-semibold text-slate-900 truncate">
                              {acc.display_name || acc.email}
                            </div>
                            <div className="text-[11px] text-slate-400 truncate">
                              {acc.email} {acc.current_designation ? `· ${acc.current_designation}` : ""}
                            </div>
                          </div>
                        </div>
                        <span
                          className={`px-2.5 py-1 rounded-lg text-[10px] font-semibold shrink-0 ${
                            acc.has_token
                              ? "bg-emerald-50 text-emerald-700 border border-emerald-200/60"
                              : "bg-amber-50 text-amber-700 border border-amber-200/60"
                          }`}
                        >
                          {acc.has_token ? "Continue" : "Re-login"}
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {authStatus?.has_token && (
                <button
                  type="button"
                  onClick={handleRestore}
                  disabled={loading}
                  className="mt-3 w-full flex items-center justify-center gap-2 px-3 py-2.5 rounded-xl text-xs font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200/60 hover:bg-emerald-100 cursor-pointer transition-all"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
                  Restore Active Session ({authStatus.username || "Stored Token"})
                </button>
              )}
            </div>

            {/* Tabs */}
            <div className="flex border-b border-slate-200/80 bg-slate-50/50">
              <button
                type="button"
                onClick={() => { setTab("credentials"); setError(""); }}
                className={`flex-1 py-3 text-xs font-semibold flex items-center justify-center gap-1.5 border-b-2 transition-all cursor-pointer ${
                  tab === "credentials"
                    ? "border-indigo-600 text-indigo-700 bg-white"
                    : "border-transparent text-slate-400 hover:text-slate-700"
                }`}
              >
                <KeyRound className="w-3.5 h-3.5" />
                Email & Password
              </button>
              <button
                type="button"
                onClick={() => { setTab("cookie"); setError(""); }}
                className={`flex-1 py-3 text-xs font-semibold flex items-center justify-center gap-1.5 border-b-2 transition-all cursor-pointer ${
                  tab === "cookie"
                    ? "border-indigo-600 text-indigo-700 bg-white"
                    : "border-transparent text-slate-400 hover:text-slate-700"
                }`}
              >
                <Cookie className="w-3.5 h-3.5" />
                Browser Cookie
              </button>
            </div>

            {/* Form */}
            <div className="p-6">
              {error && (
                <div className="mb-4 p-3 rounded-xl bg-rose-50 border border-rose-200/60 text-xs text-rose-700 font-medium animate-fadeIn">
                  {error}
                </div>
              )}
              {notice && (
                <div className="mb-4 p-3 rounded-xl bg-indigo-50 border border-indigo-200/60 text-xs text-indigo-700 font-medium animate-fadeIn">
                  {notice}
                </div>
              )}

              {tab === "credentials" ? (
                <form onSubmit={handleCredentialsSubmit} className="space-y-4">
                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1.5">Naukri Email or Mobile</label>
                    <input
                      type="text"
                      required
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      disabled={otpRequired}
                      placeholder="you@example.com"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300/80 text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/40 focus:border-indigo-400 disabled:bg-slate-100 disabled:text-slate-500"
                    />
                  </div>

                  {!otpRequired ? (
                    <div>
                      <label className="block text-xs font-semibold text-slate-600 mb-1.5">Password</label>
                      <input
                        type="password"
                        required
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Enter your password"
                        className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300/80 text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/40 focus:border-indigo-400"
                      />
                    </div>
                  ) : (
                    <div>
                      <label className="block text-xs font-semibold text-slate-600 mb-1.5">One-Time Password (OTP)</label>
                      <input
                        type="text"
                        required
                        value={otp}
                        onChange={(e) => setOtp(e.target.value)}
                        placeholder="Enter OTP"
                        className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300/80 text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/40 focus:border-indigo-400"
                      />
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-3 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 text-white text-sm font-semibold hover:from-indigo-700 hover:to-violet-700 disabled:opacity-50 flex items-center justify-center gap-2 cursor-pointer shadow-sm transition-all"
                  >
                    <Lock className="w-4 h-4" />
                    {loading ? "Signing in..." : otpRequired ? "Verify OTP & Connect" : "Sign In to Naukri"}
                  </button>

                  <p className="text-[11px] text-slate-400 text-center leading-relaxed">
                    If Naukri blocks automated login, switch to the{" "}
                    <button type="button" onClick={() => setTab("cookie")} className="text-indigo-600 hover:underline font-semibold cursor-pointer">
                      Browser Cookie
                    </button>{" "}
                    tab.
                  </p>
                </form>
              ) : (
                <form onSubmit={handleCookieSubmit} className="space-y-4">
                  <div className="rounded-xl bg-slate-50/80 border border-slate-200/60 p-3.5 text-xs text-slate-600 space-y-1.5">
                    <div className="font-semibold text-slate-800">How to get your session cookie:</div>
                    <div>1. Sign in to <span className="font-semibold">naukri.com</span> in Chrome.</div>
                    <div>
                      2. Open DevTools (
                      <kbd className="px-1.5 py-0.5 bg-white border border-slate-300/80 rounded-md text-[10px] font-mono">F12</kbd>
                      ) &rarr; Application &rarr; Cookies &rarr; <span className="font-mono text-slate-800">naukri.com</span>.
                    </div>
                    <div>3. Copy <span className="font-mono font-bold text-indigo-700">nauk_at</span> value.</div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1.5">nauk_at *</label>
                    <textarea
                      required
                      rows={3}
                      value={naukAt}
                      onChange={(e) => setNaukAt(e.target.value)}
                      placeholder="Paste nauk_at JWT token..."
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300/80 text-xs font-mono text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/40 focus:border-indigo-400"
                    />
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-600 mb-1.5">nauk_rt (optional)</label>
                    <input
                      type="text"
                      value={naukRt}
                      onChange={(e) => setNaukRt(e.target.value)}
                      placeholder="Optional refresh token for auto-renew"
                      className="w-full px-3.5 py-2.5 rounded-xl border border-slate-300/80 text-xs font-mono text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500/40 focus:border-indigo-400"
                    />
                  </div>

                  <button
                    type="submit"
                    disabled={loading}
                    className="w-full py-3 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 text-white text-sm font-semibold hover:from-indigo-700 hover:to-violet-700 disabled:opacity-50 flex items-center justify-center gap-2 cursor-pointer shadow-sm transition-all"
                  >
                    <ShieldCheck className="w-4 h-4" />
                    {loading ? "Validating..." : "Connect with Cookie"}
                  </button>
                </form>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
