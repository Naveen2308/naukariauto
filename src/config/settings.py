import json
import os
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).parent.parent.parent
CONFIG_PATH = PROJECT_ROOT / "config.json"
ENV_PATH = PROJECT_ROOT / ".env"


# --- Load .env manually (no extra dependency) ---

def _load_dotenv() -> None:
    if not ENV_PATH.exists():
        return
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'\"")
        if key and value:
            os.environ.setdefault(key, value)


_load_dotenv()


# --- Env-based secrets ---

def get_naukri_username() -> str:
    return os.environ.get("NAUKRI_USERNAME", "")


def get_naukri_password() -> str:
    return os.environ.get("NAUKRI_PASSWORD", "")


def get_gemini_api_key() -> str:
    return os.environ.get("GEMINI_API_KEY", "")


def get_nauk_at() -> str:
    return os.environ.get("NAUK_AT", "")


def get_nauk_rt() -> str:
    return os.environ.get("NAUK_RT", "")


# --- Config models (preferences only, no secrets) ---

class SearchConfig(BaseModel):
    auto_detect_from_profile: bool = True
    keywords: list[str] = Field(default_factory=list)
    locations: list[str] = Field(default_factory=list)
    experience_min: int = 0
    experience_max: int = 5
    salary_min: int = 0
    pages_per_query: int = 3
    results_per_page: int = 20


class ApplyConfig(BaseModel):
    score_threshold: int = 50
    daily_limit: int = 50
    delay_between_applies: float = 3.0
    delay_between_searches: float = 2.0
    skip_external_apply: bool = False


class VetoConfig(BaseModel):
    companies: list[str] = Field(default_factory=list)
    title_keywords: list[str] = Field(default_factory=list)


class UserProfileData(BaseModel):
    """Full profile data fetched from Naukri — cached locally."""
    name: str = ""
    email: str = ""
    phone: str = ""
    headline: str = ""
    summary: str = ""
    current_ctc: str = ""
    expected_ctc: str = ""
    notice_period: str = ""
    total_experience: str = ""
    current_designation: str = ""
    current_company: str = ""
    current_location: str = ""
    preferred_locations: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    it_skills: list[str] = Field(default_factory=list)
    education: list[dict] = Field(default_factory=list)
    employment: list[dict] = Field(default_factory=list)
    dob: str = ""
    gender: str = ""
    profile_score: int = 0


class SchedulerSearchConfig(BaseModel):
    enabled: bool = False
    mode: str = "interval"  # "interval" | "daily"
    interval_minutes: int = 240
    daily_time: str = "09:30"
    max_applies_per_run: int = 10
    auto_apply: bool = True
    sensitive_question_mode: str = "queue"  # "queue" | "skip"
    job_age_days: int = 3


class SchedulerProfileConfig(BaseModel):
    enabled: bool = False
    mode: str = "daily"  # "daily" | "interval"
    interval_minutes: int = 1440
    daily_time: str = "08:30"
    headline_mode: str = "touch"  # "touch" | "ai_refresh"


class SchedulerConfig(BaseModel):
    job_search: SchedulerSearchConfig = Field(default_factory=SchedulerSearchConfig)
    profile_update: SchedulerProfileConfig = Field(default_factory=SchedulerProfileConfig)


class AppConfig(BaseModel):
    """config.json holds only preferences + cached profile. No secrets."""
    search: SearchConfig = Field(default_factory=SearchConfig)
    apply: ApplyConfig = Field(default_factory=ApplyConfig)
    veto: VetoConfig = Field(default_factory=VetoConfig)
    user_data: UserProfileData = Field(default_factory=UserProfileData)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)
    # Override these in config.json only if Naukri profile values are wrong
    expected_ctc_override: str = ""
    willing_to_relocate: bool = True


def load_config(path: Optional[Path] = None) -> AppConfig:
    p = path or CONFIG_PATH
    if p.exists():
        data = json.loads(p.read_text(encoding="utf-8"))
        return AppConfig(**data)
    return AppConfig()


def save_config(config: AppConfig, path: Optional[Path] = None) -> None:
    p = path or CONFIG_PATH
    p.write_text(
        json.dumps(config.model_dump(), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def populate_from_naukri_profile(config: AppConfig, naukri_profile) -> AppConfig:
    """Auto-fill config from fetched NaukriProfile. Naukri is the source of truth."""
    p = naukri_profile

    config.user_data = UserProfileData(
        name=p.name,
        email=p.email,
        phone=p.phone,
        headline=p.headline,
        summary=p.summary,
        current_ctc=p.current_ctc,
        expected_ctc=p.expected_ctc,
        notice_period=p.notice_period,
        total_experience=p.total_experience,
        current_designation=p.current_designation,
        current_company=p.current_company,
        current_location=p.current_location,
        preferred_locations=p.preferred_locations,
        skills=p.skills,
        it_skills=p.it_skills,
        education=p.education,
        employment=p.employment,
        dob=p.dob,
        gender=p.gender,
        profile_score=p.profile_score,
    )

    # Auto-set search locations & keywords from profile when auto-detect is enabled or empty
    if config.search.auto_detect_from_profile or not config.search.locations:
        if p.preferred_locations:
            config.search.locations = p.preferred_locations
        elif p.current_location:
            config.search.locations = [p.current_location]

    # Keywords are generated dynamically by the AI planner from the full profile,
    # not hardcoded as "{skill} developer" patterns. Only set if user has manual seeds.
    if not config.search.auto_detect_from_profile and not config.search.keywords:
        # Fallback: use designation as a single seed keyword
        if p.current_designation:
            config.search.keywords = [p.current_designation]

    return config
