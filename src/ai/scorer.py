import re
from typing import Iterable

from src.ai.json_utils import parse_llm_json
from src.client.job_client import Job
from src.config.settings import AppConfig, get_gemini_api_key
from src.utils.logger import warning


def _parse_candidate_experience_years(raw_exp: str) -> float | None:
    """Parse candidate experience like '1.0', '1 Yr 6 M', or '2 years' into years."""
    text = (raw_exp or "").strip().lower()
    if not text:
        return None
    ym = re.search(r"(\d+(?:\.\d+)?)\s*(?:y|yr|yrs|year|years)", text)
    mm = re.search(r"(\d+(?:\.\d+)?)\s*(?:m|mo|mon|month|months)", text)
    if ym or mm:
        years = float(ym.group(1)) if ym else 0.0
        months = float(mm.group(1)) if mm else 0.0
        return round(years + months / 12.0, 2)
    nums = re.findall(r"\d+(?:\.\d+)?", text)
    return float(nums[0]) if nums else None


def is_experience_compatible(job_exp: str, config: AppConfig) -> tuple[bool, str]:
    """Check whether a job's experience range is realistic for the candidate."""
    cand_exp = _parse_candidate_experience_years(config.user_data.total_experience)
    if cand_exp is None:
        return True, ""

    raw = (job_exp or "").strip()
    lower = raw.lower()
    if not raw or "fresher" in lower or "not" in lower:
        return True, ""

    nums = re.findall(r"\d+(?:\.\d+)?", raw)
    if not nums:
        return True, ""

    min_req = float(nums[0])
    max_req = float(nums[1]) if len(nums) > 1 else None

    if min_req > cand_exp + 1.0:
        return False, f"Experience mismatch: job requires {raw}, profile has {cand_exp:g} yrs"
    if max_req is not None and cand_exp > max_req + 3.0:
        return False, f"Overqualified: job caps at {raw}, profile has {cand_exp:g} yrs"
    return True, ""


def _check_veto(job: Job, config: AppConfig) -> str:
    """Return a veto reason if job matches blocked company/title keyword, else ''."""
    company_lower = (job.company or "").lower()
    for blocked in config.veto.companies:
        if blocked and blocked.lower() in company_lower:
            return f"Avoided company: {blocked}"

    title_lower = (job.title or "").lower()
    for kw in config.veto.title_keywords:
        if kw and kw.lower() in title_lower:
            return f"Avoided keyword: {kw}"
    return ""


def _get_scorer_llm(api_key: str = ""):
    resolved_key = (api_key or "").strip() or get_gemini_api_key()
    if not resolved_key:
        return None
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        return ChatGoogleGenerativeAI(
            model="gemini-3.5-flash-lite",
            google_api_key=resolved_key,
            temperature=0.1,
        )
    except Exception as exc:
        warning(f"Gemini scorer unavailable, using fallback: {exc}")
        return None


def _extract_response_text(resp) -> str:
    content = resp.content if hasattr(resp, "content") else str(resp)
    if isinstance(content, list):
        return "\n".join(
            p.get("text", str(p)) if isinstance(p, dict) else str(p) for p in content
        )
    return str(content)


def _profile_summary_text(config: AppConfig) -> str:
    u = config.user_data
    it_skills = ", ".join(u.it_skills or [])
    key_skills = ", ".join(u.skills or [])
    emp_str = "; ".join(
        f"{e.get('designation', '')} at {e.get('company', '')} ({e.get('from', '')} to {e.get('to', '')})".strip()
        for e in (u.employment or [])
    )
    return (
        f"Name: {u.name or 'Candidate'}\n"
        f"Current Role: {u.current_designation or 'Not specified'} at {u.current_company or 'N/A'}\n"
        f"Experience: {u.total_experience or 'Not specified'}\n"
        f"IT Skills: {it_skills or 'None listed'}\n"
        f"Key Skills: {key_skills or 'None listed'}\n"
        f"Employment: {emp_str or 'N/A'}\n"
        f"Current Location: {u.current_location or 'N/A'}\n"
        f"Preferred Locations: {', '.join(u.preferred_locations or config.search.locations) or 'Not specified'}\n"
        f"Expected CTC: {config.expected_ctc_override or u.expected_ctc or 'Not specified'}\n"
        f"Headline: {u.headline or 'N/A'}\n"
        f"Summary: {(u.summary or 'N/A')[:300]}"
    )


