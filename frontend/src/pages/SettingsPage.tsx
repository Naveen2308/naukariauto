import { useEffect, useState } from "react";
import { Bot, CheckCircle2, Clock, Eye, EyeOff, KeyRound, Play, Save, ShieldBan, Sparkles, Trash2 } from "lucide-react";
import { api } from "../api";
import type { AppSettings, SchedulerStatus } from "../types";

interface SettingsPageProps {
  onSettingsSaved: () => Promise<void>;
}

function splitCsv(val: string): string[] {
  return val
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function SettingsPage({ onSettingsSaved }: SettingsPageProps) {
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [scheduler, setScheduler] = useState<SchedulerStatus | null>(null);
  const [keywordsText, setKeywordsText] = useState("");
  const [locationsText, setLocationsText] = useState("");
  const [vetoCompaniesText, setVetoCompaniesText] = useState("");
  const [vetoTitlesText, setVetoTitlesText] = useState("");
  const [geminiKey, setGeminiKey] = useState("");
  const [showGeminiKey, setShowGeminiKey] = useState(false);
  const [hasPersonalKey, setHasPersonalKey] = useState(false);
  const [hasServerKey, setHasServerKey] = useState(false);
  const [keyPreview, setKeyPreview] = useState("");
  const [keyBusy, setKeyBusy] = useState(false);
  const [keyTestResult, setKeyTestResult] = useState<{ ok: boolean; message: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const res = await api.getSettings();
    setSettings(res.settings);
    setScheduler(res.scheduler);
    setHasPersonalKey(Boolean(res.has_personal_gemini_key));
    setHasServerKey(Boolean(res.has_server_gemini_key));
    setKeyPreview(res.gemini_key_preview || "");
    setKeywordsText(res.settings.search.keywords.join(", "));
    setLocationsText(res.settings.search.locations.join(", "));
    setVetoCompaniesText(res.settings.veto.companies.join(", "));
    setVetoTitlesText(res.settings.veto.title_keywords.join(", "));
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!settings) return;
    setSaving(true);
    setMessage("");
    setError("");
    try {
      const payload: Parameters<typeof api.updateSettings>[0] = {
        search: {
          ...settings.search,
          keywords: splitCsv(keywordsText),
          locations: splitCsv(locationsText),
        },
        apply: settings.apply,
        veto: {
          companies: splitCsv(vetoCompaniesText),
          title_keywords: splitCsv(vetoTitlesText),
        },
        scheduler: settings.scheduler,
        expected_ctc_override: settings.expected_ctc_override,
        willing_to_relocate: settings.willing_to_relocate,
      };
      if (geminiKey.trim()) {
        payload.gemini_api_key = geminiKey.trim();
      }
      const res = await api.updateSettings(payload);
      setSettings(res.settings);
      setScheduler(res.scheduler);
      if (res.has_personal_gemini_key !== undefined) {
        setHasPersonalKey(Boolean(res.has_personal_gemini_key));
      }
      if (res.has_server_gemini_key !== undefined) {
        setHasServerKey(Boolean(res.has_server_gemini_key));
      }
      if (res.gemini_key_preview !== undefined) {
        setKeyPreview(res.gemini_key_preview || "");
      }
      if (geminiKey.trim()) {
        setGeminiKey("");
      }
      await onSettingsSaved();
      setMessage("Settings and schedulers saved!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save settings.");
    } finally {
      setSaving(false);
    }
  }

  async function handleSaveGeminiKeyOnly() {
    const trimmed = geminiKey.trim();
    if (!trimmed) return;
    setKeyBusy(true);
    setKeyTestResult(null);
    setMessage("");
    setError("");
    try {
      const res = await api.saveGeminiKey(trimmed);
      setHasPersonalKey(res.has_personal_gemini_key);
      setHasServerKey(res.has_server_gemini_key);
      setKeyPreview(res.gemini_key_preview);
      setGeminiKey("");
      await onSettingsSaved();
      setMessage("Personal Gemini API key saved for your account!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save Gemini API key.");
    } finally {
      setKeyBusy(false);
    }
  }

  async function handleRemoveGeminiKey() {
    setKeyBusy(true);
    setKeyTestResult(null);
    setMessage("");
    setError("");
    try {
      const res = await api.saveGeminiKey("");
      setHasPersonalKey(res.has_personal_gemini_key);
      setHasServerKey(res.has_server_gemini_key);
      setKeyPreview(res.gemini_key_preview);
      setGeminiKey("");
      await onSettingsSaved();
      setMessage("Personal Gemini API key removed.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove Gemini API key.");
    } finally {
      setKeyBusy(false);
    }
  }

  async function handleTestGeminiKey() {
    setKeyBusy(true);
    setKeyTestResult(null);
    try {
      const res = await api.testGeminiKey(geminiKey.trim() || undefined);
      setKeyTestResult({ ok: res.ok, message: res.message });
    } catch (err) {
      setKeyTestResult({
        ok: false,
        message: err instanceof Error ? err.message : "Gemini test failed.",
      });
    } finally {
      setKeyBusy(false);
    }
  }

  async function triggerSearchNow() {
    setMessage("");
    setError("");
    try {
      await api.runSearchScheduleNow();
      setMessage("Triggered Auto Search & Apply run in the background.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not trigger search run.");
    }
  }

  async function triggerProfileNow() {
    setMessage("");
    setError("");
    try {
      await api.runProfileScheduleNow();
      setMessage("Triggered Profile Update run in the background.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not trigger profile update.");
    }
  }

  if (!settings || !scheduler) {
    return <div className="text-sm text-slate-500 py-12 text-center">Loading settings...</div>;
  }

  const js = settings.scheduler.job_search;
  const pu = settings.scheduler.profile_update;

  return (
    <form onSubmit={handleSave} className="space-y-6 pb-12">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Settings &amp; Schedulers</h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-0.5">
            Configure autonomous search/apply schedules, profile refresh, AI guardrails, and veto lists.
          </p>
        </div>
        <button
          type="submit"
          disabled={saving}
          className="w-full sm:w-auto justify-center inline-flex items-center gap-2 px-5 py-2.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 text-white text-sm font-semibold hover:from-indigo-700 hover:to-violet-700 disabled:opacity-50 cursor-pointer shadow-sm transition-all"
        >
          <Save className="w-4 h-4" />
          {saving ? "Saving..." : "Save Settings"}
        </button>
      </div>

      {message && (
        <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{message}</div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      {/* SECTION 0: GEMINI AI API KEY */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="p-2 rounded-lg bg-violet-50 text-violet-600 shrink-0">
              <KeyRound className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Gemini AI API Key</h2>
              <p className="text-xs text-slate-500">
                Powers search planning, job scoring, full JD review, screening Q&amp;A, and AI Chat for your account.
              </p>
            </div>
          </div>

          {hasPersonalKey ? (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-emerald-50 text-emerald-700 border border-emerald-200/70 self-start sm:self-auto">
              <CheckCircle2 className="w-3.5 h-3.5" />
              Personal Key Active ({keyPreview || "saved"})
            </span>
          ) : hasServerKey ? (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-violet-50 text-violet-700 border border-violet-200/70 self-start sm:self-auto">
              <Sparkles className="w-3.5 h-3.5" />
              Using Server Default (.env)
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-semibold bg-amber-50 text-amber-800 border border-amber-200/70 self-start sm:self-auto">
              Not Set (Fallback Scorer)
            </span>
          )}
        </div>

        <div className="flex flex-col sm:flex-row gap-2.5">
          <div className="relative flex-1">
            <input
              type={showGeminiKey ? "text" : "password"}
              value={geminiKey}
              onChange={(e) => setGeminiKey(e.target.value)}
              placeholder={
                hasPersonalKey
                  ? `Saved: ${keyPreview || "••••••••"} — enter new key to replace`
                  : "Paste your Google AI Studio Gemini API key (AIza...)"
              }
              autoComplete="off"
              className="w-full pl-3 pr-10 py-2 rounded-lg border border-slate-300 bg-white text-sm"
            />
            <button
              type="button"
              onClick={() => setShowGeminiKey((v) => !v)}
              className="absolute right-2.5 top-1/2 -translate-y-1/2 text-slate-400 hover:text-slate-600 cursor-pointer p-1"
              aria-label={showGeminiKey ? "Hide API key" : "Show API key"}
            >
              {showGeminiKey ? <EyeOff className="w-4 h-4" /> : <Eye className="w-4 h-4" />}
            </button>
          </div>

          <div className="flex flex-wrap sm:flex-nowrap items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={handleSaveGeminiKeyOnly}
              disabled={keyBusy || !geminiKey.trim()}
              className="flex-1 sm:flex-initial justify-center inline-flex items-center gap-1.5 px-4 py-2 rounded-lg bg-violet-600 text-white text-xs font-semibold hover:bg-violet-700 disabled:opacity-50 cursor-pointer"
            >
              <Save className="w-3.5 h-3.5" />
              Save Key
            </button>
            <button
              type="button"
              onClick={handleTestGeminiKey}
              disabled={keyBusy || (!geminiKey.trim() && !hasPersonalKey && !hasServerKey)}
              className="flex-1 sm:flex-initial justify-center inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-slate-100 text-slate-700 text-xs font-medium hover:bg-slate-200 disabled:opacity-50 cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5 text-violet-600" />
              Test Key
            </button>
            {hasPersonalKey && (
              <button
                type="button"
                onClick={handleRemoveGeminiKey}
                disabled={keyBusy}
                className="inline-flex items-center gap-1 px-3 py-2 rounded-lg bg-rose-50 text-rose-700 border border-rose-200 text-xs font-medium hover:bg-rose-100 disabled:opacity-50 cursor-pointer"
                title="Remove personal Gemini API key"
              >
                <Trash2 className="w-3.5 h-3.5" />
                Remove
              </button>
            )}
          </div>
        </div>

        {keyTestResult && (
          <div
            className={`p-2.5 rounded-lg text-xs border ${
              keyTestResult.ok
                ? "bg-emerald-50 border-emerald-200 text-emerald-800"
                : "bg-rose-50 border-rose-200 text-rose-700"
            }`}
          >
            {keyTestResult.message}
          </div>
        )}
      </div>

      {/* SECTION 1: SCHEDULERS */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Auto Job Search & Apply Scheduler */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-lg bg-indigo-50 text-indigo-600">
                <Bot className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-900">Auto Search &amp; Apply Scheduler</h2>
                <p className="text-xs text-slate-500">AI searches latest jobs &amp; auto-applies on schedule.</p>
              </div>
            </div>
            <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer">
              <input
                type="checkbox"
                checked={js.enabled}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    scheduler: { ...settings.scheduler, job_search: { ...js, enabled: e.target.checked } },
                  })
                }
                className="rounded border-slate-300 text-indigo-600"
              />
              <span>{js.enabled ? "Enabled" : "Disabled"}</span>
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block font-medium text-slate-600 mb-1">Schedule Mode</label>
              <select
                value={js.mode}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    scheduler: { ...settings.scheduler, job_search: { ...js, mode: e.target.value } },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
              >
                <option value="interval">Every N Minutes</option>
                <option value="daily">Daily at Time</option>
              </select>
            </div>

            {js.mode === "daily" ? (
              <div>
                <label className="block font-medium text-slate-600 mb-1">Daily Time (HH:MM)</label>
                <input
                  type="time"
                  value={js.daily_time}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      scheduler: { ...settings.scheduler, job_search: { ...js, daily_time: e.target.value } },
                    })
                  }
                  className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
                />
              </div>
            ) : (
              <div>
                <label className="block font-medium text-slate-600 mb-1">Interval (Minutes)</label>
                <input
                  type="number"
                  min={15}
                  max={1440}
                  value={js.interval_minutes}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      scheduler: {
                        ...settings.scheduler,
                        job_search: { ...js, interval_minutes: Number(e.target.value) || 60 },
                      },
                    })
                  }
                  className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
                />
              </div>
            )}

            <div>
              <label className="block font-medium text-slate-600 mb-1">
                Max Applies / Run <span className="text-[11px] font-normal text-slate-400">(0 = up to daily limit)</span>
              </label>
              <input
                type="number"
                min={0}
                max={200}
                value={js.max_applies_per_run}
                onChange={(e) => {
                  const val = Math.max(0, Number(e.target.value) || 0);
                  setSettings({
                    ...settings,
                    scheduler: {
                      ...settings.scheduler,
                      job_search: { ...js, max_applies_per_run: val },
                    },
                  });
                }}
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
              />
            </div>

            <div>
              <label className="block font-medium text-slate-600 mb-1">Latest Jobs Window (Days)</label>
              <input
                type="number"
                min={1}
                max={30}
                value={js.job_age_days}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    scheduler: {
                      ...settings.scheduler,
                      job_search: { ...js, job_age_days: Number(e.target.value) || 3 },
                    },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs text-slate-500">
            <div className="flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5" />
              Next: {scheduler.job_search.next_run_at || "Paused"}
            </div>
            <button
              type="button"
              onClick={triggerSearchNow}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-100 hover:bg-slate-200 text-slate-800 font-medium cursor-pointer"
            >
              <Play className="w-3 h-3" />
              Run Now
            </button>
          </div>
        </div>

        {/* Auto Profile Update Scheduler */}
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-lg bg-emerald-50 text-emerald-600">
                <Sparkles className="w-4 h-4" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-slate-900">Auto Profile Update Scheduler</h2>
                <p className="text-xs text-slate-500">Automatically refreshes Naukri headline to boost visibility.</p>
              </div>
            </div>
            <label className="inline-flex items-center gap-2 text-xs font-medium cursor-pointer">
              <input
                type="checkbox"
                checked={pu.enabled}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    scheduler: { ...settings.scheduler, profile_update: { ...pu, enabled: e.target.checked } },
                  })
                }
                className="rounded border-slate-300 text-indigo-600"
              />
              <span>{pu.enabled ? "Enabled" : "Disabled"}</span>
            </label>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block font-medium text-slate-600 mb-1">Schedule Mode</label>
              <select
                value={pu.mode}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    scheduler: { ...settings.scheduler, profile_update: { ...pu, mode: e.target.value } },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
              >
                <option value="daily">Daily at Time</option>
                <option value="interval">Every N Minutes</option>
              </select>
            </div>

            {pu.mode === "daily" ? (
              <div>
                <label className="block font-medium text-slate-600 mb-1">Daily Time (HH:MM)</label>
                <input
                  type="time"
                  value={pu.daily_time}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      scheduler: { ...settings.scheduler, profile_update: { ...pu, daily_time: e.target.value } },
                    })
                  }
                  className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
                />
              </div>
            ) : (
              <div>
                <label className="block font-medium text-slate-600 mb-1">Interval (Minutes)</label>
                <input
                  type="number"
                  min={15}
                  max={10080}
                  value={pu.interval_minutes}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      scheduler: {
                        ...settings.scheduler,
                        profile_update: { ...pu, interval_minutes: Number(e.target.value) || 1440 },
                      },
                    })
                  }
                  className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
                />
              </div>
            )}

            <div className="sm:col-span-2">
              <label className="block font-medium text-slate-600 mb-1">Profile Update Mode</label>
              <select
                value={pu.headline_mode}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    scheduler: { ...settings.scheduler, profile_update: { ...pu, headline_mode: e.target.value } },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white"
              >
                <option value="touch">Touch Existing Headline (keeps exact text, updates timestamp)</option>
                <option value="ai_refresh">AI Polish Headline (Gemini crafts fresh recruiter headline)</option>
              </select>
            </div>
          </div>

          <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100 text-xs text-slate-500">
            <div className="flex items-center gap-1.5">
              <Clock className="w-3.5 h-3.5" />
              Next: {scheduler.profile_update.next_run_at || "Paused"}
            </div>
            <button
              type="button"
              onClick={triggerProfileNow}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-slate-100 hover:bg-slate-200 text-slate-800 font-medium cursor-pointer"
            >
              <Play className="w-3 h-3" />
              Refresh Now
            </button>
          </div>
        </div>
      </div>

      {/* SECTION 2: AI GUARDRAILS & SEARCH PREFERENCES */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-slate-900">AI Search &amp; Apply Guardrails</h2>
          <label className="inline-flex items-center gap-2 text-xs font-medium text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={settings.search.auto_detect_from_profile}
              onChange={(e) =>
                setSettings({
                  ...settings,
                  search: { ...settings.search, auto_detect_from_profile: e.target.checked },
                })
              }
              className="rounded border-slate-300 text-indigo-600"
            />
            <span>Auto-detect keywords &amp; locations from Naukri profile (AI decides searches)</span>
          </label>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="font-medium text-slate-600">
                Seed Keywords (comma-separated)
              </label>
              {settings.search.auto_detect_from_profile && (
                <span className="text-[11px] text-indigo-600 font-medium">Auto-managed by AI</span>
              )}
            </div>
            <input
              type="text"
              disabled={settings.search.auto_detect_from_profile}
              value={keywordsText}
              onChange={(e) => setKeywordsText(e.target.value)}
              placeholder=".NET Core developer, Python developer, Software Engineer"
              className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm disabled:bg-slate-100 disabled:text-slate-500 disabled:cursor-not-allowed"
            />
          </div>

          <div>
            <div className="flex items-center justify-between mb-1">
              <label className="font-medium text-slate-600">Preferred Locations (comma-separated)</label>
              {settings.search.auto_detect_from_profile && (
                <span className="text-[11px] text-indigo-600 font-medium">Auto-managed by AI</span>
              )}
            </div>
            <input
              type="text"
              disabled={settings.search.auto_detect_from_profile}
              value={locationsText}
              onChange={(e) => setLocationsText(e.target.value)}
              placeholder="Hyderabad, Bangalore, Remote"
              className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm disabled:bg-slate-100 disabled:text-slate-500 disabled:cursor-not-allowed"
            />
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div>
              <label className="block font-medium text-slate-600 mb-1">Score Threshold</label>
              <input
                type="number"
                min={0}
                max={100}
                value={settings.apply.score_threshold}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    apply: { ...settings.apply, score_threshold: Number(e.target.value) || 0 },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-sm"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-600 mb-1">Daily Apply Limit</label>
              <input
                type="number"
                min={1}
                max={100}
                value={settings.apply.daily_limit}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    apply: { ...settings.apply, daily_limit: Number(e.target.value) || 50 },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-sm"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-600 mb-1">Pages / Query (0=all)</label>
              <input
                type="number"
                min={0}
                max={20}
                value={settings.search.pages_per_query}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    search: { ...settings.search, pages_per_query: Number(e.target.value) || 0 },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-sm"
              />
            </div>
            <div>
              <label className="block font-medium text-slate-600 mb-1">Apply Delay (sec)</label>
              <input
                type="number"
                min={1}
                max={30}
                step={0.5}
                value={settings.apply.delay_between_applies}
                onChange={(e) =>
                  setSettings({
                    ...settings,
                    apply: { ...settings.apply, delay_between_applies: Number(e.target.value) || 3 },
                  })
                }
                className="w-full px-2.5 py-2 rounded-lg border border-slate-300 bg-white text-sm"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block font-medium text-slate-600 mb-1">Expected CTC Override</label>
              <input
                type="text"
                value={settings.expected_ctc_override}
                onChange={(e) => setSettings({ ...settings, expected_ctc_override: e.target.value })}
                placeholder="e.g. 6 LPA (blank = use profile)"
                className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm"
              />
            </div>
            <div className="flex flex-col justify-end gap-2 pb-1">
              <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.apply.skip_external_apply}
                  onChange={(e) =>
                    setSettings({
                      ...settings,
                      apply: { ...settings.apply, skip_external_apply: e.target.checked },
                    })
                  }
                  className="rounded border-slate-300 text-indigo-600"
                />
                <span>Skip external redirect jobs</span>
              </label>
              <label className="flex items-center gap-2 text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.willing_to_relocate}
                  onChange={(e) => setSettings({ ...settings, willing_to_relocate: e.target.checked })}
                  className="rounded border-slate-300 text-indigo-600"
                />
                <span>Willing to relocate</span>
              </label>
            </div>
          </div>
        </div>
      </div>

      {/* SECTION 3: VETO LISTS */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-4">
        <div className="flex items-center gap-2">
          <ShieldBan className="w-4 h-4 text-rose-500" />
          <h2 className="text-sm font-semibold text-slate-900">Veto Lists (Never Apply)</h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
          <div>
            <label className="block font-medium text-slate-600 mb-1">Blocked Companies (comma-separated)</label>
            <input
              type="text"
              value={vetoCompaniesText}
              onChange={(e) => setVetoCompaniesText(e.target.value)}
              placeholder="Company A, Company B"
              className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm"
            />
          </div>
          <div>
            <label className="block font-medium text-slate-600 mb-1">Blocked Title Keywords (comma-separated)</label>
            <input
              type="text"
              value={vetoTitlesText}
              onChange={(e) => setVetoTitlesText(e.target.value)}
              placeholder="intern, internship, trainee"
              className="w-full px-3 py-2 rounded-lg border border-slate-300 bg-white text-sm"
            />
          </div>
        </div>
      </div>
    </form>
  );
}
