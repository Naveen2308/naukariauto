from typing import Optional

from langchain_core.tools import tool

from src.db.tracker import JobTracker

_tracker: Optional[JobTracker] = None


def init_history_tool(tracker: JobTracker) -> None:
    global _tracker
    _tracker = tracker


@tool
def check_applied_history() -> str:
    """Check the user's job application history. Returns recently applied jobs and today's count."""
    if not _tracker:
        return "Error: History tool not initialized."

    applied = _tracker.get_applied_jobs(limit=20)
    today_count = _tracker.get_applied_count_today()

    if not applied:
        return f"No jobs applied to yet. Today's count: {today_count}."

    result = f"Applied to {len(applied)} jobs recently (today: {today_count}):\n\n"
    for j in applied:
        result += f"- {j['title']} at {j['company']} ({j['status']}, {j['applied_at']})\n"

    return result
