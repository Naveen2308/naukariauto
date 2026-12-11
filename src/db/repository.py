import json
import secrets
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Optional

from src.client.job_client import Job
from src.config.settings import (
    AppConfig,
    ApplyConfig,
    SchedulerConfig,
    SchedulerProfileConfig,
    SchedulerSearchConfig,
    SearchConfig,
    UserProfileData,
    VetoConfig,
)
from src.db.schema import initialize_database

DB_PATH = Path(__file__).parent.parent.parent / "data" / "naukri_jobs.db"


class DatabaseRepository:
    """Thread-safe multi-user relational data access layer backed by SQLite."""

    def __init__(self, db_path: Optional[Path] = None, migrate_legacy: bool = True):
        self.db_path = db_path or DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with self._lock:
            initialize_database(self.conn, migrate_legacy=migrate_legacy)

    def close(self) -> None:
        with self._lock:
            self.conn.close()

    # --- Users & Sessions ---

    def _ensure_user_defaults(self, user_id: int) -> None:
        self.conn.execute("INSERT OR IGNORE INTO user_profiles (user_id) VALUES (?)", (user_id,))
        self.conn.execute("INSERT OR IGNORE INTO user_settings (user_id) VALUES (?)", (user_id,))
        existing_veto = self.conn.execute(
            "SELECT COUNT(*) FROM user_veto_rules WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        if existing_veto == 0:
            for kw in ("intern", "internship", "trainee"):
                self.conn.execute(
                    "INSERT OR IGNORE INTO user_veto_rules (user_id, rule_type, value) VALUES (?, 'title_keyword', ?)",
                    (user_id, kw),
                )
        self.conn.execute(
            "INSERT OR IGNORE INTO user_schedules (user_id, schedule_type) VALUES (?, 'job_search')",
            (user_id,),
        )
        self.conn.execute(
            "INSERT OR IGNORE INTO user_schedules (user_id, schedule_type, mode, interval_minutes, daily_time) "
            "VALUES (?, 'profile_update', 'daily', 1440, '08:30')",
            (user_id,),
        )

    def get_or_create_user(
        self,
        email: str,
        display_name: str = "",
        naukri_username: str = "",
        gemini_api_key: str = "",
    ) -> int:
        norm_email = email.strip().lower()
        with self._lock:
            row = self.conn.execute(
                "SELECT id FROM users WHERE LOWER(email) = ?", (norm_email,)
            ).fetchone()
            if row:
                user_id = int(row["id"])
                if display_name or naukri_username:
                    self.conn.execute(
                        """UPDATE users
                           SET display_name = CASE WHEN ? != '' THEN ? ELSE display_name END,
                               naukri_username = CASE WHEN ? != '' THEN ? ELSE naukri_username END,
                               updated_at = CURRENT_TIMESTAMP
                           WHERE id = ?""",
                        (display_name, display_name, naukri_username, naukri_username, user_id),
                    )
                self._ensure_user_defaults(user_id)
                self.conn.commit()
                return user_id

            cur = self.conn.execute(
                """INSERT INTO users (email, display_name, naukri_username, gemini_api_key)
                   VALUES (?, ?, ?, ?)""",
                (norm_email, display_name or norm_email, naukri_username or norm_email, gemini_api_key),
            )
            user_id = int(cur.lastrowid)
            self._ensure_user_defaults(user_id)
            self.conn.commit()
            return user_id

    def get_user(self, user_id: int) -> Optional[dict]:
        with self._lock:
            row = self.conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return dict(row) if row else None

    def list_users(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                """SELECT u.id, u.email, u.display_name, u.naukri_username,
                          COALESCE(p.profile_score, 0) AS profile_score,
                          COALESCE(p.current_designation, '') AS current_designation,
                          EXISTS(
                              SELECT 1 FROM user_sessions s
                              WHERE s.user_id = u.id AND s.nauk_at != ''
                          ) AS has_token
                   FROM users u
                   LEFT JOIN user_profiles p ON p.user_id = u.id
                   ORDER BY u.id ASC"""
            ).fetchall()
            return [dict(r) for r in rows]

    def update_user_gemini_key(self, user_id: int, gemini_api_key: str) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE users SET gemini_api_key = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (gemini_api_key.strip(), user_id),
            )
            self.conn.commit()

    def create_app_session(
        self,
        user_id: int,
        nauk_at: str = "",
        nauk_rt: str = "",
        nauk_expires_at: Optional[int] = None,
    ) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            self.conn.execute(
                """INSERT INTO user_sessions (user_id, app_session_token, nauk_at, nauk_rt, nauk_expires_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (user_id, token, nauk_at, nauk_rt, nauk_expires_at),
            )
            self.conn.commit()
        return token

    def get_session_by_token(self, app_session_token: str) -> Optional[dict]:
        if not app_session_token:
            return None
        with self._lock:
            row = self.conn.execute(
                """SELECT s.*, u.email, u.display_name, u.naukri_username, u.gemini_api_key
                   FROM user_sessions s
                   JOIN users u ON u.id = s.user_id
                   WHERE s.app_session_token = ?""",
                (app_session_token,),
            ).fetchone()
            return dict(row) if row else None

    def get_latest_naukri_tokens(self, user_id: int) -> tuple[str, str]:
        with self._lock:
            row = self.conn.execute(
                """SELECT nauk_at, nauk_rt FROM user_sessions
                   WHERE user_id = ? AND nauk_at != ''
                   ORDER BY id DESC LIMIT 1""",
                (user_id,),
            ).fetchone()
            if not row:
                return "", ""
            return str(row["nauk_at"] or ""), str(row["nauk_rt"] or "")

    def update_naukri_tokens(
        self,
        user_id: int,
        nauk_at: str,
        nauk_rt: str = "",
        nauk_expires_at: Optional[int] = None,
        app_session_token: Optional[str] = None,
    ) -> None:
        with self._lock:
            if app_session_token:
                self.conn.execute(
                    """UPDATE user_sessions
                       SET nauk_at = ?, nauk_rt = ?, nauk_expires_at = ?
                       WHERE app_session_token = ? AND user_id = ?""",
                    (nauk_at, nauk_rt, nauk_expires_at, app_session_token, user_id),
                )
            else:
                row = self.conn.execute(
                    "SELECT id FROM user_sessions WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                    (user_id,),
                ).fetchone()
                if row:
                    self.conn.execute(
                        "UPDATE user_sessions SET nauk_at = ?, nauk_rt = ?, nauk_expires_at = ? WHERE id = ?",
                        (nauk_at, nauk_rt, nauk_expires_at, row["id"]),
                    )
                else:
                    self.conn.execute(
                        """INSERT INTO user_sessions (user_id, app_session_token, nauk_at, nauk_rt, nauk_expires_at)
                           VALUES (?, ?, ?, ?, ?)""",
                        (user_id, secrets.token_urlsafe(32), nauk_at, nauk_rt, nauk_expires_at),
                    )
            self.conn.commit()

    def clear_naukri_tokens(self, user_id: int, app_session_token: Optional[str] = None) -> None:
        with self._lock:
            if app_session_token:
                self.conn.execute("DELETE FROM user_sessions WHERE app_session_token = ?", (app_session_token,))
            else:
                self.conn.execute("UPDATE user_sessions SET nauk_at = '', nauk_rt = '' WHERE user_id = ?", (user_id,))
            self.conn.commit()

    # --- Normalized Profile ---

    def save_naukri_profile(self, user_id: int, p) -> None:
        with self._lock:
            self._ensure_user_defaults(user_id)
            self.conn.execute(
                """INSERT INTO user_profiles
                   (user_id, naukri_profile_id, name, email, phone, headline, summary,
                    current_ctc, expected_ctc, notice_period, total_experience,
                    current_designation, current_company, current_location,
                    dob, gender, marital_status, profile_score, synced_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(user_id) DO UPDATE SET
                     naukri_profile_id=excluded.naukri_profile_id,
                     name=excluded.name,
                     email=excluded.email,
                     phone=excluded.phone,
                     headline=excluded.headline,
                     summary=excluded.summary,
                     current_ctc=excluded.current_ctc,
                     expected_ctc=excluded.expected_ctc,
                     notice_period=excluded.notice_period,
                     total_experience=excluded.total_experience,
                     current_designation=excluded.current_designation,
                     current_company=excluded.current_company,
                     current_location=excluded.current_location,
                     dob=excluded.dob,
                     gender=excluded.gender,
                     marital_status=excluded.marital_status,
                     profile_score=excluded.profile_score,
                     synced_at=CURRENT_TIMESTAMP""",
                (
                    user_id,
                    getattr(p, "profile_id", ""),
                    p.name, p.email, p.phone, p.headline, p.summary,
                    p.current_ctc, p.expected_ctc, p.notice_period, p.total_experience,
                    p.current_designation, p.current_company, p.current_location,
                    p.dob, p.gender, getattr(p, "marital_status", ""), int(p.profile_score or 0),
                ),
            )
            if p.name:
                self.conn.execute(
                    "UPDATE users SET display_name = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (p.name, user_id),
                )

            self.conn.execute("DELETE FROM user_skills WHERE user_id = ?", (user_id,))
            for s in p.it_skills:
                if s.strip():
                    self.conn.execute(
                        "INSERT OR IGNORE INTO user_skills (user_id, skill_type, name) VALUES (?, 'it', ?)",
                        (user_id, s.strip()),
                    )
            for s in p.skills:
                if s.strip():
                    self.conn.execute(
                        "INSERT OR IGNORE INTO user_skills (user_id, skill_type, name) VALUES (?, 'key', ?)",
                        (user_id, s.strip()),
                    )

            self.conn.execute("DELETE FROM user_preferred_locations WHERE user_id = ?", (user_id,))
            for loc in p.preferred_locations:
                if loc.strip():
                    self.conn.execute(
                        "INSERT OR IGNORE INTO user_preferred_locations (user_id, location) VALUES (?, ?)",
                        (user_id, loc.strip()),
                    )

            self.conn.execute("DELETE FROM user_educations WHERE user_id = ?", (user_id,))
            for edu in p.education:
                self.conn.execute(
                    """INSERT INTO user_educations
                       (user_id, degree, specialization, institution, completion_year, percentage)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        user_id,
                        str(edu.get("degree", edu.get("course", ""))),
                        str(edu.get("specialization", "")),
                        str(edu.get("institution", "")),
                        str(edu.get("year", "")),
                        str(edu.get("percentage", "")),
                    ),
                )

            self.conn.execute("DELETE FROM user_employments WHERE user_id = ?", (user_id,))
            for emp in p.employment:
                self.conn.execute(
                    """INSERT INTO user_employments
                       (user_id, company, designation, start_date, end_date, description, is_current)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        user_id,
                        str(emp.get("company", "")),
                        str(emp.get("designation", "")),
                        str(emp.get("from", "")),
                        str(emp.get("to", "")),
                        str(emp.get("description", "")),
                        1 if emp.get("is_current") else 0,
                    ),
                )
            self.conn.commit()

    def get_user_profile_data(self, user_id: int) -> UserProfileData:
        with self._lock:
            row = self.conn.execute(
                "SELECT * FROM user_profiles WHERE user_id = ?", (user_id,)
            ).fetchone()
            if not row:
                return UserProfileData()

            it_skills = [
                r["name"]
                for r in self.conn.execute(
                    "SELECT name FROM user_skills WHERE user_id = ? AND skill_type = 'it' ORDER BY id ASC",
                    (user_id,),
                ).fetchall()
            ]
            key_skills = [
                r["name"]
                for r in self.conn.execute(
                    "SELECT name FROM user_skills WHERE user_id = ? AND skill_type = 'key' ORDER BY id ASC",
                    (user_id,),
                ).fetchall()
            ]
            pref_locs = [
                r["location"]
                for r in self.conn.execute(
                    "SELECT location FROM user_preferred_locations WHERE user_id = ? ORDER BY id ASC",
                    (user_id,),
                ).fetchall()
            ]
            edus = [
                {
                    "degree": r["degree"],
                    "specialization": r["specialization"],
                    "institution": r["institution"],
                    "year": r["completion_year"],
                    "percentage": r["percentage"],
                }
                for r in self.conn.execute(
                    "SELECT * FROM user_educations WHERE user_id = ? ORDER BY id ASC", (user_id,)
                ).fetchall()
            ]
            emps = [
                {
                    "company": r["company"],
                    "designation": r["designation"],
                    "from": r["start_date"],
                    "to": r["end_date"],
                    "description": r["description"],
                    "is_current": bool(r["is_current"]),
                }
                for r in self.conn.execute(
                    "SELECT * FROM user_employments WHERE user_id = ? ORDER BY id ASC", (user_id,)
                ).fetchall()
            ]
            return UserProfileData(
                name=row["name"],
                email=row["email"],
                phone=row["phone"],
                headline=row["headline"],
                summary=row["summary"],
                current_ctc=row["current_ctc"],
                expected_ctc=row["expected_ctc"],
                notice_period=row["notice_period"],
                total_experience=row["total_experience"],
                current_designation=row["current_designation"],
                current_company=row["current_company"],
                current_location=row["current_location"],
                preferred_locations=pref_locs,
                skills=key_skills,
                it_skills=it_skills,
                education=edus,
                employment=emps,
                dob=row["dob"],
                gender=row["gender"],
                profile_score=int(row["profile_score"] or 0),
            )

    # --- Settings, Keywords, Veto, Schedules ---

    def load_user_config(self, user_id: int) -> AppConfig:
        with self._lock:
            self._ensure_user_defaults(user_id)
            s_row = self.conn.execute(
                "SELECT * FROM user_settings WHERE user_id = ?", (user_id,)
            ).fetchone()
            keywords = [
                r["keyword"]
                for r in self.conn.execute(
                    "SELECT keyword FROM user_search_keywords WHERE user_id = ? ORDER BY id ASC", (user_id,)
                ).fetchall()
            ]
            locations = [
                r["location"]
                for r in self.conn.execute(
                    "SELECT location FROM user_preferred_locations WHERE user_id = ? ORDER BY id ASC",
                    (user_id,),
                ).fetchall()
            ]
            veto_companies = [
                r["value"]
                for r in self.conn.execute(
                    "SELECT value FROM user_veto_rules WHERE user_id = ? AND rule_type = 'company' ORDER BY id ASC",
                    (user_id,),
                ).fetchall()
            ]
            veto_titles = [
                r["value"]
                for r in self.conn.execute(
                    "SELECT value FROM user_veto_rules WHERE user_id = ? AND rule_type = 'title_keyword' ORDER BY id ASC",
                    (user_id,),
                ).fetchall()
            ]
            sched_rows = {
                r["schedule_type"]: dict(r)
                for r in self.conn.execute(
                    "SELECT * FROM user_schedules WHERE user_id = ?", (user_id,)
                ).fetchall()
            }
            js_row = sched_rows.get("job_search", {})
            pu_row = sched_rows.get("profile_update", {})

            user_data = self.get_user_profile_data(user_id)
            return AppConfig(
                search=SearchConfig(
                    auto_detect_from_profile=bool(s_row["auto_detect_from_profile"]),
                    keywords=keywords,
                    locations=locations,
                    experience_min=s_row["experience_min"],
                    experience_max=s_row["experience_max"],
                    salary_min=s_row["salary_min"],
                    pages_per_query=s_row["pages_per_query"],
                    results_per_page=s_row["results_per_page"],
                ),
                apply=ApplyConfig(
                    score_threshold=s_row["score_threshold"],
                    daily_limit=s_row["daily_limit"],
                    delay_between_applies=s_row["delay_between_applies"],
                    delay_between_searches=s_row["delay_between_searches"],
                    skip_external_apply=bool(s_row["skip_external_apply"]),
                ),
                veto=VetoConfig(companies=veto_companies, title_keywords=veto_titles),
                user_data=user_data,
                scheduler=SchedulerConfig(
                    job_search=SchedulerSearchConfig(
                        enabled=bool(js_row.get("enabled", 0)),
                        mode=js_row.get("mode", "interval"),
                        interval_minutes=int(js_row.get("interval_minutes", 240)),
                        daily_time=js_row.get("daily_time", "09:30"),
                        max_applies_per_run=int(js_row.get("max_applies_per_run", 10)),
                        auto_apply=bool(js_row.get("auto_apply", 1)),
                        sensitive_question_mode=js_row.get("sensitive_question_mode", "queue"),
                        job_age_days=int(js_row.get("job_age_days", 3)),
                    ),
                    profile_update=SchedulerProfileConfig(
                        enabled=bool(pu_row.get("enabled", 0)),
                        mode=pu_row.get("mode", "daily"),
                        interval_minutes=int(pu_row.get("interval_minutes", 1440)),
                        daily_time=pu_row.get("daily_time", "08:30"),
                        headline_mode=pu_row.get("headline_mode", "touch"),
                    ),
                ),
                expected_ctc_override=s_row["expected_ctc_override"],
                willing_to_relocate=bool(s_row["willing_to_relocate"]),
            )

    def save_user_config(self, user_id: int, config: AppConfig) -> None:
        with self._lock:
            self._ensure_user_defaults(user_id)
            self.conn.execute(
                """UPDATE user_settings
                   SET auto_detect_from_profile = ?, experience_min = ?, experience_max = ?,
                       salary_min = ?, pages_per_query = ?, results_per_page = ?,
                       score_threshold = ?, daily_limit = ?, delay_between_applies = ?,
                       delay_between_searches = ?, skip_external_apply = ?,
                       expected_ctc_override = ?, willing_to_relocate = ?,
                       updated_at = CURRENT_TIMESTAMP
                   WHERE user_id = ?""",
                (
                    1 if config.search.auto_detect_from_profile else 0,
                    config.search.experience_min,
                    config.search.experience_max,
                    config.search.salary_min,
                    config.search.pages_per_query,
                    config.search.results_per_page,
                    config.apply.score_threshold,
                    config.apply.daily_limit,
                    config.apply.delay_between_applies,
                    config.apply.delay_between_searches,
                    1 if config.apply.skip_external_apply else 0,
                    config.expected_ctc_override,
                    1 if config.willing_to_relocate else 0,
                    user_id,
                ),
            )
            self.conn.execute("DELETE FROM user_search_keywords WHERE user_id = ?", (user_id,))
            for kw in config.search.keywords:
                if kw.strip():
                    self.conn.execute(
                        "INSERT OR IGNORE INTO user_search_keywords (user_id, keyword) VALUES (?, ?)",
                        (user_id, kw.strip()),
                    )

            if not config.search.auto_detect_from_profile:
                self.conn.execute("DELETE FROM user_preferred_locations WHERE user_id = ?", (user_id,))
                for loc in config.search.locations:
                    if loc.strip():
                        self.conn.execute(
                            "INSERT OR IGNORE INTO user_preferred_locations (user_id, location) VALUES (?, ?)",
                            (user_id, loc.strip()),
                        )

            self.conn.execute("DELETE FROM user_veto_rules WHERE user_id = ?", (user_id,))
            for c in config.veto.companies:
                if c.strip():
                    self.conn.execute(
                        "INSERT OR IGNORE INTO user_veto_rules (user_id, rule_type, value) VALUES (?, 'company', ?)",
                        (user_id, c.strip()),
                    )
            for tk in config.veto.title_keywords:
                if tk.strip():
                    self.conn.execute(
                        "INSERT OR IGNORE INTO user_veto_rules (user_id, rule_type, value) VALUES (?, 'title_keyword', ?)",
                        (user_id, tk.strip()),
                    )

            js = config.scheduler.job_search
            self.conn.execute(
                """UPDATE user_schedules
                   SET enabled = ?, mode = ?, interval_minutes = ?, daily_time = ?,
                       max_applies_per_run = ?, auto_apply = ?, sensitive_question_mode = ?,
                       job_age_days = ?
                   WHERE user_id = ? AND schedule_type = 'job_search'""",
                (
                    1 if js.enabled else 0, js.mode, js.interval_minutes, js.daily_time,
                    js.max_applies_per_run, 1 if js.auto_apply else 0, js.sensitive_question_mode,
                    js.job_age_days, user_id,
                ),
            )
            pu = config.scheduler.profile_update
            self.conn.execute(
                """UPDATE user_schedules
                   SET enabled = ?, mode = ?, interval_minutes = ?, daily_time = ?,
                       headline_mode = ?
                   WHERE user_id = ? AND schedule_type = 'profile_update'""",
                (
                    1 if pu.enabled else 0, pu.mode, pu.interval_minutes, pu.daily_time,
                    pu.headline_mode, user_id,
                ),
            )
            self.conn.commit()

    def get_user_schedules(self, user_id: int) -> dict[str, dict]:
        with self._lock:
            self._ensure_user_defaults(user_id)
            rows = self.conn.execute(
                "SELECT * FROM user_schedules WHERE user_id = ?", (user_id,)
            ).fetchall()
            return {r["schedule_type"]: dict(r) for r in rows}

    def update_schedule_runtime(
        self,
        user_id: int,
        schedule_type: str,
        next_run_at: Optional[str] = None,
        last_run_at: Optional[str] = None,
        last_status: Optional[str] = None,
        last_summary: Optional[str] = None,
    ) -> None:
        with self._lock:
            sets = ["next_run_at = ?"]
            params: list = [next_run_at]
            if last_run_at is not None:
                sets.append("last_run_at = ?")
                params.append(last_run_at)
            if last_status is not None:
                sets.append("last_status = ?")
                params.append(last_status)
            if last_summary is not None:
                sets.append("last_summary = ?")
                params.append(last_summary)
            params.extend([user_id, schedule_type])
            self.conn.execute(
                f"UPDATE user_schedules SET {', '.join(sets)} WHERE user_id = ? AND schedule_type = ?",
                tuple(params),
            )
            self.conn.commit()

    def get_all_enabled_schedules(self) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM user_schedules WHERE enabled = 1"
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Jobs & Per-User Matches ---

    def save_job(self, job: Job, search_query: str = "", user_id: int = 1) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO jobs
                   (job_id, title, company, location, salary, experience, description, jd_url, is_external_apply)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(job_id) DO UPDATE SET
                     title=excluded.title,
                     company=excluded.company,
                     location=excluded.location,
                     salary=excluded.salary,
                     experience=excluded.experience,
                     description=CASE WHEN excluded.description != '' THEN excluded.description ELSE jobs.description END,
                     jd_url=excluded.jd_url,
                     is_external_apply=excluded.is_external_apply""",
                (
                    job.job_id, job.title, job.company, job.location, job.salary,
                    job.experience, job.description, job.jd_url, 1 if job.is_external_apply else 0,
                ),
            )
            self.conn.execute(
                """INSERT INTO user_job_matches (user_id, job_id, ai_score, score_reason, search_query)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(user_id, job_id) DO UPDATE SET
                     ai_score=CASE WHEN excluded.ai_score > 0 THEN excluded.ai_score ELSE user_job_matches.ai_score END,
                     score_reason=CASE WHEN excluded.score_reason != '' THEN excluded.score_reason ELSE user_job_matches.score_reason END,
                     search_query=excluded.search_query""",
                (user_id, job.job_id, job.ai_score, job.score_reason, search_query),
            )
            self.conn.commit()

    def save_jobs(self, jobs: list[Job], search_query: str = "", user_id: int = 1) -> None:
        with self._lock:
            for job in jobs:
                self.save_job(job, search_query, user_id=user_id)

    def update_job_score(self, job_id: str, ai_score: float, score_reason: str = "", user_id: int = 1) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO user_job_matches (user_id, job_id, ai_score, score_reason)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(user_id, job_id) DO UPDATE SET
                     ai_score=excluded.ai_score,
                     score_reason=excluded.score_reason""",
                (user_id, job_id, ai_score, score_reason),
            )
            self.conn.commit()

    def get_jobs(self, limit: int = 100, min_score: float = 0, user_id: int = 1) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                """SELECT j.job_id, j.title, j.company, j.location, j.salary, j.experience,
                          j.jd_url, j.is_external_apply,
                          m.ai_score, m.score_reason, m.search_query, m.discovered_at,
                          (SELECT a.status FROM applications a
                           WHERE a.job_id = j.job_id AND a.user_id = ?
                           ORDER BY a.id DESC LIMIT 1) AS apply_status
                   FROM user_job_matches m
                   JOIN jobs j ON j.job_id = m.job_id
                   WHERE m.user_id = ? AND m.ai_score >= ?
                   ORDER BY m.discovered_at DESC, m.ai_score DESC
                   LIMIT ?""",
                (user_id, user_id, min_score, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Applications & Search History ---

    def has_applied(self, job_id: str, user_id: int = 1) -> bool:
        with self._lock:
            row = self.conn.execute(
                "SELECT 1 FROM applications WHERE user_id = ? AND job_id = ? AND status = 'applied'",
                (user_id, job_id),
            ).fetchone()
            return row is not None

    def mark_applied(
        self,
        job_id: str,
        status: str = "applied",
        error_msg: str = "",
        run_id: str = "",
        user_id: int = 1,
    ) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO applications (user_id, run_id, job_id, status, error_message) VALUES (?, ?, ?, ?, ?)",
                (user_id, run_id, job_id, status, error_msg),
            )
            self.conn.commit()

    def get_applied_jobs(
        self,
        limit: int = 100,
        status: Optional[str] = None,
        user_id: int = 1,
    ) -> list[dict]:
        with self._lock:
            query = """SELECT a.id, a.job_id, a.run_id,
                              COALESCE(j.title, a.job_id) AS title,
                              COALESCE(j.company, '') AS company,
                              COALESCE(j.location, '') AS location,
                              COALESCE(j.salary, '') AS salary,
                              COALESCE(j.jd_url, '') AS jd_url,
                              COALESCE(m.ai_score, j.ai_score, 0) AS ai_score,
                              COALESCE(m.score_reason, j.score_reason, '') AS score_reason,
                              a.status, a.error_message, a.applied_at
                       FROM applications a
                       LEFT JOIN jobs j ON a.job_id = j.job_id
                       LEFT JOIN user_job_matches m ON m.job_id = a.job_id AND m.user_id = a.user_id
                       WHERE a.user_id = ?"""
            params: list = [user_id]
            if status:
                query += " AND a.status = ?"
                params.append(status)
            query += " ORDER BY a.applied_at DESC, a.id DESC LIMIT ?"
            params.append(limit)
            rows = self.conn.execute(query, tuple(params)).fetchall()
            return [dict(r) for r in rows]

    def get_applied_count_today(self, user_id: int = 1) -> int:
        today = datetime.now().strftime("%Y-%m-%d")
        with self._lock:
            row = self.conn.execute(
                "SELECT COUNT(*) FROM applications WHERE user_id = ? AND status = 'applied' AND DATE(applied_at) = ?",
                (user_id, today),
            ).fetchone()
            return row[0] if row else 0

    def get_all_applied_job_ids(self, user_id: int = 1) -> set[str]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT DISTINCT job_id FROM applications WHERE user_id = ? AND status = 'applied'",
                (user_id,),
            ).fetchall()
            return {r[0] for r in rows}

    def log_search(
        self,
        query: str,
        location: str,
        results_count: int,
        run_id: str = "",
        user_id: int = 1,
    ) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO search_history (user_id, run_id, query, location, results_count) VALUES (?, ?, ?, ?, ?)",
                (user_id, run_id, query, location, results_count),
            )
            self.conn.commit()

    def get_search_history(self, limit: int = 30, user_id: int = 1) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM search_history WHERE user_id = ? ORDER BY searched_at DESC, id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    # --- Per-Run History & Run Events ---

    def create_agent_run(self, run_id: str, run_type: str = "manual", user_id: int = 1) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT INTO agent_runs (id, user_id, run_type, status) VALUES (?, ?, ?, 'running')",
                (run_id, user_id, run_type),
            )
            self.conn.commit()

    def add_run_event(
        self,
        run_id: str,
        kind: str,
        message: str,
        payload: Optional[dict] = None,
        user_id: int = 1,
    ) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO run_events (run_id, user_id, kind, message, payload_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (run_id, user_id, kind, message, json.dumps(payload or {})),
            )
            self.conn.commit()

    def update_agent_run_logs(self, run_id: str, logs: list[dict]) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE agent_runs SET logs_json = ? WHERE id = ?",
                (json.dumps(logs), run_id),
            )
            self.conn.commit()

    def finish_agent_run(
        self,
        run_id: str,
        status: str,
        summary: str = "",
        jobs_found: int = 0,
        jobs_applied: int = 0,
        jobs_skipped: int = 0,
        jobs_failed: int = 0,
        logs: Optional[list[dict]] = None,
    ) -> None:
        with self._lock:
            self.conn.execute(
                """UPDATE agent_runs
                   SET status = ?, summary = ?, jobs_found = ?, jobs_applied = ?,
                       jobs_skipped = ?, jobs_failed = ?, finished_at = CURRENT_TIMESTAMP,
                       logs_json = ?
                   WHERE id = ?""",
                (
                    status, summary, jobs_found, jobs_applied,
                    jobs_skipped, jobs_failed, json.dumps(logs or []), run_id,
                ),
            )
            self.conn.commit()

    def _load_run_events(self, run_id: str) -> list[dict]:
        rows = self.conn.execute(
            "SELECT kind, message, payload_json, created_at FROM run_events WHERE run_id = ? ORDER BY id ASC",
            (run_id,),
        ).fetchall()
        events = []
        for r in rows:
            try:
                extra = json.loads(r["payload_json"] or "{}")
            except Exception:
                extra = {}
            events.append({"ts": r["created_at"], "kind": r["kind"], "message": r["message"], **extra})
        return events

    def get_agent_runs(self, limit: int = 20, user_id: int = 1) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM agent_runs WHERE user_id = ? ORDER BY started_at DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            result = []
            for r in rows:
                item = dict(r)
                events = self._load_run_events(item["id"])
                if not events:
                    try:
                        events = json.loads(item.get("logs_json", "[]") or "[]")
                    except Exception:
                        events = []
                item.pop("logs_json", None)
                item["logs"] = events
                result.append(item)
            return result

    def get_agent_run_detail(self, run_id: str, user_id: Optional[int] = None) -> Optional[dict]:
        with self._lock:
            if user_id is not None:
                row = self.conn.execute(
                    "SELECT * FROM agent_runs WHERE id = ? AND user_id = ?", (run_id, user_id)
                ).fetchone()
            else:
                row = self.conn.execute("SELECT * FROM agent_runs WHERE id = ?", (run_id,)).fetchone()
            if not row:
                return None

            run = dict(row)
            events = self._load_run_events(run_id)
            if not events:
                try:
                    events = json.loads(run.get("logs_json", "[]") or "[]")
                except Exception:
                    events = []
            run.pop("logs_json", None)
            run["logs"] = events

            uid = run["user_id"]
            searches = self.conn.execute(
                "SELECT * FROM search_history WHERE run_id = ? AND user_id = ? ORDER BY searched_at ASC, id ASC",
                (run_id, uid),
            ).fetchall()
            applications = self.conn.execute(
                """SELECT a.id, a.job_id, a.run_id,
                          COALESCE(j.title, a.job_id) AS title,
                          COALESCE(j.company, '') AS company,
                          COALESCE(j.location, '') AS location,
                          COALESCE(j.salary, '') AS salary,
                          COALESCE(m.ai_score, j.ai_score, 0) AS ai_score,
                          COALESCE(m.score_reason, j.score_reason, '') AS score_reason,
                          a.status, a.error_message, a.applied_at
                   FROM applications a
                   LEFT JOIN jobs j ON a.job_id = j.job_id
                   LEFT JOIN user_job_matches m ON m.job_id = a.job_id AND m.user_id = a.user_id
                   WHERE a.run_id = ? AND a.user_id = ?
                   ORDER BY a.applied_at ASC, a.id ASC""",
                (run_id, uid),
            ).fetchall()
            questions = self.conn.execute(
                "SELECT * FROM pending_questions WHERE run_id = ? AND user_id = ? ORDER BY created_at ASC, id ASC",
                (run_id, uid),
            ).fetchall()
            q_list = []
            for q in questions:
                item = dict(q)
                try:
                    item["options"] = json.loads(item.pop("options_json", "[]") or "[]")
                except Exception:
                    item["options"] = []
                q_list.append(item)

            run["searches"] = [dict(s) for s in searches]
            run["applications"] = [dict(a) for a in applications]
            run["questions"] = q_list
            return run

    # --- Pending Questions & Per-User Q&A Memory ---

    def add_pending_question(
        self,
        run_id: str,
        job_id: str,
        job_title: str,
        company: str,
        question_text: str,
        options: Optional[list] = None,
        user_id: int = 1,
    ) -> int:
        with self._lock:
            cur = self.conn.execute(
                """INSERT INTO pending_questions
                   (user_id, run_id, job_id, job_title, company, question_text, options_json, status)
                   VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')""",
                (user_id, run_id, job_id, job_title, company, question_text, json.dumps(options or [])),
            )
            self.conn.commit()
            return int(cur.lastrowid)

    def get_pending_questions(
        self,
        status: Optional[str] = "pending",
        limit: int = 50,
        user_id: int = 1,
    ) -> list[dict]:
        with self._lock:
            query = "SELECT * FROM pending_questions WHERE user_id = ?"
            params: list = [user_id]
            if status:
                query += " AND status = ?"
                params.append(status)
            query += " ORDER BY created_at DESC, id DESC LIMIT ?"
            params.append(limit)
            rows = self.conn.execute(query, tuple(params)).fetchall()
            result = []
            for r in rows:
                item = dict(r)
                try:
                    item["options"] = json.loads(item.pop("options_json", "[]") or "[]")
                except Exception:
                    item["options"] = []
                result.append(item)
            return result

    def resolve_pending_question(
        self,
        question_id: int,
        answer: str = "",
        status: str = "answered",
        user_id: Optional[int] = None,
    ) -> Optional[dict]:
        with self._lock:
            if user_id is not None:
                self.conn.execute(
                    """UPDATE pending_questions
                       SET answer = ?, status = ?, answered_at = CURRENT_TIMESTAMP
                       WHERE id = ? AND user_id = ?""",
                    (answer, status, question_id, user_id),
                )
            else:
                self.conn.execute(
                    """UPDATE pending_questions
                       SET answer = ?, status = ?, answered_at = CURRENT_TIMESTAMP
                       WHERE id = ?""",
                    (answer, status, question_id),
                )
            self.conn.commit()
            row = self.conn.execute(
                "SELECT * FROM pending_questions WHERE id = ?", (question_id,)
            ).fetchone()
            if not row:
                return None
            item = dict(row)
            try:
                item["options"] = json.loads(item.pop("options_json", "[]") or "[]")
            except Exception:
                item["options"] = []
            return item

    def get_qa_cache(self, user_id: int = 1) -> dict[str, str]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT question_key, answer FROM user_qa_cache WHERE user_id = ? ORDER BY question_key ASC",
                (user_id,),
            ).fetchall()
            return {r["question_key"]: r["answer"] for r in rows}

    def upsert_qa_cache(
        self,
        question: str,
        answer: str,
        source: str = "user",
        user_id: int = 1,
    ) -> dict[str, str]:
        q_key = question.strip().lower()
        with self._lock:
            self.conn.execute(
                """INSERT INTO user_qa_cache (user_id, question_key, answer, source, updated_at)
                   VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                   ON CONFLICT(user_id, question_key) DO UPDATE SET
                     answer=excluded.answer,
                     source=excluded.source,
                     updated_at=CURRENT_TIMESTAMP""",
                (user_id, q_key, answer.strip(), source),
            )
            self.conn.commit()
        return self.get_qa_cache(user_id=user_id)

    def delete_qa_cache(self, question: str, user_id: int = 1) -> dict[str, str]:
        with self._lock:
            self.conn.execute(
                "DELETE FROM user_qa_cache WHERE user_id = ? AND question_key = ?",
                (user_id, question.strip().lower()),
            )
            self.conn.commit()
        return self.get_qa_cache(user_id=user_id)

    # --- Profile Updates & Chat Persistence ---

    def log_profile_update(
        self,
        source: str,
        mode: str,
        headline: str,
        status: str = "success",
        error_message: str = "",
        run_id: str = "",
        user_id: int = 1,
    ) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT INTO profile_updates
                   (user_id, run_id, source, mode, headline, status, error_message)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (user_id, run_id, source, mode, headline, status, error_message),
            )
            self.conn.commit()

    def get_profile_updates(self, limit: int = 20, user_id: int = 1) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                "SELECT * FROM profile_updates WHERE user_id = ? ORDER BY updated_at DESC, id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def add_chat_message(
        self,
        msg_id: str,
        role: str,
        content: str,
        kind: str = "text",
        meta: Optional[dict] = None,
        user_id: int = 1,
    ) -> None:
        with self._lock:
            self.conn.execute(
                """INSERT OR REPLACE INTO chat_messages (id, user_id, role, kind, content, meta_json)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (msg_id, user_id, role, kind, content, json.dumps(meta or {})),
            )
            self.conn.commit()

    def get_chat_messages(self, limit: int = 150, user_id: int = 1) -> list[dict]:
        with self._lock:
            rows = self.conn.execute(
                """SELECT id, role, kind, content, meta_json, created_at
                   FROM chat_messages
                   WHERE user_id = ?
                   ORDER BY created_at ASC, rowid ASC
                   LIMIT ?""",
                (user_id, limit),
            ).fetchall()
            msgs = []
            for r in rows:
                try:
                    meta = json.loads(r["meta_json"] or "{}")
                except Exception:
                    meta = {}
                item = {
                    "id": r["id"],
                    "role": r["role"],
                    "kind": r["kind"],
                    "content": r["content"],
                    "ts": r["created_at"],
                }
                if meta:
                    item["meta"] = meta
                msgs.append(item)
            return msgs

    def clear_chat_messages(self, user_id: int = 1) -> None:
        with self._lock:
            self.conn.execute("DELETE FROM chat_messages WHERE user_id = ?", (user_id,))
            self.conn.commit()

    def get_dashboard_stats(self, user_id: int = 1) -> dict:
        with self._lock:
            applied_today = self.get_applied_count_today(user_id=user_id)
            total_applied = self.conn.execute(
                "SELECT COUNT(*) FROM applications WHERE user_id = ? AND status = 'applied'",
                (user_id,),
            ).fetchone()[0]
            total_failed = self.conn.execute(
                "SELECT COUNT(*) FROM applications WHERE user_id = ? AND status = 'failed'",
                (user_id,),
            ).fetchone()[0]
            total_discovered = self.conn.execute(
                "SELECT COUNT(*) FROM user_job_matches WHERE user_id = ?",
                (user_id,),
            ).fetchone()[0]
            pending_questions = self.conn.execute(
                "SELECT COUNT(*) FROM pending_questions WHERE user_id = ? AND status = 'pending'",
                (user_id,),
            ).fetchone()[0]
            last_profile_update = self.conn.execute(
                "SELECT updated_at, status, mode FROM profile_updates WHERE user_id = ? ORDER BY id DESC LIMIT 1",
                (user_id,),
            ).fetchone()
            return {
                "applied_today": applied_today,
                "total_applied": total_applied,
                "total_failed": total_failed,
                "total_discovered": total_discovered,
                "pending_questions": pending_questions,
                "last_profile_update": dict(last_profile_update) if last_profile_update else None,
            }
