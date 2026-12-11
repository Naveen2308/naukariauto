import random
import time
import uuid
from datetime import datetime
from typing import Callable, Optional

from rich.markup import escape as rich_escape

from src.ai.planner import generate_refreshed_headline, generate_search_plan, refine_queries_with_filters
from src.ai.questionnaire import QuestionnaireHandler
from src.ai.scorer import evaluate_job_fit, is_experience_compatible, score_jobs
from src.client.job_client import Job, JobClient
from src.client.naukri_auth import NaukriAuth
from src.client.profile_client import ProfileClient
from src.config.settings import AppConfig, populate_from_naukri_profile
from src.db.repository import DatabaseRepository
from src.utils.logger import error as log_error, info as log_info, success as log_success, warning as log_warning


class SensitiveQuestionPending(Exception):
    """Raised when an autonomous run encounters an unanswered sensitive question."""


EventCallback = Optional[Callable[[dict], None]]


def _is_already_applied(job: Job, applied_ids: set[str]) -> bool:
    return job.job_id in applied_ids


def _pre_filter_reason(job: Job, config: AppConfig, applied_ids: set[str]) -> str:
    """Return a pre-filter category if a job is factually ineligible before AI scoring."""
    if _is_already_applied(job, applied_ids):
        return "already applied"
    if config.apply.skip_external_apply and job.is_external_apply:
        return "external redirect"

    company_lower = (job.company or "").lower()
    if any(b and b.lower() in company_lower for b in config.veto.companies):
        return "vetoed"

    title_lower = (job.title or "").lower()
    if any(kw and kw.lower() in title_lower for kw in config.veto.title_keywords):
        return "vetoed"

    exp_ok, _ = is_experience_compatible(job.experience, config)
    if not exp_ok:
        return "experience mismatch"
    return ""


