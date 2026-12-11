import json
from pathlib import Path
from typing import Callable, Optional

from src.ai.json_utils import parse_llm_json
from src.config.settings import AppConfig, get_gemini_api_key
from src.utils.logger import info, warning

QA_CACHE_PATH = Path(__file__).parent.parent.parent / "data" / "qa_cache.json"

UNKNOWN_SENTINEL = "UNKNOWN"
NEEDS_USER_SENTINEL = "NEEDS_USER"


def _load_cache() -> dict:
    if QA_CACHE_PATH.exists():
        return json.loads(QA_CACHE_PATH.read_text(encoding="utf-8"))
    return {}


def _save_cache(cache: dict) -> None:
    QA_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    QA_CACHE_PATH.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")


def _ask_gemini_smart(
    questions: list[dict],
    config: AppConfig,
    api_key: Optional[str] = None,
) -> dict[str, dict]:
    """
    AI-first approach: send ALL questions to Gemini with full profile context.
    Returns {question_index: {"answer": str, "confidence": "high"|"medium"|"low", "needs_user": bool}}
    The AI decides what it can answer, what needs the user, and how confident it is.
    """
    resolved_key = (api_key or "").strip() or get_gemini_api_key()
    if not resolved_key or not questions:
        return {}

    q_text = "\n".join(
        f"Q{i+1}: {q['text']}"
        + (f" (Options: {', '.join(q['options'])})" if q.get("options") else "")
        for i, q in enumerate(questions)
    )

    u = config.user_data
    skills_str = ", ".join(dict.fromkeys([*(u.it_skills or []), *(u.skills or [])]))
    edu_str = "; ".join(
        f"{e.get('degree', '')} {e.get('specialization', '')} ({e.get('year', '')})".strip()
        for e in (u.education or [])
    )
    emp_str = "; ".join(
        f"{e.get('designation', '')} at {e.get('company', '')} ({e.get('from', '')} to {e.get('to', '')})".strip()
        for e in (u.employment or [])
    )

    prompt = f"""You are a smart job application assistant answering screening questions for a real candidate.
Think like a human applying for a job — read each question carefully and answer naturally.

## RULES — think step by step for each question:

1. **Can I answer this from the profile?** If yes, answer concisely and naturally (not robotic).
   - For experience questions: calculate from employment history, don't just say "Yes"
   - For skill questions: be honest about proficiency — if the candidate has it in IT skills, they're proficient; if only in key skills, they have working knowledge
   - For location/relocation: use preferred locations and willingness data
   - For availability: use notice period
   - For salary/CTC: use the data provided

2. **Is this sensitive personal info NOT in the profile?** (government IDs, bank details, medical info, marital status, caste, religion, criminal record, disability, passport/visa details not mentioned)
   → Answer: "{NEEDS_USER_SENTINEL}" — the candidate must answer this personally.

3. **Is this something I genuinely don't know?** (specific certifications not in education, driving license, shift preferences not mentioned, specific tool versions, etc.)
   → Answer: "{UNKNOWN_SENTINEL}" — I should not guess.

4. **If options are provided**, pick the BEST matching option label. For yes/no questions, actually evaluate the truth — don't blindly say "Yes".

## Candidate Profile:
- Name: {u.name}
- Experience: {u.total_experience}
- Skills (IT): {', '.join(u.it_skills or [])}
- Skills (Key): {', '.join(u.skills or [])}
- All Skills: {skills_str}
- Current Role: {u.current_designation} at {u.current_company}
- Employment History: {emp_str or 'N/A'}
- Education: {edu_str or 'N/A'}
- Notice Period: {u.notice_period}
- Current CTC: {u.current_ctc}
- Expected CTC: {config.expected_ctc_override or u.expected_ctc}
- Current Location: {u.current_location}
- Preferred Locations: {', '.join(u.preferred_locations)}
- Willing to Relocate: {'Yes' if config.willing_to_relocate else 'No'}
- DOB: {u.dob or 'Not provided'}
- Gender: {u.gender or 'Not provided'}
- Summary: {(u.summary or '')[:500]}

## Questions:
{q_text}

## Response Format:
Return ONLY a JSON object. For each question number, provide:
- "answer": your answer string (or "{NEEDS_USER_SENTINEL}" or "{UNKNOWN_SENTINEL}")
- "confidence": "high" (from profile data), "medium" (reasonable inference), "low" (educated guess)

Example: {{"1": {{"answer": "3 years", "confidence": "high"}}, "2": {{"answer": "{NEEDS_USER_SENTINEL}", "confidence": "high"}}, "3": {{"answer": "Yes", "confidence": "medium"}}}}"""

    try:
        from langchain_google_genai import ChatGoogleGenerativeAI
        llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key=resolved_key, temperature=0.1)
        resp = llm.invoke(prompt)
        content = resp.content if hasattr(resp, "content") else str(resp)
        if isinstance(content, list):
            content = "\n".join(
                p.get("text", str(p)) if isinstance(p, dict) else str(p) for p in content
            )
        parsed = parse_llm_json(str(content), expect=dict)
        result: dict[str, dict] = {}
        for k, v in parsed.items():
            if isinstance(v, dict):
                result[str(k)] = {
                    "answer": str(v.get("answer", "")).strip(),
                    "confidence": str(v.get("confidence", "medium")).strip(),
                }
            elif isinstance(v, str):
                result[str(k)] = {"answer": v.strip(), "confidence": "medium"}
        return result
    except Exception as e:
        warning(f"Gemini questionnaire failed: {e}")
        return {}


