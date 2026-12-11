import threading
import time
import uuid
from datetime import datetime
from typing import Callable, Optional

from langchain_core.tools import tool
from langgraph.prebuilt import create_react_agent

from src.ai.planner import generate_refreshed_headline
from src.ai.questionnaire import QuestionnaireHandler
from src.ai.scorer import score_jobs
from src.client.job_client import JobClient
from src.client.naukri_auth import NaukriAuth
from src.client.profile_client import ProfileClient
from src.config.settings import AppConfig, get_gemini_api_key, populate_from_naukri_profile
from src.db.repository import DatabaseRepository


class UserSkippedQuestion(Exception):
    """Raised when the user skips an interactive screening question in chat."""


CHAT_SYSTEM_PROMPT = """You are the user's personal Naukri Job Automation Assistant inside an interactive chat UI.
You act on behalf of the user: searching latest jobs, scoring them against their profile, applying to jobs, updating their Naukri headline, and answering employer screening questions.

CRITICAL RULES FOR SCREENING QUESTIONS:
- When you call `apply_to_job_interactive`, it automatically answers screening questions using the candidate's profile, Q&A memory, and AI.
- If a question is sensitive or NOT in AI's knowledge, the tool automatically pauses and asks the user directly in the chat, then caches their answer for future jobs.
- Always share clear results: job titles, companies, scores, what was auto-answered, and whether each application succeeded or failed.
- Respect veto lists, external apply rules, and daily limits. If authentication expires (401), tell the user immediately to reconnect on the Login page.
- Be concise, helpful, and transparent.
"""

WELCOME_MESSAGE = (
    "Hi! I'm your Naukri AI Assistant. Tell me what you'd like to do — for example, "
    "search & apply to latest jobs, check your application summary, or refresh your Naukri headline. "
    "Whenever a job asks screening questions, I'll answer what I know from your profile and ask you right here for anything else."
)