class AutonomousRunner:
    """Executes non-blocking per-user AI search, scoring, apply, and profile refresh workflows."""

    def __init__(
        self,
        repo: DatabaseRepository,
        user_id: int = 1,
        event_cb: EventCallback = None,
    ):
        self.repo = repo
        self.user_id = user_id
        self.event_cb = event_cb

    def _emit(
        self,
        logs: list[dict],
        kind: str,
        message: str,
        run_id: Optional[str] = None,
        persist_event: bool = True,
        **data,
    ) -> None:
        entry = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "user_id": self.user_id,
            "kind": kind,
            "message": message,
            **data,
        }
        logs.append(entry)
        run_tag = f"u{self.user_id}" + (f" #{run_id}" if run_id else "")
        plain_line = rich_escape(f"[{run_tag}] [{kind.upper()}] {message}")
        if kind in ("applied", "run_finished", "profile_updated"):
            log_success(plain_line)
        elif kind in ("auth_required", "apply_failed"):
            log_error(plain_line)
        elif kind in ("question_needed", "limit_reached", "skip_summary"):
            log_warning(plain_line)
        else:
            log_info(plain_line)

        if persist_event and run_id:
            try:
                self.repo.add_run_event(run_id, kind, message, payload=data, user_id=self.user_id)
            except Exception:
                pass
        if self.event_cb:
            try:
                self.event_cb(entry)
            except Exception:
                pass

    def _build_clients(
        self,
        logs: list[dict],
        run_id: Optional[str] = None,
    ) -> Optional[tuple[NaukriAuth, JobClient, ProfileClient, AppConfig, str]]:
        config = self.repo.load_user_config(self.user_id)
        user_row = self.repo.get_user(self.user_id) or {}
        gemini_key = str(user_row.get("gemini_api_key") or "")
        nauk_at, nauk_rt = self.repo.get_latest_naukri_tokens(self.user_id)

        auth = NaukriAuth(
            nauk_at=nauk_at,
            nauk_rt=nauk_rt,
            on_tokens_updated=lambda at, rt: self.repo.update_naukri_tokens(self.user_id, at, rt),
        )
        if not auth.restore_session():
            self._emit(
                logs,
                "auth_required",
                "Naukri session expired or missing. Reconnect in Login.",
                run_id=run_id,
            )
            return None

        session, _ = auth.get_authenticated_session()
        job_client = JobClient(session, auth.token, refresh_token_fn=auth.refresh_session)
        profile_client = ProfileClient(session, auth.token)
        return auth, job_client, profile_client, config, gemini_key

    def run_search_and_apply(
        self,
        run_type: str = "manual_agent",
        auto_apply: bool = True,
        max_applies: Optional[int] = None,
        job_age_days: Optional[int] = None,
        custom_keywords: Optional[list[str]] = None,
        custom_locations: Optional[list[str]] = None,
    ) -> dict:
        run_id = uuid.uuid4().hex[:12]
        logs: list[dict] = []
        self.repo.create_agent_run(run_id, run_type=run_type, user_id=self.user_id)
        self._emit(logs, "run_started", f"Started {run_type.replace('_', ' ')} run", run_id=run_id)

        clients = self._build_clients(logs, run_id=run_id)
        if not clients:
            summary = "Session expired or missing — re-authentication required."
            self.repo.finish_agent_run(run_id, status="auth_required", summary=summary, logs=logs)
            return {"run_id": run_id, "status": "auth_required", "summary": summary, "logs": logs}

        _, job_client, profile_client, config, gemini_key = clients

        profile = profile_client.fetch_full_profile()
        if profile:
            self.repo.save_naukri_profile(self.user_id, profile)
            config = populate_from_naukri_profile(config, profile)
            self.repo.save_user_config(self.user_id, config)
            self._emit(
                logs,
                "profile_synced",
                f"Synced profile: {profile.name} ({profile.profile_score}/100)",
                run_id=run_id,
            )

        if custom_keywords:
            config.search.keywords = custom_keywords
        if custom_locations:
            config.search.locations = custom_locations

        recent_searches = self.repo.get_search_history(limit=25, user_id=self.user_id)
        plan = generate_search_plan(
            config,
            max_queries=None,
            api_key=gemini_key,
            recent_searches=recent_searches,
        )
        plan_desc = " | ".join(
            f"[{q.get('search_type', 'auto')}] {q['keyword']} @ {q.get('location') or 'All'}"
            for q in plan
        )
        self._emit(
            logs,
            "plan_ready",
            f"AI planned {len(plan)} diverse queries: {plan_desc}",
            run_id=run_id,
            queries=plan,
        )

        age_filter = job_age_days if job_age_days is not None else config.scheduler.job_search.job_age_days
        seen_ids: set[str] = set()
        discovered: list[Job] = []
        applied_ids = self.repo.get_all_applied_job_ids(user_id=self.user_id)
        available_clusters: dict = {}
        filters_refined = False

        for q_idx, q in enumerate(plan):
            kw = q["keyword"]
            loc = q.get("location", "")
            exp = q.get("experience", config.search.experience_min)
            stype = q.get("search_type", "auto")
            q_filters = q.get("filters") or {}

            # The first query runs unfiltered on purpose: its response carries Naukri's
            # live filter clusters, which the AI then maps onto the remaining queries.
            if q_idx == 1 and available_clusters and not filters_refined:
                filters_refined = True
                remaining = plan[q_idx:]
                refined = refine_queries_with_filters(
                    remaining, available_clusters, config, api_key=gemini_key
                )
                if refined:
                    plan[q_idx:] = refined
                    q = plan[q_idx]
                    kw = q["keyword"]
                    loc = q.get("location", "")
                    exp = q.get("experience", config.search.experience_min)
                    stype = q.get("search_type", "auto")
                    q_filters = q.get("filters") or {}
                    self._emit(
                        logs,
                        "filters_refined",
                        f"AI refined {len(refined)} remaining queries with live Naukri filters.",
                        run_id=run_id,
                    )

            filter_desc = ""
            if q_filters:
                filter_desc = f" filters={q_filters}"
            self._emit(
                logs,
                "searching",
                f"[{stype}] Searching '{kw}' in '{loc or 'All'}' (exp {exp}y, last {age_filter}d{filter_desc})...",
                run_id=run_id,
                keyword=kw,
                location=loc,
                experience=exp,
                search_type=stype,
            )
            query_jobs: list[Job] = []
            max_pages = config.search.pages_per_query
            page = 1
            while max_pages <= 0 or page <= max_pages:
                batch, clusters = job_client.search_jobs(
                    keyword=kw,
                    location=loc,
                    experience=exp,
                    page=page,
                    results_per_page=config.search.results_per_page,
                    job_age=age_filter,
                    filters=q_filters if q_filters else None,
                )
                if not available_clusters and clusters:
                    available_clusters = clusters
                query_jobs.extend(batch)
                if len(batch) < config.search.results_per_page:
                    break
                page += 1
                time.sleep(config.apply.delay_between_searches)

            new_for_query = [j for j in query_jobs if j.job_id not in seen_ids]
            for j in new_for_query:
                seen_ids.add(j.job_id)
                discovered.append(j)

            self.repo.save_jobs(new_for_query, search_query=f"[{stype}] {kw} | {loc}", user_id=self.user_id)
            self.repo.log_search(kw, loc, len(new_for_query), run_id=run_id, user_id=self.user_id)
            sample_titles = ", ".join(f"{j.title} @ {j.company}" for j in new_for_query[:3])
            sample_note = f" — Top: {sample_titles}" if sample_titles else ""
            self._emit(
                logs,
                "search_result",
                f"[{stype}] '{kw}' ({loc or 'All'}) -> {len(new_for_query)} new unique jobs "
                f"({len(query_jobs)} raw){sample_note}",
                run_id=run_id,
                keyword=kw,
                location=loc,
                search_type=stype,
                count=len(new_for_query),
                jobs=[
                    {
                        "job_id": j.job_id,
                        "title": j.title,
                        "company": j.company,
                        "location": j.location,
                        "salary": j.salary,
                        "experience": j.experience,
                        "tags": j.tags[:5],
                        "is_external_apply": j.is_external_apply,
                    }
                    for j in new_for_query[:15]
                ],
            )

        skip_reasons: dict[str, int] = {
            "already applied": 0,
            "external redirect": 0,
            "vetoed": 0,
            "experience mismatch": 0,
        }
        candidates: list[Job] = []
        for job in discovered:
            reason_key = _pre_filter_reason(job, config, applied_ids)
            if reason_key:
                skip_reasons[reason_key] = skip_reasons.get(reason_key, 0) + 1
                continue
            candidates.append(job)

        pre_filtered_count = sum(skip_reasons.values())
        if pre_filtered_count > 0:
            breakdown = ", ".join(f"{cnt} {label}" for label, cnt in skip_reasons.items() if cnt > 0)
            self._emit(
                logs,
                "skip_summary",
                f"Pre-filtered {pre_filtered_count} jobs ({breakdown}). Sending {len(candidates)} to AI for evaluation.",
                run_id=run_id,
            )
        skipped_count = pre_filtered_count

        if candidates:
            with_desc = sum(1 for j in candidates if j.description)
            self._emit(
                logs,
                "jds_loaded",
                f"Using search snippets for {with_desc}/{len(candidates)} candidates; full JDs will be read one-by-one before applying.",
                run_id=run_id,
            )

        self._emit(
            logs,
            "scoring",
            f"AI scoring {len(candidates)} eligible jobs against your profile & job descriptions...",
            run_id=run_id,
        )
        scored = score_jobs(candidates, config, api_key=gemini_key)
        for job in scored:
            self.repo.update_job_score(job.job_id, job.ai_score, job.score_reason, user_id=self.user_id)

        threshold = config.apply.score_threshold
        matched = sorted(
            [j for j in scored if j.ai_score >= threshold],
            key=lambda j: j.ai_score,
            reverse=True,
        )
        below_count = len(scored) - len(matched)
        top_preview = "; ".join(
            f"{j.title} @ {j.company} ({j.ai_score:.0f}/100: {j.score_reason})"
            for j in matched[:3]
        )
        score_msg = f"Matched {len(matched)}/{len(scored)} jobs >= {threshold} ({below_count} below threshold)."
        if top_preview:
            score_msg += f" Top: {top_preview}"
        self._emit(
            logs,
            "scored",
            score_msg,
            run_id=run_id,
            matched_count=len(matched),
        )

        applied_count = 0
        failed_count = 0
        auth_failed = False

        if auto_apply and matched:
            raw_cap = max_applies if max_applies is not None else config.scheduler.job_search.max_applies_per_run
            limit_per_run = raw_cap if raw_cap > 0 else config.apply.daily_limit
            q_handler = QuestionnaireHandler(config, repo=self.repo, user_id=self.user_id, api_key=gemini_key)
            recaptcha_notified = False
            base_delay = float(config.apply.delay_between_applies or 0.0)

            for job in matched:
                if applied_count >= limit_per_run:
                    self._emit(logs, "limit_reached", f"Reached per-run apply cap ({limit_per_run}).", run_id=run_id)
                    break

                if self.repo.get_applied_count_today(user_id=self.user_id) >= config.apply.daily_limit:
                    self._emit(logs, "limit_reached", f"Reached daily apply limit ({config.apply.daily_limit}).", run_id=run_id)
                    break

                if self.repo.has_applied(job.job_id, user_id=self.user_id):
                    skipped_count += 1
                    continue

                # Human-like step: open & read the single shortlisted JD before deciding
                if hasattr(job_client, "fetch_job_description") and (
                    getattr(job_client, "details_blocked_by_recaptcha", False) is not True
                ):
                    if base_delay > 0:
                        time.sleep(random.uniform(1.5, 3.5))
                    full_desc = job_client.fetch_job_description(job.job_id)
                    if full_desc:
                        job.description = full_desc
                        self.repo.save_job(job, user_id=self.user_id)
                    elif (
                        getattr(job_client, "details_blocked_by_recaptcha", False) is True
                        and not recaptcha_notified
                    ):
                        recaptcha_notified = True
                        self._emit(
                            logs,
                            "skip_summary",
                            "Job details gated by reCAPTCHA (406); continuing deep AI review using search snippets & skills.",
                            run_id=run_id,
                        )

                fit = evaluate_job_fit(job, config, api_key=gemini_key)
                job.ai_score = fit["score"]
                job.score_reason = fit["reason"]
                self.repo.update_job_score(job.job_id, fit["score"], fit["reason"], user_id=self.user_id)

                if not fit["apply"] or fit["score"] < threshold:
                    skipped_count += 1
                    self._emit(
                        logs,
                        "ai_review",
                        f"Skipped {job.title} @ {job.company} ({fit['score']:.0f}/100): {fit['reason']}",
                        run_id=run_id,
                        job_id=job.job_id,
                    )
                    continue

                self._emit(
                    logs,
                    "ai_review",
                    f"Approved {job.title} @ {job.company} ({fit['score']:.0f}/100): {fit['reason']}",
                    run_id=run_id,
                    job_id=job.job_id,
                )

                self._emit(
                    logs,
                    "applying",
                    f"Applying to {job.title} at {job.company} (score {job.ai_score:.0f})...",
                    run_id=run_id,
                    job_id=job.job_id,
                )
                result = job_client.apply_to_job(job.job_id)

                if result.get("needs_questionnaire"):
                    questionnaire = result["questionnaire"]
                    questions = questionnaire.get(
                        "questions", questionnaire if isinstance(questionnaire, list) else []
                    )

                    def _queue_sensitive(q_text: str, opts: list = None) -> str:
                        q_id = self.repo.add_pending_question(
                            run_id=run_id,
                            job_id=job.job_id,
                            job_title=job.title,
                            company=job.company,
                            question_text=q_text,
                            options=opts or [],
                            user_id=self.user_id,
                        )
                        self._emit(
                            logs,
                            "question_needed",
                            f"Question needed for {job.title} at {job.company}: {q_text}",
                            run_id=run_id,
                            question_id=q_id,
                            job_id=job.job_id,
                        )
                        raise SensitiveQuestionPending(q_text)

                    try:
                        answers = q_handler.answer_questions(questions, ask_user_fn=_queue_sensitive)
                        if q_handler.last_auto_answered:
                            qa_summary = "; ".join(
                                f"{item['question']} -> {item['answer']} ({item['source']})"
                                for item in q_handler.last_auto_answered
                            )
                            self._emit(
                                logs,
                                "qa_auto",
                                f"Auto-answered for {job.title}: {qa_summary}",
                                run_id=run_id,
                                job_id=job.job_id,
                            )
                        result = job_client.apply_to_job(job.job_id, answers=answers)
                    except SensitiveQuestionPending:
                        skipped_count += 1
                        continue

                if result.get("auth_error"):
                    auth_failed = True
                    self._emit(logs, "auth_required", result.get("error", "401 Unauthorized"), run_id=run_id)
                    break

                if result.get("success"):
                    applied_count += 1
                    self.repo.mark_applied(job.job_id, status="applied", run_id=run_id, user_id=self.user_id)
                    self._emit(logs, "applied", f"Applied to {job.title} at {job.company}!", run_id=run_id, job_id=job.job_id)
                    if base_delay > 0:
                        time.sleep(base_delay + random.uniform(0.5, 2.5))
                else:
                    failed_count += 1
                    err = result.get("error", "Apply failed")
                    self.repo.mark_applied(job.job_id, status="failed", error_msg=err, run_id=run_id, user_id=self.user_id)
                    self._emit(logs, "apply_failed", f"Failed {job.title}: {err}", run_id=run_id, job_id=job.job_id)

        status = "auth_required" if auth_failed else "completed"
        summary = (
            f"Found {len(discovered)} jobs, {len(matched)} matched >= {threshold}, "
            f"applied {applied_count}, skipped {skipped_count}, failed {failed_count}."
        )
        self._emit(logs, "run_finished", summary, run_id=run_id, status=status)
        self.repo.finish_agent_run(
            run_id=run_id,
            status=status,
            summary=summary,
            jobs_found=len(discovered),
            jobs_applied=applied_count,
            jobs_skipped=skipped_count,
            jobs_failed=failed_count,
            logs=logs,
        )
        return {
            "run_id": run_id,
            "user_id": self.user_id,
            "status": status,
            "summary": summary,
            "jobs_found": len(discovered),
            "matched": len(matched),
            "jobs_applied": applied_count,
            "jobs_skipped": skipped_count,
            "jobs_failed": failed_count,
            "logs": logs,
        }

    def run_profile_refresh(
        self,
        source: str = "manual",
        headline_mode: Optional[str] = None,
        custom_headline: Optional[str] = None,
    ) -> dict:
        run_id = uuid.uuid4().hex[:12]
        logs: list[dict] = []
        run_type = f"{source}_profile_refresh"
        self.repo.create_agent_run(run_id, run_type=run_type, user_id=self.user_id)
        self._emit(logs, "run_started", f"Started {run_type.replace('_', ' ')}", run_id=run_id)

        clients = self._build_clients(logs, run_id=run_id)
        if not clients:
            self.repo.log_profile_update(
                source=source,
                mode=headline_mode or "touch",
                headline="",
                status="auth_required",
                error_message="Session expired or missing",
                run_id=run_id,
                user_id=self.user_id,
            )
            self.repo.finish_agent_run(run_id, status="auth_required", summary="Session expired or missing", logs=logs)
            return {"run_id": run_id, "status": "auth_required", "message": "Naukri session expired or missing."}

        _, _, profile_client, config, gemini_key = clients
        profile = profile_client.fetch_full_profile()
        if profile:
            self.repo.save_naukri_profile(self.user_id, profile)
            config = populate_from_naukri_profile(config, profile)
            self.repo.save_user_config(self.user_id, config)

        mode = headline_mode or config.scheduler.profile_update.headline_mode
        if custom_headline and custom_headline.strip():
            headline = custom_headline.strip()
            mode = "custom"
        elif mode == "ai_refresh":
            headline = generate_refreshed_headline(config, api_key=gemini_key)
        else:
            headline = (profile.headline if profile else "") or config.user_data.headline

        if not headline:
            msg = "No existing headline found to refresh."
            self.repo.log_profile_update(
                source=source, mode=mode, headline="", status="failed",
                error_message=msg, run_id=run_id, user_id=self.user_id,
            )
            self.repo.finish_agent_run(run_id, status="failed", summary=msg, logs=logs)
            return {"run_id": run_id, "status": "failed", "message": msg}

        ok = profile_client.update_headline(headline)
        if ok:
            config.user_data.headline = headline
            if profile:
                profile.headline = headline
                self.repo.save_naukri_profile(self.user_id, profile)
            self.repo.log_profile_update(
                source=source, mode=mode, headline=headline, status="success",
                run_id=run_id, user_id=self.user_id,
            )
            self._emit(logs, "profile_updated", f"Naukri profile refreshed ({mode}): {headline[:60]}...", run_id=run_id)
            self.repo.finish_agent_run(run_id, status="completed", summary=f"Headline updated ({mode})", logs=logs)
            return {"run_id": run_id, "status": "success", "headline": headline, "mode": mode}

        msg = "Headline update returned non-200 from Naukri."
        self.repo.log_profile_update(
            source=source, mode=mode, headline=headline, status="failed",
            error_message=msg, run_id=run_id, user_id=self.user_id,
        )
        self.repo.finish_agent_run(run_id, status="failed", summary=msg, logs=logs)
        return {"run_id": run_id, "status": "failed", "message": msg}
