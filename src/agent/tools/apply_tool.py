import threading
import time
from typing import Optional

from langchain_core.tools import tool

from src.client.job_client import JobClient
from src.ai.questionnaire import QuestionnaireHandler
from src.db.tracker import JobTracker
from src.config.settings import AppConfig
from src.utils.logger import info, success, error, warning

_job_client: Optional[JobClient] = None
_tracker: Optional[JobTracker] = None
_questionnaire_handler: Optional[QuestionnaireHandler] = None
_config: Optional[AppConfig] = None
_apply_delay: float = 3.0
_ask_user_fn = None
_apply_lock = threading.Lock()


def init_apply_tool(
    job_client: JobClient,
    tracker: JobTracker,
    questionnaire_handler: QuestionnaireHandler,
    config: AppConfig,
    delay: float = 3.0,
    ask_user_fn=None,
) -> None:
    global _job_client, _tracker, _questionnaire_handler, _config, _apply_delay, _ask_user_fn
    _job_client = job_client
    _tracker = tracker
    _questionnaire_handler = questionnaire_handler
    _config = config
    _apply_delay = delay
    _ask_user_fn = ask_user_fn


@tool
def apply_to_job(job_id: str, job_title: str = "", company: str = "") -> str:
    """Apply to a specific job on Naukri.com by its job ID.
    Handles screening questions automatically, asking the user for sensitive ones.

    Args:
        job_id: The exact Naukri job ID from search results (do not invent or modify it)
        job_title: Title of the job (for logging)
        company: Company name (for logging)
    """
    if not _job_client or not _tracker:
        return "Error: Apply tool not initialized."

    with _apply_lock:
        if _tracker.has_applied(job_id):
            return f"Already applied to {job_title} at {company} (job_id: {job_id})."

        daily_count = _tracker.get_applied_count_today()
        if _config and daily_count >= _config.apply.daily_limit:
            return f"Daily apply limit reached ({_config.apply.daily_limit}). Try again tomorrow."

        info(f"Applying to: {job_title} at {company}...")

        result = _job_client.apply_to_job(job_id)

        if result.get("needs_questionnaire"):
            info("Job has screening questions — answering them...")
            questionnaire = result["questionnaire"]
            questions = questionnaire.get("questions", questionnaire if isinstance(questionnaire, list) else [])

            answers = _questionnaire_handler.answer_questions(questions, ask_user_fn=_ask_user_fn)
            result = _job_client.apply_to_job(job_id, answers=answers)

        if result.get("success"):
            _tracker.mark_applied(job_id, status="applied")
            success(f"Applied to {job_title} at {company}!")
            time.sleep(_apply_delay)
            return f"Successfully applied to {job_title} at {company}."

        err = result.get("error", "Unknown error")
        if result.get("auth_error"):
            error(err)
            return f"AUTHENTICATION ERROR: {err} Stop applying immediately and inform the user."

        _tracker.mark_applied(job_id, status="failed", error_msg=err)
        error(f"Failed to apply to {job_title}: {err}")
        return f"Failed to apply to {job_title} at {company}: {err}"
