import time
from typing import Optional

from langchain_core.tools import tool

from src.client.job_client import JobClient, Job
from src.db.tracker import JobTracker
from src.utils.logger import info

_job_client: Optional[JobClient] = None
_tracker: Optional[JobTracker] = None
_search_delay: float = 2.0


def init_search_tool(job_client: JobClient, tracker: JobTracker, delay: float = 2.0) -> None:
    global _job_client, _tracker, _search_delay
    _job_client = job_client
    _tracker = tracker
    _search_delay = delay


@tool
def search_naukri_jobs(keyword: str, location: str = "", experience: int = 2, pages: int = 2) -> str:
    """Search for jobs on Naukri.com with the given keyword, location, and experience level.
    Returns a summary of jobs found. Use different keywords and locations for comprehensive results.

    Args:
        keyword: Job search keyword (e.g., "python developer", "react engineer")
        location: City or "remote" (e.g., "bangalore", "hyderabad", "remote")
        experience: Years of experience filter (default 2)
        pages: Number of pages to fetch (default 2, each page has ~20 jobs)
    """
    if not _job_client:
        return "Error: Search tool not initialized."

    all_jobs: list[Job] = []
    for page in range(1, pages + 1):
        jobs, _ = _job_client.search_jobs(keyword, location, experience, page)
        all_jobs.extend(jobs)
        if len(jobs) < 20:
            break
        if page < pages:
            time.sleep(_search_delay)

    applied_ids = _tracker.get_all_applied_job_ids() if _tracker else set()
    new_jobs = [j for j in all_jobs if j.job_id not in applied_ids]

    if _tracker:
        _tracker.save_jobs(new_jobs, search_query=f"{keyword} | {location}")
        _tracker.log_search(keyword, location, len(new_jobs))

    if not new_jobs:
        return f"No new jobs found for '{keyword}' in '{location or 'all locations'}'."

    result = f"Found {len(new_jobs)} new jobs for '{keyword}' in '{location or 'all locations'}':\n\n"
    for i, job in enumerate(new_jobs[:20]):
        ext = " [EXTERNAL APPLY]" if job.is_external_apply else ""
        result += f"{i+1}. [ID: {job.job_id}] {job.title} at {job.company} — {job.location} — {job.salary}{ext}\n"

    if len(new_jobs) > 20:
        result += f"\n... and {len(new_jobs) - 20} more jobs."

    return result
