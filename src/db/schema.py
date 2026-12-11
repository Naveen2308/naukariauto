import json
import sqlite3
from pathlib import Path
from typing import Optional

from src.config.settings import (
    CONFIG_PATH,
    PROJECT_ROOT,
    get_gemini_api_key,
    get_nauk_at,
    get_nauk_rt,
    get_naukri_username,
    load_config,
)

QA_CACHE_PATH = PROJECT_ROOT / "data" / "qa_cache.json"

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    display_name TEXT DEFAULT '',
    naukri_username TEXT DEFAULT '',
    gemini_api_key TEXT DEFAULT '',
    is_active INTEGER DEFAULT 1,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    app_session_token TEXT UNIQUE NOT NULL,
    nauk_at TEXT DEFAULT '',
    nauk_rt TEXT DEFAULT '',
    nauk_expires_at INTEGER,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_profiles (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    naukri_profile_id TEXT DEFAULT '',
    name TEXT DEFAULT '',
    email TEXT DEFAULT '',
    phone TEXT DEFAULT '',
    headline TEXT DEFAULT '',
    summary TEXT DEFAULT '',
    current_ctc TEXT DEFAULT '',
    expected_ctc TEXT DEFAULT '',
    notice_period TEXT DEFAULT '',
    total_experience TEXT DEFAULT '',
    current_designation TEXT DEFAULT '',
    current_company TEXT DEFAULT '',
    current_location TEXT DEFAULT '',
    dob TEXT DEFAULT '',
    gender TEXT DEFAULT '',
    marital_status TEXT DEFAULT '',
    profile_score INTEGER DEFAULT 0,
    synced_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_skills (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    skill_type TEXT NOT NULL CHECK(skill_type IN ('it', 'key')),
    name TEXT NOT NULL,
    UNIQUE(user_id, skill_type, name)
);

CREATE TABLE IF NOT EXISTS user_preferred_locations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    location TEXT NOT NULL,
    UNIQUE(user_id, location)
);

CREATE TABLE IF NOT EXISTS user_educations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    degree TEXT DEFAULT '',
    specialization TEXT DEFAULT '',
    institution TEXT DEFAULT '',
    completion_year TEXT DEFAULT '',
    percentage TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS user_employments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    company TEXT DEFAULT '',
    designation TEXT DEFAULT '',
    start_date TEXT DEFAULT '',
    end_date TEXT DEFAULT '',
    description TEXT DEFAULT '',
    is_current INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS user_settings (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    auto_detect_from_profile INTEGER DEFAULT 1,
    experience_min INTEGER DEFAULT 0,
    experience_max INTEGER DEFAULT 5,
    salary_min INTEGER DEFAULT 0,
    pages_per_query INTEGER DEFAULT 3,
    results_per_page INTEGER DEFAULT 20,
    score_threshold INTEGER DEFAULT 50,
    daily_limit INTEGER DEFAULT 50,
    delay_between_applies REAL DEFAULT 3.0,
    delay_between_searches REAL DEFAULT 2.0,
    skip_external_apply INTEGER DEFAULT 0,
    expected_ctc_override TEXT DEFAULT '',
    willing_to_relocate INTEGER DEFAULT 1,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_search_keywords (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    keyword TEXT NOT NULL,
    UNIQUE(user_id, keyword)
);

CREATE TABLE IF NOT EXISTS user_veto_rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rule_type TEXT NOT NULL CHECK(rule_type IN ('company', 'title_keyword')),
    value TEXT NOT NULL,
    UNIQUE(user_id, rule_type, value)
);

CREATE TABLE IF NOT EXISTS user_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    schedule_type TEXT NOT NULL CHECK(schedule_type IN ('job_search', 'profile_update')),
    enabled INTEGER DEFAULT 0,
    mode TEXT DEFAULT 'interval',
    interval_minutes INTEGER DEFAULT 240,
    daily_time TEXT DEFAULT '09:30',
    max_applies_per_run INTEGER DEFAULT 10,
    auto_apply INTEGER DEFAULT 1,
    sensitive_question_mode TEXT DEFAULT 'queue',
    job_age_days INTEGER DEFAULT 3,
    headline_mode TEXT DEFAULT 'touch',
    next_run_at TEXT,
    last_run_at TEXT,
    last_status TEXT,
    last_summary TEXT DEFAULT '',
    UNIQUE(user_id, schedule_type)
);

CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    title TEXT DEFAULT '',
    company TEXT DEFAULT '',
    location TEXT DEFAULT '',
    salary TEXT DEFAULT '',
    experience TEXT DEFAULT '',
    description TEXT DEFAULT '',
    jd_url TEXT DEFAULT '',
    is_external_apply INTEGER DEFAULT 0,
    ai_score REAL DEFAULT 0,
    score_reason TEXT DEFAULT '',
    search_query TEXT DEFAULT '',
    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_job_matches (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_id TEXT NOT NULL REFERENCES jobs(job_id) ON DELETE CASCADE,
    ai_score REAL DEFAULT 0,
    score_reason TEXT DEFAULT '',
    search_query TEXT DEFAULT '',
    discovered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY(user_id, job_id)
);

CREATE TABLE IF NOT EXISTS agent_runs (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    run_type TEXT DEFAULT 'manual',
    status TEXT DEFAULT 'running',
    summary TEXT DEFAULT '',
    jobs_found INTEGER DEFAULT 0,
    jobs_applied INTEGER DEFAULT 0,
    jobs_skipped INTEGER DEFAULT 0,
    jobs_failed INTEGER DEFAULT 0,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    finished_at TIMESTAMP,
    logs_json TEXT DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS run_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES agent_runs(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    message TEXT DEFAULT '',
    payload_json TEXT DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS search_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    run_id TEXT DEFAULT '',
    query TEXT DEFAULT '',
    location TEXT DEFAULT '',
    results_count INTEGER DEFAULT 0,
    searched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    run_id TEXT DEFAULT '',
    job_id TEXT NOT NULL,
    status TEXT DEFAULT 'applied',
    error_message TEXT DEFAULT '',
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS pending_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    run_id TEXT DEFAULT '',
    job_id TEXT DEFAULT '',
    job_title TEXT DEFAULT '',
    company TEXT DEFAULT '',
    question_text TEXT NOT NULL,
    options_json TEXT DEFAULT '[]',
    status TEXT DEFAULT 'pending',
    answer TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    answered_at TIMESTAMP
);

CREATE TABLE IF NOT EXISTS user_qa_cache (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    question_key TEXT NOT NULL,
    answer TEXT NOT NULL,
    source TEXT DEFAULT 'user',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(user_id, question_key)
);

CREATE TABLE IF NOT EXISTS profile_updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    run_id TEXT DEFAULT '',
    source TEXT DEFAULT 'manual',
    mode TEXT DEFAULT 'touch',
    headline TEXT DEFAULT '',
    status TEXT DEFAULT 'success',
    error_message TEXT DEFAULT '',
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL,
    kind TEXT DEFAULT 'text',
    content TEXT NOT NULL,
    meta_json TEXT DEFAULT '{}',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_sessions_token ON user_sessions(app_session_token);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON user_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_matches_user_score ON user_job_matches(user_id, ai_score DESC, discovered_at DESC);
CREATE INDEX IF NOT EXISTS idx_runs_user_started ON agent_runs(user_id, started_at DESC);
CREATE INDEX IF NOT EXISTS idx_run_events_run ON run_events(run_id, id ASC);
CREATE INDEX IF NOT EXISTS idx_searches_user ON search_history(user_id, searched_at DESC);
CREATE INDEX IF NOT EXISTS idx_apps_user_date ON applications(user_id, status, applied_at DESC);
CREATE INDEX IF NOT EXISTS idx_apps_run ON applications(run_id, applied_at ASC);
CREATE INDEX IF NOT EXISTS idx_questions_user_status ON pending_questions(user_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_qa_user_key ON user_qa_cache(user_id, question_key);
CREATE INDEX IF NOT EXISTS idx_profile_updates_user ON profile_updates(user_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_chat_user ON chat_messages(user_id, created_at ASC);
"""


def _table_columns(conn: sqlite3.Connection, table: str) -> set[str]:
    rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
    return {r[1] if isinstance(r, tuple) else r["name"] for r in rows}


def _table_exists(conn: sqlite3.Connection, table: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
        (table,),
    ).fetchone()
    return row is not None


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    if column not in _table_columns(conn, table):
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def initialize_database(conn: sqlite3.Connection, migrate_legacy: bool = True) -> None:
    """Create normalized multi-user tables, indexes, and migrate any legacy single-user rows/files."""
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")

    # If legacy tables exist without user_id, add user_id safely BEFORE creating indexes on user_id
    legacy_tables_needing_user = (
        "agent_runs",
        "search_history",
        "applications",
        "pending_questions",
        "profile_updates",
    )
    for tbl in legacy_tables_needing_user:
        if _table_exists(conn, tbl):
            _ensure_column(conn, tbl, "user_id", "INTEGER NOT NULL DEFAULT 1")
            if tbl in ("applications", "search_history", "profile_updates"):
                _ensure_column(conn, tbl, "run_id", "TEXT DEFAULT ''")
    if _table_exists(conn, "jobs"):
        _ensure_column(conn, "jobs", "is_external_apply", "INTEGER DEFAULT 0")

    conn.executescript(SCHEMA_SQL)
    conn.executescript(INDEX_SQL)

    if migrate_legacy:
        _migrate_legacy_single_user_data(conn)

    conn.commit()


def _migrate_legacy_single_user_data(conn: sqlite3.Connection) -> None:
    """One-time migration of existing single-user files & DB rows into user #1."""
    user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if user_count > 0:
        return

    cfg = load_config() if CONFIG_PATH.exists() else None
    env_username = get_naukri_username()
    has_legacy_rows = any(
        conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] > 0
        for t in ("jobs", "applications", "agent_runs", "search_history")
    )

    if not cfg and not env_username and not has_legacy_rows:
        return

    email = (
        (cfg.user_data.email if cfg and cfg.user_data.email else "")
        or env_username
        or "default@local"
    )
    display_name = (cfg.user_data.name if cfg and cfg.user_data.name else "") or email

    conn.execute(
        """INSERT INTO users (id, email, display_name, naukri_username, gemini_api_key)
           VALUES (1, ?, ?, ?, ?)""",
        (email, display_name, env_username or email, get_gemini_api_key()),
    )

    # Migrate Naukri tokens from .env if present
    nauk_at = get_nauk_at()
    nauk_rt = get_nauk_rt()
    if nauk_at:
        conn.execute(
            """INSERT INTO user_sessions (user_id, app_session_token, nauk_at, nauk_rt)
               VALUES (1, ?, ?, ?)""",
            ("legacy-local-session", nauk_at, nauk_rt),
        )

    # Migrate config.json into normalized user_settings, user_profiles, skills, veto, schedules
    if cfg:
        u = cfg.user_data
        conn.execute(
            """INSERT OR IGNORE INTO user_profiles
               (user_id, name, email, phone, headline, summary, current_ctc, expected_ctc,
                notice_period, total_experience, current_designation, current_company,
                current_location, dob, gender, profile_score)
               VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                u.name, u.email, u.phone, u.headline, u.summary, u.current_ctc, u.expected_ctc,
                u.notice_period, u.total_experience, u.current_designation, u.current_company,
                u.current_location, u.dob, u.gender, u.profile_score,
            ),
        )
        for s in u.it_skills:
            if s.strip():
                conn.execute(
                    "INSERT OR IGNORE INTO user_skills (user_id, skill_type, name) VALUES (1, 'it', ?)",
                    (s.strip(),),
                )
        for s in u.skills:
            if s.strip():
                conn.execute(
                    "INSERT OR IGNORE INTO user_skills (user_id, skill_type, name) VALUES (1, 'key', ?)",
                    (s.strip(),),
                )
        for loc in u.preferred_locations:
            if loc.strip():
                conn.execute(
                    "INSERT OR IGNORE INTO user_preferred_locations (user_id, location) VALUES (1, ?)",
                    (loc.strip(),),
                )
        for edu in u.education:
            conn.execute(
                """INSERT INTO user_educations
                   (user_id, degree, specialization, institution, completion_year, percentage)
                   VALUES (1, ?, ?, ?, ?, ?)""",
                (
                    str(edu.get("degree", edu.get("course", ""))),
                    str(edu.get("specialization", "")),
                    str(edu.get("institution", "")),
                    str(edu.get("year", "")),
                    str(edu.get("percentage", "")),
                ),
            )
        for emp in u.employment:
            conn.execute(
                """INSERT INTO user_employments
                   (user_id, company, designation, start_date, end_date, description, is_current)
                   VALUES (1, ?, ?, ?, ?, ?, ?)""",
                (
                    str(emp.get("company", "")),
                    str(emp.get("designation", "")),
                    str(emp.get("from", "")),
                    str(emp.get("to", "")),
                    str(emp.get("description", "")),
                    1 if emp.get("is_current") else 0,
                ),
            )

        conn.execute(
            """INSERT OR IGNORE INTO user_settings
               (user_id, auto_detect_from_profile, experience_min, experience_max, salary_min,
                pages_per_query, results_per_page, score_threshold, daily_limit,
                delay_between_applies, delay_between_searches, skip_external_apply,
                expected_ctc_override, willing_to_relocate)
               VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                1 if cfg.search.auto_detect_from_profile else 0,
                cfg.search.experience_min,
                cfg.search.experience_max,
                cfg.search.salary_min,
                cfg.search.pages_per_query,
                cfg.search.results_per_page,
                cfg.apply.score_threshold,
                cfg.apply.daily_limit,
                cfg.apply.delay_between_applies,
                cfg.apply.delay_between_searches,
                1 if cfg.apply.skip_external_apply else 0,
                cfg.expected_ctc_override,
                1 if cfg.willing_to_relocate else 0,
            ),
        )
        for kw in cfg.search.keywords:
            if kw.strip():
                conn.execute(
                    "INSERT OR IGNORE INTO user_search_keywords (user_id, keyword) VALUES (1, ?)",
                    (kw.strip(),),
                )
        for comp in cfg.veto.companies:
            if comp.strip():
                conn.execute(
                    "INSERT OR IGNORE INTO user_veto_rules (user_id, rule_type, value) VALUES (1, 'company', ?)",
                    (comp.strip(),),
                )
        for tk in cfg.veto.title_keywords:
            if tk.strip():
                conn.execute(
                    "INSERT OR IGNORE INTO user_veto_rules (user_id, rule_type, value) VALUES (1, 'title_keyword', ?)",
                    (tk.strip(),),
                )

        js = cfg.scheduler.job_search
        conn.execute(
            """INSERT OR IGNORE INTO user_schedules
               (user_id, schedule_type, enabled, mode, interval_minutes, daily_time,
                max_applies_per_run, auto_apply, sensitive_question_mode, job_age_days)
               VALUES (1, 'job_search', ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                1 if js.enabled else 0, js.mode, js.interval_minutes, js.daily_time,
                js.max_applies_per_run, 1 if js.auto_apply else 0, js.sensitive_question_mode,
                js.job_age_days,
            ),
        )
        pu = cfg.scheduler.profile_update
        conn.execute(
            """INSERT OR IGNORE INTO user_schedules
               (user_id, schedule_type, enabled, mode, interval_minutes, daily_time, headline_mode)
               VALUES (1, 'profile_update', ?, ?, ?, ?, ?)""",
            (1 if pu.enabled else 0, pu.mode, pu.interval_minutes, pu.daily_time, pu.headline_mode),
        )

    # Migrate legacy jobs -> user_job_matches for user 1
    conn.execute(
        """INSERT OR IGNORE INTO user_job_matches (user_id, job_id, ai_score, score_reason, search_query, discovered_at)
           SELECT 1, job_id, COALESCE(ai_score, 0), COALESCE(score_reason, ''), COALESCE(search_query, ''), discovered_at
           FROM jobs"""
    )

    # Migrate legacy agent_runs.logs_json -> run_events
    runs = conn.execute("SELECT id, logs_json FROM agent_runs").fetchall()
    for r in runs:
        run_id = r[0] if isinstance(r, tuple) else r["id"]
        logs_raw = r[1] if isinstance(r, tuple) else r["logs_json"]
        try:
            items = json.loads(logs_raw or "[]")
        except Exception:
            items = []
        for ev in items:
            if isinstance(ev, dict):
                kind = str(ev.get("kind", "info"))
                msg = str(ev.get("message", ""))
                ts = ev.get("ts")
                payload = {k: v for k, v in ev.items() if k not in ("kind", "message", "ts")}
                conn.execute(
                    """INSERT INTO run_events (run_id, user_id, kind, message, payload_json, created_at)
                       VALUES (?, 1, ?, ?, ?, COALESCE(?, CURRENT_TIMESTAMP))""",
                    (run_id, kind, msg, json.dumps(payload), ts),
                )

    # Migrate qa_cache.json -> user_qa_cache
    if QA_CACHE_PATH.exists():
        try:
            qa_data = json.loads(QA_CACHE_PATH.read_text(encoding="utf-8"))
            if isinstance(qa_data, dict):
                for q, a in qa_data.items():
                    if str(q).strip() and str(a).strip():
                        conn.execute(
                            "INSERT OR IGNORE INTO user_qa_cache (user_id, question_key, answer, source) VALUES (1, ?, ?, 'migrated')",
                            (str(q).strip().lower(), str(a).strip()),
                        )
        except Exception:
            pass