class ChatSessionManager:
    """Per-user interactive chat sessions persisted in SQLite with screening-question pause/resume."""

    def __init__(self, repo: DatabaseRepository, event_cb: Optional[Callable[[dict], None]] = None):
        self.repo = repo
        self.event_cb = event_cb
        self._lock = threading.RLock()
        self._runtime: dict[int, dict] = {}

    def _slot(self, user_id: int) -> dict:
        with self._lock:
            if user_id not in self._runtime:
                self._runtime[user_id] = {"busy": False, "waiting": None}
            return self._runtime[user_id]

    def _broadcast(self, user_id: int, kind: str, **data) -> None:
        if self.event_cb:
            try:
                self.event_cb({
                    "ts": datetime.now().isoformat(timespec="seconds"),
                    "user_id": user_id,
                    "kind": kind,
                    **data,
                })
            except Exception:
                pass

    def _ensure_welcome(self, user_id: int) -> list[dict]:
        msgs = self.repo.get_chat_messages(limit=150, user_id=user_id)
        if not msgs:
            welcome_id = f"welcome-u{user_id}"
            self.repo.add_chat_message(welcome_id, "assistant", WELCOME_MESSAGE, kind="text", user_id=user_id)
            msgs = self.repo.get_chat_messages(limit=150, user_id=user_id)
        return msgs

    def _add_message(self, user_id: int, role: str, content: str, kind: str = "text", **meta) -> dict:
        msg_id = uuid.uuid4().hex[:12]
        self.repo.add_chat_message(msg_id, role, content, kind=kind, meta=meta or None, user_id=user_id)
        msg = {
            "id": msg_id,
            "role": role,
            "kind": kind,
            "content": content,
            "ts": datetime.now().isoformat(timespec="seconds"),
            **({"meta": meta} if meta else {}),
        }
        self._broadcast(user_id, "chat_message", message=content, chat_message=msg)
        return msg

    def get_state(self, user_id: int = 1) -> dict:
        msgs = self._ensure_welcome(user_id)
        slot = self._slot(user_id)
        with self._lock:
            waiting = slot["waiting"]
            waiting_info = (
                {
                    "question_id": waiting["question_id"],
                    "job_id": waiting["job_id"],
                    "job_title": waiting["job_title"],
                    "company": waiting["company"],
                    "question_text": waiting["question_text"],
                    "options": waiting["options"],
                }
                if waiting
                else None
            )
            return {
                "messages": msgs,
                "busy": slot["busy"],
                "waiting_question": waiting_info,
            }

    def clear(self, user_id: int = 1) -> dict:
        slot = self._slot(user_id)
        with self._lock:
            if slot["waiting"]:
                slot["waiting"]["answer"] = ""
                slot["waiting"]["event"].set()
                slot["waiting"] = None
        self.repo.clear_chat_messages(user_id=user_id)
        return self.get_state(user_id=user_id)

    def _ask_user_in_chat(
        self,
        job_id: str,
        job_title: str,
        company: str,
        question_text: str,
        options: list,
        run_id: str = "chat",
        user_id: int = 1,
    ) -> str:
        opt_labels = [
            str(o.get("label", o.get("value", ""))) if isinstance(o, dict) else str(o)
            for o in (options or [])
        ]
        q_id = self.repo.add_pending_question(
            run_id=run_id,
            job_id=job_id,
            job_title=job_title,
            company=company,
            question_text=question_text,
            options=opt_labels,
            user_id=user_id,
        )
        wait_event = threading.Event()
        slot = self._slot(user_id)
        with self._lock:
            slot["waiting"] = {
                "question_id": q_id,
                "job_id": job_id,
                "job_title": job_title,
                "company": company,
                "question_text": question_text,
                "options": opt_labels,
                "event": wait_event,
                "answer": None,
            }

        self._add_message(
            user_id,
            role="assistant",
            kind="question",
            content=(
                f"While applying to **{job_title or job_id}**"
                f"{f' at {company}' if company else ''}, the employer asked:\n\n"
                f"**{question_text}**\n\n"
                "Reply below (or type `skip` to skip this job). I'll save your answer for future jobs."
            ),
            question_id=q_id,
            job_id=job_id,
            job_title=job_title,
            company=company,
            options=opt_labels,
        )
        self._broadcast(user_id, "question_needed", question_id=q_id, job_id=job_id, message=question_text)

        answered = wait_event.wait(timeout=600)
        with self._lock:
            ans = (slot["waiting"] or {}).get("answer") if answered else ""
            slot["waiting"] = None

        if not ans or ans.strip().lower() in {"skip", "pass", "cancel"}:
            self.repo.resolve_pending_question(q_id, answer="", status="skipped", user_id=user_id)
            raise UserSkippedQuestion(question_text)

        self.repo.resolve_pending_question(q_id, answer=ans, status="answered", user_id=user_id)
        return ans

    def send_user_message(self, text: str, user_id: int = 1) -> dict:
        clean = text.strip()
        if not clean:
            return self.get_state(user_id=user_id)

        self._ensure_welcome(user_id)
        self._add_message(user_id, "user", clean)

        slot = self._slot(user_id)
        with self._lock:
            if slot["waiting"] is not None:
                slot["waiting"]["answer"] = clean
                slot["waiting"]["event"].set()
                return self.get_state(user_id=user_id)

            if slot["busy"]:
                self._add_message(
                    user_id,
                    "assistant",
                    "I'm still finishing the previous request — please wait a moment.",
                )
                return self.get_state(user_id=user_id)

            slot["busy"] = True

        threading.Thread(
            target=self._process_turn,
            args=(user_id, clean),
            daemon=True,
            name=f"chat-agent-u{user_id}",
        ).start()
        return self.get_state(user_id=user_id)

    def _build_tools(
        self,
        user_id: int,
        config: AppConfig,
        job_client: Optional[JobClient],
        profile_client: Optional[ProfileClient],
        gemini_key: str,
        run_id: str,
        run_state: dict,
    ):
        repo = self.repo
        manager = self

        def _log_step(kind: str, message: str, **extra) -> None:
            run_state["logs"].append({
                "ts": datetime.now().isoformat(timespec="seconds"),
                "kind": kind,
                "message": message,
                **extra,
            })
            try:
                repo.add_run_event(run_id, kind, message, payload=extra, user_id=user_id)
            except Exception:
                pass

        @tool
        def search_and_score_jobs(keyword: str, location: str = "", experience: int = 1, pages: int = 1) -> str:
            """Search latest jobs on Naukri and score them 0-100 against the user's profile."""
            if not job_client:
                return "Not authenticated. Please reconnect your Naukri session on the Login page."

            _log_step("searching", f"Searching '{keyword}' in '{location or 'All'}' (exp {experience}y)...", keyword=keyword, location=location, experience=experience)
            manager._add_message(
                user_id,
                "assistant",
                f"Searching Naukri for '{keyword}' in '{location or 'All'}' (exp {experience}y)...",
                kind="status",
            )
            manager._broadcast(
                user_id,
                "searching",
                message=f"Searching '{keyword}' in '{location or 'All'}'...",
                keyword=keyword,
                location=location,
                experience=experience,
            )

            all_jobs = []
            p = 1
            while pages <= 0 or p <= pages:
                batch, _ = job_client.search_jobs(
                    keyword=keyword,
                    location=location,
                    experience=experience,
                    page=p,
                    results_per_page=20,
                    job_age=config.scheduler.job_search.job_age_days,
                )
                all_jobs.extend(batch)
                if len(batch) < 20:
                    break
                p += 1
                time.sleep(config.apply.delay_between_searches)

            applied_ids = repo.get_all_applied_job_ids(user_id=user_id)
            fresh = [j for j in all_jobs if j.job_id not in applied_ids]
            repo.log_search(keyword, location, len(fresh), run_id=run_id, user_id=user_id)
            run_state["jobs_found"] += len(fresh)

            if not fresh:
                _log_step("search_result", f"No new jobs found for '{keyword}' ({location or 'All'})", keyword=keyword, location=location, count=0)
                manager._add_message(
                    user_id,
                    "assistant",
                    f"No new jobs found for '{keyword}' ({location or 'All'}).",
                    kind="status",
                )
                return f"No unapplied jobs found for '{keyword}' in '{location or 'All'}'."

            scored = score_jobs(fresh, config, api_key=gemini_key)
            repo.save_jobs(scored, search_query=f"{keyword} | {location}", user_id=user_id)
            scored.sort(key=lambda j: j.ai_score, reverse=True)

            job_cards = [
                {
                    "job_id": j.job_id,
                    "title": j.title,
                    "company": j.company,
                    "location": j.location,
                    "salary": j.salary,
                    "ai_score": round(j.ai_score),
                    "score_reason": j.score_reason,
                    "is_external_apply": j.is_external_apply,
                }
                for j in scored[:8]
            ]
            _log_step("search_result", f"Found {len(scored)} jobs for '{keyword}' ({location or 'All'})", keyword=keyword, location=location, count=len(scored), jobs=job_cards)
            manager._add_message(
                user_id,
                "assistant",
                f"Returned {len(scored)} jobs for '{keyword}' ({location or 'All'}):",
                kind="search_results",
                keyword=keyword,
                location=location,
                total=len(scored),
                jobs=job_cards,
            )
            manager._broadcast(
                user_id,
                "search_result",
                message=f"Found {len(scored)} jobs for '{keyword}' ({location or 'All'})",
                keyword=keyword,
                location=location,
                count=len(scored),
                jobs=job_cards,
            )

            lines = [f"Found {len(scored)} jobs for '{keyword}' ({location or 'All'}):"]
            for j in scored[:12]:
                ext = " [EXTERNAL APPLY]" if j.is_external_apply else ""
                lines.append(
                    f"- [ID: {j.job_id}] Score {j.ai_score:.0f}/100: {j.title} at {j.company} ({j.location}, {j.salary or 'N/A'}){ext} — {j.score_reason}"
                )
            return "\n".join(lines)

        @tool
        def apply_to_job_interactive(job_id: str, job_title: str = "", company: str = "") -> str:
            """Apply to a job by exact job_id. Automatically answers known screening questions and pauses to ask the user in chat for unknown/sensitive ones."""
            if not job_client:
                return "Not authenticated. Please reconnect your Naukri session."

            if repo.has_applied(job_id, user_id=user_id):
                run_state["jobs_skipped"] += 1
                return f"Already applied to {job_title or job_id}."

            if repo.get_applied_count_today(user_id=user_id) >= config.apply.daily_limit:
                return f"Daily apply limit reached ({config.apply.daily_limit})."

            _log_step("applying", f"Applying to {job_title or job_id} at {company}", job_id=job_id)
            manager._add_message(
                user_id,
                "assistant",
                f"Applying to **{job_title or job_id}**{f' at {company}' if company else ''}...",
                kind="status",
            )
            result = job_client.apply_to_job(job_id)

            if result.get("needs_questionnaire"):
                questionnaire = result["questionnaire"]
                questions = questionnaire.get(
                    "questions", questionnaire if isinstance(questionnaire, list) else []
                )
                q_handler = QuestionnaireHandler(config, repo=repo, user_id=user_id, api_key=gemini_key)

                def _ask_fn(q_text: str, opts: list = None) -> str:
                    _log_step("question_needed", f"Asked user: {q_text}", job_id=job_id)
                    return manager._ask_user_in_chat(
                        job_id, job_title, company, q_text, opts or [], run_id=run_id, user_id=user_id
                    )

                try:
                    answers = q_handler.answer_questions(questions, ask_user_fn=_ask_fn)
                except UserSkippedQuestion:
                    run_state["jobs_skipped"] += 1
                    _log_step("skipped", f"Skipped {job_title or job_id} (user skipped question)", job_id=job_id)
                    return f"Skipped {job_title or job_id} because the user skipped the screening question."

                if q_handler.last_auto_answered:
                    summary_qa = "; ".join(
                        f"{item['question']} -> {item['answer']} ({item['source']})"
                        for item in q_handler.last_auto_answered
                    )
                    _log_step("qa_auto", f"Auto-answered: {summary_qa}", job_id=job_id)
                    manager._add_message(
                        user_id,
                        "assistant",
                        f"Auto-answered screening questions: {summary_qa}",
                        kind="status",
                    )

                result = job_client.apply_to_job(job_id, answers=answers)

            if result.get("auth_error"):
                _log_step("auth_required", result.get("error", "401 Unauthorized"))
                return f"AUTHENTICATION ERROR: {result.get('error')}"

            if result.get("success"):
                run_state["jobs_applied"] += 1
                repo.mark_applied(job_id, status="applied", run_id=run_id, user_id=user_id)
                _log_step("applied", f"Applied to {job_title or job_id} at {company}", job_id=job_id)
                manager._broadcast(user_id, "applied", job_id=job_id, message=f"Applied to {job_title or job_id}")
                time.sleep(config.apply.delay_between_applies)
                return f"Successfully applied to {job_title or job_id} at {company}!"

            err = result.get("error", "Apply failed")
            run_state["jobs_failed"] += 1
            repo.mark_applied(job_id, status="failed", error_msg=err, run_id=run_id, user_id=user_id)
            _log_step("apply_failed", f"Failed {job_title or job_id}: {err}", job_id=job_id)
            return f"Failed to apply to {job_title or job_id}: {err}"

        @tool
        def get_profile_and_status() -> str:
            """Return the user's synced Naukri profile, today's apply count, and pending question count."""
            u = config.user_data
            stats = repo.get_dashboard_stats(user_id=user_id)
            return (
                f"Name: {u.name}\n"
                f"Role: {u.current_designation} at {u.current_company}\n"
                f"Experience: {u.total_experience}\n"
                f"IT Skills: {', '.join(u.it_skills)}\n"
                f"Key Skills: {', '.join(u.skills)}\n"
                f"Preferred Locations: {', '.join(u.preferred_locations)}\n"
                f"Applied Today: {stats['applied_today']} / {config.apply.daily_limit}\n"
                f"Total Applied: {stats['total_applied']}\n"
                f"Pending Questions: {stats['pending_questions']}"
            )

        @tool
        def get_recent_applications(limit: int = 10) -> str:
            """Return recently applied/failed jobs from the database."""
            apps = repo.get_applied_jobs(limit=limit, user_id=user_id)
            if not apps:
                return "No applications recorded yet."
            return "\n".join(
                f"- {a['title']} at {a['company']} — {a['status']} ({a['applied_at']})"
                for a in apps
            )

        @tool
        def refresh_profile_headline(mode: str = "ai_refresh") -> str:
            """Refresh the user's Naukri resume headline ('touch' or 'ai_refresh') to boost recruiter visibility."""
            if not profile_client:
                return "Not authenticated. Please reconnect your Naukri session."
            headline = (
                generate_refreshed_headline(config, api_key=gemini_key)
                if mode == "ai_refresh"
                else config.user_data.headline
            )
            if not headline:
                return "No existing headline found to update."
            if profile_client.update_headline(headline):
                config.user_data.headline = headline
                repo.log_profile_update(source="chat", mode=mode, headline=headline, status="success", run_id=run_id, user_id=user_id)
                return f"Updated Naukri headline ({mode}): {headline}"
            repo.log_profile_update(source="chat", mode=mode, headline=headline, status="failed", run_id=run_id, user_id=user_id)
            return "Failed to update headline on Naukri."

        @tool
        def read_job_description(job_id: str) -> str:
            """Fetch and read the full job description for a specific Naukri job_id."""
            if not job_client:
                return "Not authenticated. Please reconnect your Naukri session."
            desc = job_client.fetch_job_description(job_id)
            if job_client.details_blocked_by_recaptcha:
                return "Blocked: Naukri triggered a reCAPTCHA challenge on job details (406). Use the search description/tags instead."
            if not desc:
                return f"Could not fetch job description for job {job_id}."
            return desc[:3000]

        return [
            get_profile_and_status,
            search_and_score_jobs,
            read_job_description,
            apply_to_job_interactive,
            get_recent_applications,
            refresh_profile_headline,
        ]

    def _process_turn(self, user_id: int, user_text: str) -> None:
        run_id = uuid.uuid4().hex[:12]
        run_state = {
            "jobs_found": 0,
            "jobs_applied": 0,
            "jobs_skipped": 0,
            "jobs_failed": 0,
            "logs": [{"ts": datetime.now().isoformat(timespec="seconds"), "kind": "user_prompt", "message": user_text}],
        }
        run_created = False
        slot = self._slot(user_id)
        try:
            config = self.repo.load_user_config(user_id)
            user_row = self.repo.get_user(user_id) or {}
            gemini_key = str(user_row.get("gemini_api_key") or "") or get_gemini_api_key()
            nauk_at, nauk_rt = self.repo.get_latest_naukri_tokens(user_id)

            auth = NaukriAuth(
                nauk_at=nauk_at,
                nauk_rt=nauk_rt,
                on_tokens_updated=lambda at, rt: self.repo.update_naukri_tokens(user_id, at, rt),
            )
            job_client = None
            profile_client = None
            if auth.restore_session():
                session, _ = auth.get_authenticated_session()
                job_client = JobClient(session, auth.token, refresh_token_fn=auth.refresh_session)
                profile_client = ProfileClient(session, auth.token)
                profile = profile_client.fetch_full_profile()
                if profile:
                    self.repo.save_naukri_profile(user_id, profile)
                    config = populate_from_naukri_profile(config, profile)
                    self.repo.save_user_config(user_id, config)

            if not gemini_key:
                self._fallback_turn(user_id, user_text, config, job_client, profile_client)
                return

            self.repo.create_agent_run(run_id, run_type="chat_agent", user_id=user_id)
            self.repo.add_run_event(run_id, "user_prompt", user_text, user_id=user_id)
            run_created = True

            from langchain_google_genai import ChatGoogleGenerativeAI
            llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key=gemini_key)
            tools = self._build_tools(user_id, config, job_client, profile_client, gemini_key, run_id, run_state)

            u = config.user_data
            sys_prompt = (
                f"{CHAT_SYSTEM_PROMPT}\n\n"
                f"Candidate Summary: {u.name} | {u.current_designation} ({u.total_experience}) | "
                f"IT Skills: {', '.join(u.it_skills[:12])} | Locations: {', '.join(config.search.locations)} | "
                f"Threshold: {config.apply.score_threshold} | Daily Limit: {config.apply.daily_limit}"
            )
            agent = create_react_agent(llm, tools, prompt=sys_prompt)

            history = [
                {"role": m["role"], "content": m["content"]}
                for m in self.repo.get_chat_messages(limit=24, user_id=user_id)[-12:]
                if m["role"] in ("user", "assistant") and m.get("kind") == "text"
            ]

            res = agent.invoke({"messages": history}, config={"recursion_limit": 40})
            msgs = res.get("messages", [])
            reply = "Done."
            if msgs:
                last = msgs[-1]
                raw = last.content if hasattr(last, "content") else str(last)
                if isinstance(raw, list):
                    raw = "\n".join(
                        p.get("text", str(p)) if isinstance(p, dict) else str(p) for p in raw
                    )
                reply = str(raw).strip() or "Done."

            self.repo.add_run_event(run_id, "reply", reply[:400], user_id=user_id)
            run_state["logs"].append({"ts": datetime.now().isoformat(timespec="seconds"), "kind": "reply", "message": reply[:400]})
            self.repo.finish_agent_run(
                run_id,
                status="completed",
                summary=f"Chat: {user_text[:80]} — applied {run_state['jobs_applied']}, found {run_state['jobs_found']}",
                jobs_found=run_state["jobs_found"],
                jobs_applied=run_state["jobs_applied"],
                jobs_skipped=run_state["jobs_skipped"],
                jobs_failed=run_state["jobs_failed"],
                logs=run_state["logs"],
            )
            self._add_message(user_id, "assistant", reply)
        except Exception as exc:
            if run_created:
                self.repo.add_run_event(run_id, "error", str(exc), user_id=user_id)
                self.repo.finish_agent_run(
                    run_id,
                    status="failed",
                    summary=str(exc),
                    jobs_found=run_state["jobs_found"],
                    jobs_applied=run_state["jobs_applied"],
                    jobs_skipped=run_state["jobs_skipped"],
                    jobs_failed=run_state["jobs_failed"],
                    logs=run_state["logs"],
                )
            self._add_message(user_id, "assistant", f"Sorry, I hit an error: {exc}")
        finally:
            with self._lock:
                slot["busy"] = False
            self._broadcast(user_id, "chat_done", message="Chat turn finished")

    def _fallback_turn(
        self,
        user_id: int,
        user_text: str,
        config: AppConfig,
        job_client: Optional[JobClient],
        profile_client: Optional[ProfileClient],
    ) -> None:
        low = user_text.lower()
        if "headline" in low or "refresh profile" in low:
            if not profile_client:
                self._add_message(user_id, "assistant", "Please reconnect your Naukri session first on the Login page.")
                return
            hl = config.user_data.headline
            ok = bool(hl and profile_client.update_headline(hl))
            self._add_message(
                user_id,
                "assistant",
                f"Headline refreshed: {hl}" if ok else "Could not refresh headline.",
            )
            return

        if "history" in low or "summary" in low or "applied" in low:
            stats = self.repo.get_dashboard_stats(user_id=user_id)
            apps = self.repo.get_applied_jobs(limit=5, user_id=user_id)
            lines = [
                f"Applied today: {stats['applied_today']} / {config.apply.daily_limit} (Total: {stats['total_applied']})"
            ]
            for a in apps:
                lines.append(f"- {a['title']} at {a['company']} ({a['status']})")
            self._add_message(user_id, "assistant", "\n".join(lines))
            return

        if not job_client:
            self._add_message(user_id, "assistant", "Please reconnect your Naukri session on the Login page first.")
            return

        kw = (config.search.keywords or ["Software Engineer"])[0]
        loc = (config.search.locations or [""])[0]
        jobs, _ = job_client.search_jobs(kw, loc, experience=1, page=1, job_age=3)
        self.repo.save_jobs(jobs, search_query=f"{kw} | {loc}", user_id=user_id)
        if not jobs:
            self._add_message(user_id, "assistant", f"No jobs found for '{kw}' in '{loc or 'All'}'.")
            return
        top = "\n".join(f"- [{j.job_id}] {j.title} at {j.company} ({j.location})" for j in jobs[:8])
        self._add_message(user_id, "assistant", f"Found {len(jobs)} jobs for '{kw}':\n{top}")
