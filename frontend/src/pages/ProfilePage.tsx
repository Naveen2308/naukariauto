import { useEffect, useState } from "react";
import { RefreshCw, Sparkles, Upload } from "lucide-react";
import { api } from "../api";
import type { ProfileUpdateRecord, UserProfileData } from "../types";

export function ProfilePage() {
  const [profile, setProfile] = useState<UserProfileData | null>(null);
  const [updates, setUpdates] = useState<ProfileUpdateRecord[]>([]);
  const [headline, setHeadline] = useState("");
  const [syncing, setSyncing] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function load() {
    const res = await api.getProfile();
    setProfile(res.user_data);
    setHeadline(res.user_data.headline || "");
    setUpdates(res.profile_updates);
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleSync() {
    setSyncing(true);
    setError("");
    setMessage("");
    try {
      const res = await api.syncProfile();
      setProfile(res.user_data);
      setHeadline(res.user_data.headline || "");
      setMessage("Profile synced from Naukri.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sync failed");
    } finally {
      setSyncing(false);
    }
  }

  async function handleRefreshHeadline(mode: "touch" | "ai_refresh" | "custom") {
    setRefreshing(true);
    setError("");
    setMessage("");
    try {
      const res = await api.refreshProfile(
        mode === "custom" ? "custom" : mode,
        mode === "custom" ? headline : undefined
      );
      if (res.headline) setHeadline(res.headline);
      setUpdates(res.profile_updates);
      setMessage("Naukri headline updated and recency refreshed!");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Headline update failed");
    } finally {
      setRefreshing(false);
    }
  }

  async function handleResumeUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError("");
    setMessage("");
    try {
      const buf = await file.arrayBuffer();
      const bytes = new Uint8Array(buf);
      let binary = "";
      for (let i = 0; i < bytes.length; i += 1) {
        binary += String.fromCharCode(bytes[i]);
      }
      const b64 = btoa(binary);
      await api.uploadResume(file.name, b64);
      setMessage(`Uploaded ${file.name} to Naukri!`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resume upload failed");
    } finally {
      setUploading(false);
    }
  }

  if (!profile) {
    return <div className="text-sm text-slate-500 py-12 text-center">Loading profile...</div>;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 sm:gap-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Profile &amp; Booster</h1>
          <p className="text-xs sm:text-sm text-slate-500 mt-0.5">
            Synced from Naukri&apos;s profile API. Keep your headline and resume active for recruiters.
          </p>
        </div>
        <button
          onClick={handleSync}
          disabled={syncing}
          className="w-full sm:w-auto justify-center inline-flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm font-medium bg-white border border-slate-200/80 text-slate-700 hover:bg-slate-50 hover:border-slate-300 cursor-pointer disabled:opacity-50 shadow-xs transition-all"
        >
          <RefreshCw className={`w-4 h-4 ${syncing ? "animate-spin" : ""}`} />
          {syncing ? "Syncing..." : "Sync from Naukri"}
        </button>
      </div>

      {message && (
        <div className="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-xs text-emerald-800">{message}</div>
      )}
      {error && (
        <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-700">{error}</div>
      )}

      {/* Header Summary Card */}
      <div className="bg-white rounded-xl border border-slate-200 p-5 grid grid-cols-1 md:grid-cols-3 gap-4">
        <div className="md:col-span-2 space-y-1">
          <div className="text-lg font-semibold text-slate-900">{profile.name || "Candidate"}</div>
          <div className="text-sm text-slate-600">
            {profile.current_designation || "—"} {profile.current_company ? `at ${profile.current_company}` : ""}
          </div>
          <div className="text-xs text-slate-500 pt-1 break-all">
            {profile.email} {profile.phone ? `· ${profile.phone}` : ""}{" "}
            {profile.current_location ? `· ${profile.current_location}` : ""}
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2 text-xs bg-slate-50 rounded-lg p-3 border border-slate-200">
          <div>
            <div className="text-slate-500">Experience</div>
            <div className="font-semibold text-slate-900">{profile.total_experience || "—"}</div>
          </div>
          <div>
            <div className="text-slate-500">Profile Score</div>
            <div className="font-semibold text-indigo-600">{profile.profile_score || 0}/100</div>
          </div>
          <div>
            <div className="text-slate-500">Current / Exp CTC</div>
            <div className="font-semibold text-slate-900">
              {profile.current_ctc || "—"} / {profile.expected_ctc || "—"}
            </div>
          </div>
          <div>
            <div className="text-slate-500">Notice Period</div>
            <div className="font-semibold text-slate-900">{profile.notice_period || "—"}</div>
          </div>
        </div>
      </div>

      {/* Profile Booster: Headline & Resume */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-slate-900">Resume Headline Booster</h2>
            <span className="text-xs text-slate-400">{headline.length}/250</span>
          </div>
          <textarea
            rows={3}
            maxLength={250}
            value={headline}
            onChange={(e) => setHeadline(e.target.value)}
            className="w-full px-3 py-2 rounded-lg border border-slate-300 text-sm text-slate-900 bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
          />
          <div className="flex flex-wrap gap-2">
            <button
              onClick={() => handleRefreshHeadline("custom")}
              disabled={refreshing || !headline.trim()}
              className="px-3.5 py-2 rounded-lg bg-indigo-600 text-white text-xs font-medium hover:bg-indigo-700 disabled:opacity-50 cursor-pointer"
            >
              Save Headline to Naukri
            </button>
            <button
              onClick={() => handleRefreshHeadline("ai_refresh")}
              disabled={refreshing}
              className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-white border border-slate-300 text-slate-700 text-xs font-medium hover:bg-slate-50 disabled:opacity-50 cursor-pointer"
            >
              <Sparkles className="w-3.5 h-3.5 text-indigo-600" />
              AI Rewrite &amp; Update
            </button>
            <button
              onClick={() => handleRefreshHeadline("touch")}
              disabled={refreshing}
              className="px-3.5 py-2 rounded-lg bg-slate-100 text-slate-700 text-xs font-medium hover:bg-slate-200 disabled:opacity-50 cursor-pointer"
            >
              Touch Recency Only
            </button>
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 flex flex-col justify-between space-y-3">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Upload New Resume</h2>
            <p className="text-xs text-slate-500 mt-1">
              Push an updated PDF or DOC directly to your Naukri profile.
            </p>
          </div>
          <label className="flex flex-col items-center justify-center border-2 border-dashed border-slate-300 rounded-xl p-5 hover:border-indigo-400 hover:bg-indigo-50/30 transition-colors cursor-pointer text-center">
            <Upload className="w-5 h-5 text-indigo-600 mb-1.5" />
            <span className="text-xs font-medium text-slate-700">
              {uploading ? "Uploading..." : "Choose PDF / DOC file"}
            </span>
            <input
              type="file"
              accept=".pdf,.doc,.docx"
              onChange={handleResumeUpload}
              disabled={uploading}
              className="hidden"
            />
          </label>
        </div>
      </div>

      {/* Skills & Locations */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">IT Skills</h3>
          <div className="flex flex-wrap gap-1.5">
            {profile.it_skills.length === 0 ? (
              <span className="text-xs text-slate-400">None synced</span>
            ) : (
              profile.it_skills.map((s) => (
                <span key={s} className="px-2.5 py-1 rounded-md text-xs bg-indigo-50 text-indigo-700 font-medium">
                  {s}
                </span>
              ))
            )}
          </div>
          <h3 className="text-sm font-semibold text-slate-900 pt-2">Key Skills</h3>
          <div className="flex flex-wrap gap-1.5">
            {profile.skills.map((s) => (
              <span key={s} className="px-2.5 py-1 rounded-md text-xs bg-slate-100 text-slate-700">
                {s}
              </span>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">Preferred Locations</h3>
          <div className="flex flex-wrap gap-1.5">
            {profile.preferred_locations.map((loc) => (
              <span key={loc} className="px-2.5 py-1 rounded-md text-xs bg-emerald-50 text-emerald-700 font-medium">
                {loc}
              </span>
            ))}
          </div>

          <h3 className="text-sm font-semibold text-slate-900 pt-2">Recent Profile Updates</h3>
          <div className="space-y-1.5 max-h-36 overflow-y-auto">
            {updates.length === 0 ? (
              <div className="text-xs text-slate-400">No automated or manual refreshes yet.</div>
            ) : (
              updates.slice(0, 6).map((u) => (
                <div key={u.id} className="text-xs flex items-center justify-between gap-2 text-slate-600">
                  <span className="truncate">
                    [{u.source}/{u.mode}] {u.headline || u.error_message}
                  </span>
                  <span
                    className={`px-1.5 py-0.5 rounded text-[10px] font-medium shrink-0 ${
                      u.status === "success" ? "bg-emerald-50 text-emerald-700" : "bg-rose-50 text-rose-700"
                    }`}
                  >
                    {u.status}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Employment & Education */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">Employment</h3>
          <div className="space-y-3">
            {profile.employment.map((emp, idx) => (
              <div key={idx} className="text-xs border-l-2 border-indigo-200 pl-3">
                <div className="font-semibold text-slate-900">{emp.designation || "Role"}</div>
                <div className="text-slate-600">{emp.company}</div>
                <div className="text-slate-400">
                  {emp.from} → {emp.to || "Present"}
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="bg-white rounded-xl border border-slate-200 p-5 space-y-3">
          <h3 className="text-sm font-semibold text-slate-900">Education</h3>
          <div className="space-y-3">
            {profile.education.map((edu, idx) => (
              <div key={idx} className="text-xs border-l-2 border-slate-200 pl-3">
                <div className="font-semibold text-slate-900">
                  {edu.degree || edu.course} {edu.specialization ? `· ${edu.specialization}` : ""}
                </div>
                <div className="text-slate-600">{edu.institution}</div>
                <div className="text-slate-400">
                  {edu.year ? `Class of ${edu.year}` : ""} {edu.percentage ? `· Grade: ${edu.percentage}` : ""}
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