def _preferences_text(config: AppConfig) -> str:
    """Build user preferences context for AI — these are soft signals, not hard filters."""
    parts = []

    if config.veto.companies:
        parts.append(f"Companies to AVOID (score 0): {', '.join(config.veto.companies)}")

    if config.veto.title_keywords:
        parts.append(f"Job title keywords to AVOID (score 0): {', '.join(config.veto.title_keywords)}")

    if config.apply.skip_external_apply:
        parts.append("Candidate prefers direct-apply jobs over external-redirect jobs (penalize external apply by -15 points)")

    return "\n".join(parts) if parts else "No special preferences."


def _build_scoring_prompt(profile_text: str, preferences_text: str, jobs_block: str) -> str:
    return f"""You are a career advisor evaluating job opportunities for a real candidate. Think like a human recruiter matching candidates to roles.

## YOUR EVALUATION CRITERIA (think step by step):

1. **Skill Match (35%)**: How many of the candidate's core IT skills does this job need? Check actual skill overlap.
2. **Experience Fit (20%)**: Is the job's experience range realistic? Too junior or too senior for this candidate?
3. **Career Growth (15%)**: Lateral move, step up, or step down? Does the role make sense for their career trajectory?
4. **Location Fit (15%)**: Does the job location match preferred locations or offer remote/hybrid?
5. **Salary Alignment (10%)**: If salary is mentioned, does it align with expected CTC?
6. **Red Flags (5%)**: Completely unrelated domain? Suspicious listing? Role level mismatch?

## CANDIDATE PREFERENCES (MUST respect these):
{preferences_text}

## SCORING GUIDE:
- 85-100: Excellent match — most skills align, right level, good career move
- 70-84: Strong match — many skills overlap, reasonable fit
- 55-69: Decent match — some overlap, worth applying
- 35-54: Weak match — limited overlap or experience mismatch
- 15-34: Poor match — mostly irrelevant skills/domain
- 1-14: Do not apply — completely unrelated
- 0: BLOCKED — matches a company or keyword the candidate wants to avoid

## CANDIDATE PROFILE:
{profile_text}

## JOBS TO EVALUATE:
{jobs_block}

For each job give a SPECIFIC reason — mention actual skills that matched or didn't, not generic phrases like "Strong match".
Return ONLY valid JSON: {{"0": {{"score": 82, "reason": "Python + Django match, 3yr exp fits, Hyderabad preferred"}}, ...}}"""


def _fallback_score(job: Job, config: AppConfig) -> tuple[float, str]:
    """Skill/title/location overlap fallback when Gemini is unavailable."""
    veto_reason = _check_veto(job, config)
    if veto_reason:
        return 0.0, veto_reason

    u = config.user_data
    skill_tokens = {
        s.strip().lower()
        for s in [*(u.it_skills or []), *(u.skills or [])]
        if s and len(s.strip()) > 1
    }
    text = f"{job.title} {' '.join(job.tags)} {job.description}".lower()
    matched = [s for s in skill_tokens if s in text]

    score = 30.0 + min(len(matched) * 8.0, 50.0)
    pref_locs = {loc.split("/")[0].strip().lower() for loc in (u.preferred_locations or config.search.locations)}
    job_loc = (job.location or "").lower()
    if any(loc in job_loc for loc in pref_locs if loc):
        score += 10.0
    if u.current_designation and u.current_designation.lower() in job.title.lower():
        score += 5.0

    score = min(95.0, max(5.0, score))
    reason = f"Skills: {', '.join(matched[:4])}" if matched else "Limited skill overlap"
    return score, reason


