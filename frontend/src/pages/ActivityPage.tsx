import { useEffect, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import type { QaEntry } from "../types";

export function ActivityPage() {
  const [qaEntries, setQaEntries] = useState<QaEntry[]>([]);
  const [newQuestion, setNewQuestion] = useState("");
  const [newAnswer, setNewAnswer] = useState("");

  async function load() {
    const qaRes = await api.getQaCache();
    setQaEntries(qaRes.entries);
  }

  useEffect(() => {
    void load();
  }, []);

  async function handleAddQa(e: React.FormEvent) {
    e.preventDefault();
    if (!newQuestion.trim() || !newAnswer.trim()) return;
    const res = await api.upsertQaCache(newQuestion, newAnswer);
    setQaEntries(res.entries);
    setNewQuestion("");
    setNewAnswer("");
  }

  async function handleDeleteQa(question: string) {
    const res = await api.deleteQaCache(question);
    setQaEntries(res.entries);
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-slate-900 tracking-tight">Q&amp;A Memory</h1>
        <p className="text-xs sm:text-sm text-slate-500 mt-0.5">
          Screening question answers saved for your account — the AI reuses these automatically on future applies.
        </p>
      </div>

      <form onSubmit={handleAddQa} className="bg-white rounded-xl border border-slate-200/80 p-4 sm:p-5 flex flex-col sm:flex-row gap-3 shadow-xs">
        <input
          type="text"
          value={newQuestion}
          onChange={(e) => setNewQuestion(e.target.value)}
          placeholder="Screening question (e.g., Are you willing to relocate?)"
          className="w-full sm:flex-1 px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
        />
        <input
          type="text"
          value={newAnswer}
          onChange={(e) => setNewAnswer(e.target.value)}
          placeholder="Answer (e.g., Yes)"
          className="w-full sm:w-56 px-3 py-2 rounded-lg border border-slate-300 text-sm bg-white"
        />
        <button
          type="submit"
          className="w-full sm:w-auto justify-center inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-gradient-to-r from-indigo-600 to-violet-600 text-white text-sm font-semibold hover:from-indigo-700 hover:to-violet-700 cursor-pointer shadow-sm transition-all shrink-0"
        >
          <Plus className="w-4 h-4" />
          Save Answer
        </button>
      </form>

      <div className="bg-white rounded-xl border border-slate-200/80 divide-y divide-slate-100 shadow-xs">
        {qaEntries.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500">
            No cached screening answers yet. Answers you provide in Chat or Agent runs are saved here automatically.
          </div>
        ) : (
          qaEntries.map((item) => (
            <div key={item.question} className="px-4 sm:px-5 py-3 flex items-center justify-between gap-3 sm:gap-4">
              <div className="min-w-0">
                <div className="text-xs font-medium text-slate-900 break-words">{item.question}</div>
                <div className="text-xs text-indigo-700 mt-0.5 break-words">{item.answer}</div>
              </div>
              <button
                onClick={() => handleDeleteQa(item.question)}
                className="p-1.5 rounded-lg text-slate-400 hover:text-rose-600 hover:bg-rose-50 cursor-pointer"
                title="Delete entry"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
