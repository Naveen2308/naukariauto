import logging
import threading
import traceback
from datetime import datetime, timedelta
from typing import Callable, Optional

from src.agent.autonomous_runner import AutonomousRunner
from src.db.repository import DatabaseRepository

log = logging.getLogger(__name__)


def _compute_next_run(mode: str, interval_minutes: int, daily_time: str, now: datetime) -> datetime:
    if mode == "daily":
        try:
            hh, mm = (int(p) for p in daily_time.split(":", 1))
        except Exception:
            hh, mm = 9, 0
        candidate = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
        if candidate <= now:
            candidate += timedelta(days=1)
        return candidate

    minutes = max(15, int(interval_minutes or 60))
    return now + timedelta(minutes=minutes)


class SchedulerManager:
    """Multi-user background daemon scheduler backed by user_schedules in SQLite."""

    def __init__(self, repo: DatabaseRepository, event_cb: Optional[Callable[[dict], None]] = None):
        self.repo = repo
        self.event_cb = event_cb
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state_lock = threading.Lock()
        self._running_keys: set[tuple[int, str]] = set()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="naukri-scheduler")
        self._thread.start()
        log.info("Scheduler thread started (poll every 15s)")

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)
        log.info("Scheduler stopped")

    def recalculate_schedules(self, user_id: int = 1) -> None:
        cfg = self.repo.load_user_config(user_id).scheduler
        now = datetime.now()
        js_next = (
            _compute_next_run(cfg.job_search.mode, cfg.job_search.interval_minutes, cfg.job_search.daily_time, now).isoformat(timespec="seconds")
            if cfg.job_search.enabled
            else None
        )
        pu_next = (
            _compute_next_run(cfg.profile_update.mode, cfg.profile_update.interval_minutes, cfg.profile_update.daily_time, now).isoformat(timespec="seconds")
            if cfg.profile_update.enabled
            else None
        )
        self.repo.update_schedule_runtime(user_id, "job_search", next_run_at=js_next)
        self.repo.update_schedule_runtime(user_id, "profile_update", next_run_at=pu_next)
        log.info("Recalculated schedules for user %d: job_search=%s, profile_update=%s", user_id, js_next, pu_next)

    def _bootstrap_all_schedules(self) -> None:
        """On startup, recalculate next_run_at for all enabled schedules so stale/null values don't block triggers."""
        try:
            seen_users: set[int] = set()
            for sched in self.repo.get_all_enabled_schedules():
                uid = int(sched["user_id"])
                if uid not in seen_users:
                    seen_users.add(uid)
                    self.recalculate_schedules(user_id=uid)
            if seen_users:
                log.info("Bootstrapped schedules for %d user(s): %s", len(seen_users), seen_users)
            else:
                log.info("No enabled schedules found on startup")
        except Exception:
            log.exception("Error bootstrapping schedules on startup")

    def get_status(self, user_id: int = 1) -> dict:
        cfg = self.repo.load_user_config(user_id).scheduler
        rows = self.repo.get_user_schedules(user_id)
        js_row = rows.get("job_search", {})
        pu_row = rows.get("profile_update", {})
        with self._state_lock:
            js_running = (user_id, "job_search") in self._running_keys
            pu_running = (user_id, "profile_update") in self._running_keys

        return {
            "job_search": {
                "enabled": cfg.job_search.enabled,
                "running": js_running,
                "next_run_at": js_row.get("next_run_at"),
                "last_run_at": js_row.get("last_run_at"),
                "last_status": js_row.get("last_status"),
                "last_summary": js_row.get("last_summary", ""),
                "config": cfg.job_search.model_dump(),
            },
            "profile_update": {
                "enabled": cfg.profile_update.enabled,
                "running": pu_running,
                "next_run_at": pu_row.get("next_run_at"),
                "last_run_at": pu_row.get("last_run_at"),
                "last_status": pu_row.get("last_status"),
                "last_summary": pu_row.get("last_summary", ""),
                "config": cfg.profile_update.model_dump(),
            },
        }

    def trigger_search_and_apply(
        self,
        user_id: int = 1,
        run_type: str = "manual_agent",
        auto_apply: bool = True,
        max_applies: Optional[int] = None,
        job_age_days: Optional[int] = None,
        custom_keywords: Optional[list[str]] = None,
        custom_locations: Optional[list[str]] = None,
    ) -> bool:
        key = (user_id, "job_search")
        with self._state_lock:
            if key in self._running_keys:
                return False
            self._running_keys.add(key)

        log.info("Starting search_and_apply for user %d (type=%s, max=%s)", user_id, run_type, max_applies)

        def _worker():
            try:
                runner = AutonomousRunner(self.repo, user_id=user_id, event_cb=self.event_cb)
                res = runner.run_search_and_apply(
                    run_type=run_type,
                    auto_apply=auto_apply,
                    max_applies=max_applies,
                    job_age_days=job_age_days,
                    custom_keywords=custom_keywords,
                    custom_locations=custom_locations,
                )
                cfg = self.repo.load_user_config(user_id).scheduler.job_search
                now = datetime.now()
                next_at = (
                    _compute_next_run(cfg.mode, cfg.interval_minutes, cfg.daily_time, now).isoformat(timespec="seconds")
                    if cfg.enabled
                    else None
                )
                self.repo.update_schedule_runtime(
                    user_id,
                    "job_search",
                    next_run_at=next_at,
                    last_run_at=now.isoformat(timespec="seconds"),
                    last_status=res.get("status"),
                    last_summary=res.get("summary", ""),
                )
                log.info("search_and_apply completed for user %d: status=%s, next=%s", user_id, res.get("status"), next_at)
            except Exception:
                log.exception("search_and_apply FAILED for user %d", user_id)
                now = datetime.now()
                try:
                    cfg = self.repo.load_user_config(user_id).scheduler.job_search
                    next_at = (
                        _compute_next_run(cfg.mode, cfg.interval_minutes, cfg.daily_time, now).isoformat(timespec="seconds")
                        if cfg.enabled
                        else None
                    )
                    self.repo.update_schedule_runtime(
                        user_id, "job_search",
                        next_run_at=next_at,
                        last_run_at=now.isoformat(timespec="seconds"),
                        last_status="error",
                        last_summary=traceback.format_exc()[-200:],
                    )
                except Exception:
                    log.exception("Failed to update schedule runtime after error for user %d", user_id)
            finally:
                with self._state_lock:
                    self._running_keys.discard(key)

        threading.Thread(target=_worker, daemon=True, name=f"agent-search-u{user_id}").start()
        return True

    def trigger_profile_refresh(
        self,
        user_id: int = 1,
        source: str = "manual",
        headline_mode: Optional[str] = None,
        custom_headline: Optional[str] = None,
    ) -> bool:
        key = (user_id, "profile_update")
        with self._state_lock:
            if key in self._running_keys:
                return False
            self._running_keys.add(key)

        log.info("Starting profile_refresh for user %d (source=%s, mode=%s)", user_id, source, headline_mode)

        def _worker():
            try:
                runner = AutonomousRunner(self.repo, user_id=user_id, event_cb=self.event_cb)
                res = runner.run_profile_refresh(
                    source=source,
                    headline_mode=headline_mode,
                    custom_headline=custom_headline,
                )
                cfg = self.repo.load_user_config(user_id).scheduler.profile_update
                now = datetime.now()
                next_at = (
                    _compute_next_run(cfg.mode, cfg.interval_minutes, cfg.daily_time, now).isoformat(timespec="seconds")
                    if cfg.enabled
                    else None
                )
                self.repo.update_schedule_runtime(
                    user_id,
                    "profile_update",
                    next_run_at=next_at,
                    last_run_at=now.isoformat(timespec="seconds"),
                    last_status=res.get("status"),
                    last_summary=res.get("headline") or res.get("message", ""),
                )
                log.info("profile_refresh completed for user %d: status=%s, next=%s", user_id, res.get("status"), next_at)
            except Exception:
                log.exception("profile_refresh FAILED for user %d", user_id)
                now = datetime.now()
                try:
                    cfg = self.repo.load_user_config(user_id).scheduler.profile_update
                    next_at = (
                        _compute_next_run(cfg.mode, cfg.interval_minutes, cfg.daily_time, now).isoformat(timespec="seconds")
                        if cfg.enabled
                        else None
                    )
                    self.repo.update_schedule_runtime(
                        user_id, "profile_update",
                        next_run_at=next_at,
                        last_run_at=now.isoformat(timespec="seconds"),
                        last_status="error",
                        last_summary=traceback.format_exc()[-200:],
                    )
                except Exception:
                    log.exception("Failed to update schedule runtime after error for user %d", user_id)
            finally:
                with self._state_lock:
                    self._running_keys.discard(key)

        threading.Thread(target=_worker, daemon=True, name=f"agent-profile-u{user_id}").start()
        return True

    def _loop(self) -> None:
        self._bootstrap_all_schedules()

        while not self._stop_event.wait(15):
            try:
                now = datetime.now()
                for sched in self.repo.get_all_enabled_schedules():
                    user_id = int(sched["user_id"])
                    sched_type = sched["schedule_type"]
                    next_at = sched.get("next_run_at")
                    if not next_at:
                        log.warning("Schedule %s for user %d has no next_run_at — recalculating", sched_type, user_id)
                        self.recalculate_schedules(user_id=user_id)
                        continue
                    with self._state_lock:
                        already_running = (user_id, sched_type) in self._running_keys
                    if already_running:
                        continue
                    try:
                        due = now >= datetime.fromisoformat(next_at)
                    except ValueError:
                        log.warning("Invalid next_run_at '%s' for %s user %d — recalculating", next_at, sched_type, user_id)
                        self.recalculate_schedules(user_id=user_id)
                        continue
                    if not due:
                        continue

                    log.info("TRIGGERING scheduled %s for user %d (was due at %s, now=%s)", sched_type, user_id, next_at, now.isoformat(timespec="seconds"))

                    if sched_type == "job_search":
                        self.trigger_search_and_apply(
                            user_id=user_id,
                            run_type="scheduled_search",
                            auto_apply=bool(sched.get("auto_apply", 1)),
                            max_applies=int(sched.get("max_applies_per_run", 10)),
                            job_age_days=int(sched.get("job_age_days", 3)),
                        )
                    elif sched_type == "profile_update":
                        self.trigger_profile_refresh(
                            user_id=user_id,
                            source="scheduled",
                            headline_mode=sched.get("headline_mode", "touch"),
                        )
            except Exception:
                log.exception("Scheduler loop iteration error — will retry in 15s")
