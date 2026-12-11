import html
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Optional

from curl_cffi.requests import Session

from src.config.constants import (
    BASE_URL,
    ENDPOINTS,
    APPID_SEARCH,
    APPID_APPLY,
    APPID_HISTORY,
    SYSTEMID_SEARCH,
    SYSTEMID_APPLY,
    DEFAULT_SEARCH_PARAMS,
)
from src.client.anti_bot import generate_nkparam
from src.utils.logger import info, success, error, warning


class RecaptchaBlockedError(Exception):
    """Raised when Naukri gates an endpoint behind a reCAPTCHA challenge."""


def _clean_html(raw: str) -> str:
    if not raw:
        return ""
    text = re.sub(r"<[^>]+>", " ", html.unescape(raw))
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Job:
    job_id: str
    title: str
    company: str
    location: str = ""
    experience: str = ""
    salary: str = ""
    description: str = ""
    jd_url: str = ""
    tags: list[str] = field(default_factory=list)
    is_external_apply: bool = False
    ai_score: float = 0.0
    score_reason: str = ""


class JobClient:
    def __init__(
        self,
        session: Session,
        auth_token: str,
        refresh_token_fn: Optional[Callable[[], Optional[str]]] = None,
    ):
        self.session = session
        self.auth_token = auth_token
        self._refresh_token_fn = refresh_token_fn
        self.details_blocked_by_recaptcha = False
        self._last_chatbot_session: dict[str, dict] = {}

    def _search_headers(self) -> dict:
        return {
            "appid": APPID_SEARCH,
            "systemid": SYSTEMID_SEARCH,
            "nkparam": generate_nkparam("srp"),
        }

    def _apply_headers(self) -> dict:
        return {
            "authorization": f"Bearer {self.auth_token}",
            "appid": APPID_APPLY,
            "systemid": SYSTEMID_APPLY,
        }

    def search_jobs(
        self,
        keyword: str,
        location: str = "",
        experience: int = 2,
        page: int = 1,
        results_per_page: int = 20,
        job_age: Optional[int] = None,
        filters: Optional[dict] = None,
    ) -> tuple[list["Job"], dict]:
        """Search jobs. Returns (jobs, clusters) where clusters is the raw filter metadata from the API.

        `filters` are raw Naukri query params (e.g. {"salaryRange": "6to10"}).
        Values may be a string or a list/tuple (sent as repeated params for multi-select).
        """
        url = f"{BASE_URL}{ENDPOINTS['job_search']}"

        if location and "/" in location:
            location = location.split("/")[0].strip()

        slug = re.sub(r"[^a-z0-9]+", "-", keyword.lower()).strip("-")
        loc_slug = re.sub(r"[^a-z0-9]+", "-", location.lower()).strip("-") if location else ""
        seo_key = f"{slug}-jobs"
        if loc_slug:
            seo_key += f"-in-{loc_slug}"
        if page > 1:
            seo_key += f"-{page}"

        params = {
            **DEFAULT_SEARCH_PARAMS,
            "noOfResults": results_per_page,
            "keyword": keyword,
            "k": keyword,
            "pageNo": page,
            "experience": experience,
            "seoKey": seo_key,
            "nignbevent_src": "JobSearchPage",
        }
        if job_age is not None:
            params["jobAge"] = job_age
        if location:
            params["location"] = location
            params["l"] = location

        if filters:
            for api_param, value in filters.items():
                if isinstance(value, (list, tuple)):
                    values = [str(v).strip() for v in value if str(v).strip()]
                    if values:
                        params[api_param] = values
                elif value is not None and str(value).strip():
                    params[api_param] = str(value).strip()

        headers = self._search_headers()
        resp = self.session.get(url, params=params, headers=headers)

        if resp.status_code == 403:
            warning("Search got 403 — nkparam token may be expired, retrying...")
            headers["nkparam"] = generate_nkparam("srp")
            resp = self.session.get(url, params=params, headers=headers)
            if resp.status_code == 403:
                error("Search failed with 403 after retry.")
                return [], {}

        if resp.status_code == 406:
            return [], {}

        if resp.status_code == 400 and "Requested page number doesn't exists" in resp.text:
            return [], {}

        if resp.status_code != 200:
            error(f"Search failed ({keyword!r}, {location!r}, p{page}): {resp.status_code} — {resp.text[:300]}")
            return [], {}

        data = resp.json()
        clusters = data.get("clusters", {})
        return self._parse_search_results(data), clusters

    def _parse_search_results(self, data: dict) -> list[Job]:
        jobs = []
        job_details = data.get("jobDetails", data.get("jobs", []))
        for item in job_details:
            placeholders = item.get("placeholders", [])
            ph_map = {}
            for ph in placeholders:
                ph_map[ph.get("type", "")] = ph.get("label", "")

            job = Job(
                job_id=str(item.get("jobId", "")),
                title=item.get("title", ""),
                company=item.get("companyName", ""),
                location=ph_map.get("location", ""),
                experience=ph_map.get("experience", ""),
                salary=ph_map.get("salary", ""),
                description=_clean_html(str(item.get("jobDescription") or item.get("description") or "")),
                jd_url=item.get("jdURL", ""),
                tags=[t.strip() for t in str(item.get("tagsAndSkills", "")).split(",") if t.strip()],
                is_external_apply=bool(item.get("companyApplyUrl") or item.get("applyRedirectUrl")),
            )
            if job.job_id:
                jobs.append(job)
        return jobs

    def get_job_details(self, job_id: str) -> Optional[dict]:
        if self.details_blocked_by_recaptcha:
            return None
        url = f"{BASE_URL}{ENDPOINTS['job_details'].format(job_id=job_id)}"
        headers = {
            **self._search_headers(),
            "authorization": f"Bearer {self.auth_token}",
        }
        resp = self.session.get(url, headers=headers)

        if resp.status_code == 406:
            data = resp.json()
            if "recaptcha" in str(data).lower():
                self.details_blocked_by_recaptcha = True
                error("Recaptcha triggered on job details (406). Stopping job-details requests.")
                return None
            return None

        if resp.status_code != 200:
            error(f"Failed to get job details for {job_id}: {resp.status_code}")
            return None

        return resp.json()

    def fetch_job_description(self, job_id: str) -> str:
        """Fetch and clean the full job description text from jobapi/v4/job/{job_id}."""
        data = self.get_job_details(job_id)
        if not isinstance(data, dict):
            return ""
        detail = data.get("jobDetail", data)
        if not isinstance(detail, dict):
            return ""
        raw_desc = (
            detail.get("description")
            or detail.get("jobDescription")
            or detail.get("shortDescription")
            or ""
        )
        return _clean_html(str(raw_desc))

    @staticmethod
    def _extract_questionnaire(data: dict, job_id: str) -> list[dict]:
        """Extract screening questions from Naukri's apply-workflow response."""
        top_q = data.get("questionnaire")
        if isinstance(top_q, list) and top_q:
            return top_q
        if isinstance(top_q, dict) and isinstance(top_q.get("questions"), list) and top_q["questions"]:
            return top_q["questions"]

        jobs = data.get("jobs")
        if isinstance(jobs, list):
            for entry in jobs:
                if not isinstance(entry, dict):
                    continue
                if entry.get("jobId") and str(entry.get("jobId")) != str(job_id):
                    continue
                q_list = entry.get("questionnaire")
                if isinstance(q_list, list) and q_list:
                    return q_list
            for entry in jobs:
                if isinstance(entry, dict) and isinstance(entry.get("questionnaire"), list) and entry["questionnaire"]:
                    return entry["questionnaire"]
        return []

    @staticmethod
    def _match_chatbot_answer(
        speech_texts: list[str],
        questionnaire: list[dict],
        answers: dict,
    ) -> tuple[str, str]:
        """Match chatbot's current question prompt to the answered questionnaire entry."""
        combined = " ".join(speech_texts).lower()
        for q in questionnaire:
            q_id = str(q.get("questionId", q.get("id", "")))
            q_text = str(q.get("questionName") or q.get("questionText") or q.get("text") or "").strip()
            if not q_id or q_id not in answers:
                continue
            if q_text and q_text.lower() in combined:
                ans = str(answers[q_id])
                opt_id = "-1"
                raw_opts = q.get("answerOption")
                if isinstance(raw_opts, dict):
                    for k, v in raw_opts.items():
                        if str(k) == ans or str(v).strip().lower() == ans.strip().lower():
                            ans = str(v)
                            opt_id = str(k)
                            break
                return ans, opt_id
        return "", "-1"

    def _complete_chatbot_apply(
        self,
        job_id: str,
        initial_data: dict,
        questionnaire: list[dict],
        answers: dict,
        base_payload: dict,
    ) -> Optional[dict]:
        """Walk Naukri's botapi/v5/respond steps with pre-answered Q&A and resubmit applyData."""
        cb = initial_data.get("chatbotResponse") if isinstance(initial_data.get("chatbotResponse"), dict) else None
        if not cb:
            return None
        conv_name = cb.get("currentConversationName") or f"{job_id}_apply"
        bot_url = f"{BASE_URL}{ENDPOINTS['chatbot_respond']}"
        headers = {
            **self._apply_headers(),
            "systemid": "jobseeker",
        }

        cur = cb
        committed_apply_data = None
        for _ in range(max(len(questionnaire) + 4, 8)):
            speech = [
                str(s.get("response", ""))
                for s in (cur.get("speechResponse") or [])
                if isinstance(s, dict) and s.get("response")
            ]
            ans_text, opt_id = self._match_chatbot_answer(speech, questionnaire, answers)
            if not ans_text:
                break

            bot_payload = {
                "input": {"text": [ans_text], "id": [opt_id]},
                "appName": conv_name,
                "domain": "Naukri",
                "conversation": conv_name,
                "channel": "web",
                "status": "Returning",
                "deviceType": "WEB",
            }
            bot_resp = self.session.post(bot_url, json=bot_payload, headers=headers)
            if bot_resp.status_code != 200:
                break
            cur = bot_resp.json()
            other_parms = cur.get("otherParms") if isinstance(cur.get("otherParms"), dict) else {}
            if other_parms.get("applyData"):
                committed_apply_data = other_parms["applyData"]
                break
            if cur.get("applyData") and cur.get("dataCommitted"):
                committed_apply_data = cur["applyData"]
                break
            if cur.get("isLeafNode"):
                break

        if not committed_apply_data:
            return None

        final_payload = {**base_payload, "applyData": committed_apply_data}
        final_resp = self.session.post(f"{BASE_URL}{ENDPOINTS['apply']}", json=final_payload, headers=self._apply_headers())
        if final_resp.status_code == 200:
            return final_resp.json()
        return None

    def apply_to_job(
        self,
        job_id: str,
        answers: Optional[dict] = None,
    ) -> dict:
        url = f"{BASE_URL}{ENDPOINTS['apply']}"
        headers = self._apply_headers()

        sid = str(int(time.time())) + "0000000"
        payload = {
            "strJobsarr": [job_id],
            "applyTypeId": "107",
            "applySrc": "srp",
            "sid": sid,
            "logstr": "",
        }

        if answers:
            payload["applyData"] = {job_id: {"answers": answers}}

        resp = self.session.post(url, json=payload, headers=headers)

        if resp.status_code == 401 and self._refresh_token_fn:
            new_token = self._refresh_token_fn()
            if new_token:
                self.auth_token = new_token
                resp = self.session.post(url, json=payload, headers=self._apply_headers())

        if resp.status_code == 200:
            data = resp.json()
            questionnaire = self._extract_questionnaire(data, job_id)
            apply_status = data.get("applyStatus") if isinstance(data.get("applyStatus"), dict) else {}
            job_status = apply_status.get(job_id)

            if questionnaire and not answers:
                self._last_chatbot_session[job_id] = data
                return {
                    "success": False,
                    "needs_questionnaire": True,
                    "questionnaire": questionnaire,
                    "data": data,
                }

            if answers and questionnaire and (job_status is None or not str(job_status).startswith(("200", "409"))):
                cb_source = data if data.get("chatbotResponse") else self._last_chatbot_session.get(job_id)
                if cb_source:
                    cb_final = self._complete_chatbot_apply(job_id, cb_source, questionnaire, answers, payload)
                    if isinstance(cb_final, dict):
                        data = cb_final
                        questionnaire = self._extract_questionnaire(data, job_id)
                        apply_status = data.get("applyStatus") if isinstance(data.get("applyStatus"), dict) else {}
                        job_status = apply_status.get(job_id)

            self._last_chatbot_session.pop(job_id, None)

            if job_status is not None:
                code = str(job_status)
                if code.startswith("200"):
                    return {"success": True, "data": data}
                if code == "409001":
                    return {"success": True, "already_applied": True, "data": data}
                return {
                    "success": False,
                    "error": f"Apply rejected by Naukri (applyStatus={code})",
                }

            if questionnaire:
                return {
                    "success": False,
                    "error": "Questionnaire still pending; application was not submitted to Naukri.",
                }

            return {"success": True, "data": data}

        if resp.status_code == 401:
            return {
                "success": False,
                "auth_error": True,
                "error": "Apply failed: 401 — nauk_at token expired or unauthorized. Please refresh your Naukri session.",
            }

        return {
            "success": False,
            "error": f"Apply failed: {resp.status_code} — {resp.text[:300]}",
        }

    def get_apply_history(self, page: int = 1) -> list[str]:
        url = f"{BASE_URL}{ENDPOINTS['apply_history']}"
        headers = {
            "authorization": f"Bearer {self.auth_token}",
            "appid": APPID_HISTORY,
            "systemid": "jobseeker",
        }
        params = {"pageNo": page, "noOfResults": 50}
        resp = self.session.get(url, params=params, headers=headers)
        if resp.status_code != 200:
            return []

        data = resp.json()
        items = data.get("applyDetails", data.get("jobs", []))
        return [str(j.get("jobId", "")) for j in items if isinstance(j, dict) and j.get("jobId")]