def score_jobs(
    jobs: Iterable[Job],
    config: AppConfig,
    batch_size: int = 15,
    api_key: str = "",
) -> list[Job]:
    """Score a list of jobs 0-100 against the candidate profile using AI."""
    job_list = list(jobs)
    if not job_list:
        return []

    llm = _get_scorer_llm(api_key)
    profile_text = _profile_summary_text(config)
    prefs_text = _preferences_text(config)

    for start in range(0, len(job_list), batch_size):
        batch = job_list[start : start + batch_size]
        if llm is None:
            for job in batch:
                job.ai_score, job.score_reason = _fallback_score(job, config)
            continue

        jobs_block = "\n".join(
            f"{idx}. Title: {j.title} | Company: {j.company} | Location: {j.location} | "
            f"Exp: {j.experience} | Salary: {j.salary} | Skills: {', '.join(j.tags[:10])}"
            + (f" | External Apply: Yes" if j.is_external_apply else "")
            + (f" | Description: {j.description[:600]}" if j.description else "")
            for idx, j in enumerate(batch)
        )
        prompt = _build_scoring_prompt(profile_text, prefs_text, jobs_block)

        try:
            content = _extract_response_text(llm.invoke(prompt))
            parsed = parse_llm_json(content, expect=dict)
            for idx, job in enumerate(batch):
                entry = parsed.get(str(idx))
                if isinstance(entry, dict) and "score" in entry:
                    job.ai_score = float(entry["score"])
                    job.score_reason = str(entry.get("reason", ""))[:300]
                else:
                    job.ai_score, job.score_reason = _fallback_score(job, config)
        except Exception as exc:
            warning(f"Gemini batch scoring failed, using fallback: {exc}")
            for job in batch:
                job.ai_score, job.score_reason = _fallback_score(job, config)

    return job_list


def evaluate_job_fit(job: Job, config: AppConfig, api_key: str = "") -> dict:
    """Deeply evaluate a single job's full JD like a careful human before clicking Apply."""
    veto_reason = _check_veto(job, config)
    if veto_reason:
        return {"apply": False, "score": 0.0, "reason": veto_reason}

    if config.apply.skip_external_apply and job.is_external_apply:
        return {"apply": False, "score": 30.0, "reason": "External redirect job (skipped per settings)"}

    exp_ok, exp_reason = is_experience_compatible(job.experience, config)
    if not exp_ok:
        return {"apply": False, "score": 25.0, "reason": exp_reason}

    llm = _get_scorer_llm(api_key)
    if llm is None:
        score, reason = _fallback_score(job, config)
        return {
            "apply": score >= config.apply.score_threshold,
            "score": score,
            "reason": reason,
        }

    profile_text = _profile_summary_text(config)
    prefs_text = _preferences_text(config)
    desc_text = (job.description or "").strip()[:3000] or "No full JD text provided; rely on skills/title."

    prompt = f"""You are a job candidate carefully reading a full job posting right before deciding whether to click Apply.

## CANDIDATE PROFILE:
{profile_text}

## PREFERENCES & CONSTRAINTS:
{prefs_text}

## JOB POSTING TO REVIEW:
Title: {job.title}
Company: {job.company}
Location: {job.location}
Experience Required: {job.experience or 'Not specified'}
Salary: {job.salary or 'Not disclosed'}
Skills / Tags: {', '.join(job.tags[:15]) or 'None listed'}
Full Job Description:
{desc_text}

## CHECKLIST BEFORE APPLYING:
1. Catch deceptive titles: Does the JD actually ask for a completely different primary stack (e.g., SAP ABAP, Mainframe, Salesforce, Java Spring when candidate is .NET/Python/React) or senior lead duties?
2. Experience realism: Is the required experience compatible with the candidate's experience?
3. Skill overlap: Does the candidate meet a meaningful share of the core requirements?
4. Location & dealbreakers: Any hard mismatch?

Return ONLY valid JSON:
{{"apply": true, "score": 85, "reason": "One concise sentence naming specific matched or missing skills."}}"""

    try:
        content = _extract_response_text(llm.invoke(prompt))
        parsed = parse_llm_json(content, expect=dict)
        if isinstance(parsed, dict) and ("apply" in parsed or "score" in parsed):
            score = float(parsed.get("score", job.ai_score or 0.0))
            score = max(0.0, min(100.0, score))
            apply_decision = bool(parsed.get("apply", score >= config.apply.score_threshold))
            if score < config.apply.score_threshold:
                apply_decision = False
            reason = str(parsed.get("reason", "")).strip()[:300] or job.score_reason
            return {"apply": apply_decision, "score": score, "reason": reason}
    except Exception as exc:
        warning(f"Gemini deep fit check failed for {job.job_id}, using fallback: {exc}")

    score, reason = _fallback_score(job, config)
    return {
        "apply": score >= config.apply.score_threshold,
        "score": score,
        "reason": reason,
    }
