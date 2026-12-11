import json
from typing import Optional

from src.client.job_client import Job
from src.config.settings import AppConfig
from src.utils.logger import info, warning


def _build_scoring_prompt(jobs: list[Job], config: AppConfig) -> str:
    u = config.user_data
    profile_text = f"""
Candidate Profile:
- Name: {u.name}
- Current Role: {u.current_designation} at {u.current_company}
- Skills: {', '.join(u.skills)}
- IT Skills: {', '.join(u.it_skills)}
- Experience: {u.total_experience}
- Current CTC: {u.current_ctc}
- Expected CTC: {config.expected_ctc_override or u.expected_ctc}
- Location: {u.current_location}
- Preferred Locations: {', '.join(config.search.locations)}
- Headline: {u.headline}
"""

    jobs_text = ""
    for i, job in enumerate(jobs):
        jobs_text += f"""
Job {i}:
  Title: {job.title}
  Company: {job.company}
  Location: {job.location}
  Experience: {job.experience}
  Salary: {job.salary}
  Tags: {', '.join(job.tags)}
"""

    return f"""{profile_text}

Score each job 0-100 for how well it matches this candidate.
Scoring guide:
- 90-100: Perfect match, apply immediately
- 75-89: Strong match
- 55-74: Decent match, worth considering
- 30-54: Weak match
- 10-29: Poor match
- 0-9: Do not apply (completely irrelevant or intern/trainee)

{jobs_text}

Return ONLY valid JSON in this format, no other text:
{{"0": {{"score": 85, "reason": "Strong Python backend match"}}, "1": {{"score": 40, "reason": "Frontend heavy, not ideal"}}}}
"""


def score_jobs_with_gemini(
    jobs: list[Job],
    config: AppConfig,
    batch_size: int = 30,
) -> list[Job]:
    from src.config.settings import get_gemini_api_key
    api_key = get_gemini_api_key()
    if not api_key:
        warning("No Gemini API key in .env. Skipping AI scoring.")
        return jobs

    try:
        import google.generativeai as genai
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel("gemini-3.5-flash-lite")
    except Exception as e:
        warning(f"Failed to initialize Gemini: {e}")
        return jobs

    scored_jobs = list(jobs)

    for batch_start in range(0, len(jobs), batch_size):
        batch = jobs[batch_start : batch_start + batch_size]
        prompt = _build_scoring_prompt(batch, config)

        try:
            response = model.generate_content(
                prompt,
                generation_config={"temperature": 0.2, "max_output_tokens": 4096},
            )
            text = response.text.strip()
            text = text.strip("`").removeprefix("json").strip()

            start = text.find("{")
            end = text.rfind("}") + 1
            if start >= 0 and end > start:
                scores = json.loads(text[start:end])
            else:
                warning(f"Could not parse Gemini response for batch starting at {batch_start}")
                continue

            for idx_str, score_data in scores.items():
                idx = int(idx_str)
                if 0 <= idx < len(batch):
                    batch[idx].ai_score = score_data.get("score", 0)
                    batch[idx].score_reason = score_data.get("reason", "")
                    scored_jobs[batch_start + idx] = batch[idx]

            info(f"Scored batch {batch_start // batch_size + 1}: {len(scores)} jobs")

        except Exception as e:
            warning(f"Gemini scoring failed for batch: {e}")

    return scored_jobs