class QuestionnaireHandler:
    def __init__(
        self,
        config: AppConfig,
        repo=None,
        user_id: int = 1,
        api_key: Optional[str] = None,
    ):
        self.config = config
        self.repo = repo
        self.user_id = user_id
        self.api_key = api_key
        self.cache = self._read_cache()
        self.last_auto_answered: list[dict[str, str]] = []

    def _read_cache(self) -> dict[str, str]:
        if self.repo is not None:
            return self.repo.get_qa_cache(user_id=self.user_id)
        return _load_cache()

    def _write_cache(self) -> None:
        if self.repo is not None:
            return
        _save_cache(self.cache)

    @staticmethod
    def _normalize_options(q: dict) -> list:
        raw_opts = q.get("options")
        if isinstance(raw_opts, list) and raw_opts:
            return raw_opts
        ans_opts = q.get("answerOption")
        if isinstance(ans_opts, dict) and ans_opts:
            return [{"value": str(k), "label": str(v)} for k, v in ans_opts.items()]
        return []

    def answer_questions(
        self,
        questionnaire: list[dict],
        ask_user_fn: Optional[Callable[[str, list], str]] = None,
    ) -> dict[str, str]:
        self.cache = self._read_cache()
        answers: dict[str, str] = {}
        unresolved: list[dict] = []
        self.last_auto_answered = []

        for q in questionnaire:
            q_id = str(q.get("questionId", q.get("id", "")))
            q_text = str(q.get("questionName") or q.get("questionText") or q.get("text") or "").strip()
            options = self._normalize_options(q)

            # Layer 1: persisted user Q&A cache (user has answered this exact question before)
            cached = self.cache.get(q_text.lower()) if q_text else None
            if cached:
                val = self._match_option(cached, options) if options else cached
                answers[q_id] = val
                self.last_auto_answered.append({"question": q_text, "answer": cached, "source": "cache"})
                continue

            opt_labels = [
                str(o.get("label", o.get("value", ""))) if isinstance(o, dict) else str(o)
                for o in (options or [])
            ]
            unresolved.append({"id": q_id, "text": q_text, "options": opt_labels, "raw_options": options})

        # Layer 2: AI answers everything it can — it decides sensitivity and confidence
        if unresolved:
            ai_results = _ask_gemini_smart(unresolved, self.config, api_key=self.api_key)
            still_unresolved: list[dict] = []

            for i, q in enumerate(unresolved):
                idx = str(i + 1)
                ai_result = ai_results.get(idx, {})
                raw_answer = ai_result.get("answer", "")
                confidence = ai_result.get("confidence", "low")
                options = q["raw_options"]

                # AI says this needs the user (sensitive/personal)
                if raw_answer.strip().upper() == NEEDS_USER_SENTINEL:
                    if ask_user_fn:
                        info(f"AI flagged as needing user input: {q['text']}")
                        user_answer = ask_user_fn(q["text"], options)
                        if user_answer:
                            answers[q["id"]] = self._match_option(user_answer, options) if options else user_answer
                            self._cache_answer(q["text"], user_answer, source="user")
                            continue
                    still_unresolved.append(q)
                    continue

                # AI doesn't know
                if not raw_answer or raw_answer.strip().upper() == UNKNOWN_SENTINEL:
                    if ask_user_fn:
                        info(f"AI uncertain, asking user: {q['text']}")
                        user_answer = ask_user_fn(q["text"], options)
                        if user_answer:
                            answers[q["id"]] = self._match_option(user_answer, options) if options else user_answer
                            self._cache_answer(q["text"], user_answer, source="user")
                            continue
                    still_unresolved.append(q)
                    continue

                # AI answered with confidence
                val = self._match_option(raw_answer, options) if options else raw_answer
                answers[q["id"]] = val
                self._cache_answer(q["text"], raw_answer, source=f"ai_{confidence}")
                self.last_auto_answered.append({
                    "question": q["text"],
                    "answer": raw_answer,
                    "source": f"ai ({confidence})",
                })

            # For anything still unresolved (no AI, no user callback): skip rather than guess blindly
            for q in still_unresolved:
                options = q["raw_options"]
                if options:
                    # Last resort: let AI-less fallback pick the most neutral option
                    chosen = self._pick_safest_option(q["text"], options)
                    answers[q["id"]] = str(
                        chosen.get("value", chosen.get("label", "")) if isinstance(chosen, dict) else chosen
                    )
                    self.last_auto_answered.append({
                        "question": q["text"],
                        "answer": str(chosen.get("label", chosen) if isinstance(chosen, dict) else chosen),
                        "source": "fallback",
                    })

        self._write_cache()
        return answers

    def _pick_safest_option(self, question_text: str, options: list) -> object:
        """Pick the safest option when AI is unavailable — prefer neutral/affirmative answers contextually."""
        q_lower = question_text.lower()

        # For yes/no questions about willingness/availability, check profile data
        u = self.config.user_data
        if "relocate" in q_lower:
            target = "yes" if self.config.willing_to_relocate else "no"
            for o in options:
                label = str(o.get("label", o) if isinstance(o, dict) else o).lower()
                if target in label:
                    return o

        if "notice period" in q_lower and u.notice_period:
            for o in options:
                label = str(o.get("label", o) if isinstance(o, dict) else o).lower()
                if u.notice_period.lower() in label or label in u.notice_period.lower():
                    return o

        # Default: first option (avoid blindly picking "Yes")
        return options[0]

    def _match_option(self, answer: str, options: list) -> str:
        if not options:
            return answer
        a_lower = answer.lower().strip()
        for opt in options:
            if isinstance(opt, dict):
                label = str(opt.get("label", opt.get("value", "")))
                value = str(opt.get("value", opt.get("label", "")))
            else:
                label = str(opt)
                value = str(opt)
            if a_lower == label.lower().strip() or a_lower == value.lower().strip():
                return value
        for opt in options:
            if isinstance(opt, dict):
                label = str(opt.get("label", opt.get("value", "")))
                value = str(opt.get("value", opt.get("label", "")))
            else:
                label = str(opt)
                value = str(opt)
            if a_lower in label.lower() or label.lower() in a_lower:
                return value
        first = options[0]
        return str(first.get("value", first.get("label", "")) if isinstance(first, dict) else first)

    def _cache_answer(self, question_text: str, answer: str, source: str = "user") -> None:
        self.cache[question_text.strip().lower()] = answer
        if self.repo is not None:
            self.repo.upsert_qa_cache(question_text, answer, source=source, user_id=self.user_id)
