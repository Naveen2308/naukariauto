import re
from dataclasses import dataclass, field
from typing import Optional

from curl_cffi.requests import Session

from src.config.constants import BASE_URL, ENDPOINTS, APPID_PROFILE, SYSTEMID_PROFILE
from src.utils.logger import info, success, error, warning


@dataclass
class NaukriProfile:
    profile_id: str = ""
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
    preferred_locations: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    it_skills: list[str] = field(default_factory=list)
    education: list[dict] = field(default_factory=list)
    employment: list[dict] = field(default_factory=list)
    dob: str = ""
    gender: str = ""
    marital_status: str = ""
    resume_headline: str = ""
    profile_score: int = 0
    raw_data: dict = field(default_factory=dict)


class ProfileClient:
    def __init__(self, session: Session, auth_token: str):
        self.session = session
        self.auth_token = auth_token
        self._profile_id: Optional[str] = None
        self._form_key: Optional[str] = None
        self._cached_profile: Optional[NaukriProfile] = None

    def _headers(self) -> dict:
        return {
            "authorization": f"Bearer {self.auth_token}",
            "appid": APPID_PROFILE,
            "systemid": SYSTEMID_PROFILE,
        }

    def get_profile_id(self) -> Optional[str]:
        if self._profile_id:
            return self._profile_id

        url = f"{BASE_URL}{ENDPOINTS['profile_dashboard']}"
        resp = self.session.get(url, headers=self._headers())
        if resp.status_code != 200:
            error(f"Failed to get profile dashboard: {resp.status_code}")
            return None

        data = resp.json()
        dashboard = data.get("dashBoard", data)
        self._profile_id = str(dashboard.get("profileId", ""))
        return self._profile_id or None

    def _decode_jwt(self) -> dict:
        import base64, json as _json
        try:
            parts = self.auth_token.split(".")
            payload = parts[1] + "=" * (4 - len(parts[1]) % 4)
            return _json.loads(base64.b64decode(payload))
        except Exception:
            return {}

    def _fetch_self_profile(self) -> dict:
        url = f"{BASE_URL}{ENDPOINTS['full_profile']}"
        resp = None
        for level in (4, 3, 2):
            resp = self.session.get(url, params={"expand_level": level}, headers=self._headers())
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code != 400:
                break
        status = resp.status_code if resp is not None else "unknown"
        body = resp.text[:300] if resp is not None else ""
        warning(f"Full profile fetch returned {status} ({body}), using dashboard data only.")
        return {}

    @staticmethod
    def _format_ctc(ctc_obj, absolute_val=None, fallback_raw=None) -> str:
        if isinstance(ctc_obj, dict):
            lacs_val = (ctc_obj.get("lacs") or {}).get("value")
            thou_val = (ctc_obj.get("thousands") or {}).get("value")
            if lacs_val is not None or thou_val is not None:
                try:
                    lacs = int(lacs_val or 0)
                    thousands = int(thou_val or 0)
                    total = lacs + thousands / 100.0
                    return f"{total:.1f} LPA"
                except (TypeError, ValueError):
                    pass

        for raw in (absolute_val, fallback_raw):
            if raw:
                s = str(raw).strip()
                try:
                    num = float(s)
                    if num > 10000:
                        num /= 100000.0
                    return f"{num:.1f} LPA"
                except ValueError:
                    return s
        return ""

    @staticmethod
    def _format_experience(exp_obj, fallback_raw=None) -> str:
        if isinstance(exp_obj, dict):
            try:
                y = int(exp_obj.get("year") if exp_obj.get("year") is not None else exp_obj.get("years", 0))
                m = int(exp_obj.get("month") if exp_obj.get("month") is not None else exp_obj.get("months", 0))
                return f"{y} years {m} months" if m else f"{y} years"
            except (TypeError, ValueError):
                pass

        if fallback_raw:
            try:
                years = float(fallback_raw)
                y = int(years)
                m = int((years - y) * 12)
                return f"{y} years {m} months" if m else f"{y} years"
            except (TypeError, ValueError):
                return str(fallback_raw)
        return ""

    def fetch_full_profile(self) -> Optional[NaukriProfile]:
        if self._cached_profile:
            return self._cached_profile

        info("Fetching your complete Naukri profile...")

        profile_id = self.get_profile_id()
        if not profile_id:
            error("Cannot fetch profile: profile ID not found.")
            return None

        dashboard = self._fetch_dashboard()
        self_data = self._fetch_self_profile()
        jwt_data = self._decode_jwt()

        user_data = self_data.get("user", {})
        profiles_list = self_data.get("profile", [])
        if isinstance(profiles_list, list) and profiles_list:
            profile_obj = next(
                (pr for pr in profiles_list if pr.get("isActiveProfile")),
                profiles_list[0],
            )
        elif isinstance(profiles_list, dict):
            profile_obj = profiles_list
        else:
            profile_obj = {}

        # Education: prefer v2/users/self educations, fallback to dashboard
        education = []
        for edu in self_data.get("educations", []):
            course = edu.get("course")
            spec = edu.get("specialisation")
            education.append({
                "degree": course.get("value", "") if isinstance(course, dict) else str(course or ""),
                "specialization": spec.get("value", "") if isinstance(spec, dict) else str(spec or ""),
                "institution": edu.get("institute", ""),
                "year": edu.get("yearOfCompletion", ""),
                "percentage": edu.get("marks", ""),
            })
        if not education:
            edu_data = dashboard.get("education", {})
            if edu_data:
                education.append({
                    "degree": edu_data.get("course", ""),
                    "specialization": edu_data.get("spec", ""),
                    "institution": edu_data.get("institute", ""),
                })

        # Employment: from v2/users/self employments
        employment = []
        for emp in self_data.get("employments", []):
            role_obj = emp.get("role")
            role_val = role_obj.get("value", "") if isinstance(role_obj, dict) else ""
            employment.append({
                "company": emp.get("organization", ""),
                "designation": emp.get("designation") or role_val or "",
                "from": emp.get("startDate", ""),
                "to": emp.get("endDate") or "Present",
                "description": emp.get("jobDescription", ""),
                "is_current": emp.get("employmentType") == "current",
            })

        email = user_data.get("email", "") or dashboard.get("username", "") or jwt_data.get("ud_username", "")
        phone = user_data.get("mobile", "") or dashboard.get("mvn", "")

        experience_str = self._format_experience(
            profile_obj.get("experience"),
            fallback_raw=dashboard.get("rawTotalExperience"),
        )
        current_ctc = self._format_ctc(
            profile_obj.get("ctc"),
            absolute_val=profile_obj.get("absoluteCtc"),
            fallback_raw=dashboard.get("rawCtc"),
        )
        expected_ctc = self._format_ctc(
            profile_obj.get("expectedCtc"),
            absolute_val=profile_obj.get("absoluteExpectedCtc"),
        )

        city_obj = profile_obj.get("city")
        current_location = (
            city_obj.get("value", "") if isinstance(city_obj, dict) else str(city_obj or "")
        )

        pref_locs_raw = profile_obj.get("newLocationPrefId") or profile_obj.get("locationPrefId") or []
        preferred_locations = [
            loc.get("value", "").split("/")[0].strip()
            for loc in pref_locs_raw
            if isinstance(loc, dict) and loc.get("value")
        ]

        key_skills_raw = profile_obj.get("keySkills", "")
        skills = (
            [s.strip() for s in key_skills_raw.split(",") if s.strip()]
            if isinstance(key_skills_raw, str)
            else self._extract_skills(profile_obj, dashboard)
        )

        it_skills = [
            s.get("skill", "").strip()
            for s in self_data.get("itskills", [])
            if isinstance(s, dict) and s.get("skill")
        ]

        notice_obj = profile_obj.get("noticePeriod")
        notice_period = (
            notice_obj.get("value", "") if isinstance(notice_obj, dict) else str(notice_obj or "")
        )

        marital_obj = profile_obj.get("maritalStatus")
        marital_status = (
            (marital_obj.get("value") or "") if isinstance(marital_obj, dict) else str(marital_obj or "")
        )

        current_designation = dashboard.get("desig", "") or (
            employment[0].get("designation", "") if employment else ""
        )
        current_company = dashboard.get("organization", "") or (
            employment[0].get("company", "") if employment else ""
        )

        p = NaukriProfile(
            profile_id=profile_id,
            name=profile_obj.get("name", "") or dashboard.get("name", ""),
            email=email,
            phone=phone,
            headline=profile_obj.get("resumeHeadline", ""),
            summary=profile_obj.get("summary", ""),
            current_ctc=current_ctc,
            expected_ctc=expected_ctc,
            notice_period=notice_period,
            total_experience=experience_str,
            current_designation=current_designation,
            current_company=current_company,
            current_location=current_location,
            preferred_locations=preferred_locations,
            skills=skills,
            it_skills=it_skills,
            education=education,
            employment=employment,
            dob=profile_obj.get("birthDate", "") or "",
            gender=profile_obj.get("gender", "") or "",
            marital_status=marital_status,
            resume_headline=profile_obj.get("resumeHeadline", ""),
            profile_score=int(dashboard.get("pc") or profile_obj.get("pc") or 0),
            raw_data=self_data or dashboard,
        )

        self._cached_profile = p
        success(f"Profile fetched: {p.name} — {p.current_designation} at {p.current_company}")
        return p

    def _fetch_dashboard(self) -> dict:
        url = f"{BASE_URL}{ENDPOINTS['profile_dashboard']}"
        resp = self.session.get(url, headers=self._headers())
        if resp.status_code == 200:
            data = resp.json()
            return data.get("dashBoard", data)
        return {}

    def _fetch_employment(self, profile_id: str) -> list[dict]:
        url = f"{BASE_URL}{ENDPOINTS['employment'].format(profile_id=profile_id)}"
        resp = self.session.get(url, headers=self._headers())
        if resp.status_code != 200:
            return []
        data = resp.json()
        employments = data if isinstance(data, list) else data.get("employments", data.get("employment", []))
        result = []
        for emp in employments:
            result.append({
                "company": emp.get("companyName", emp.get("company", "")),
                "designation": emp.get("designation", emp.get("title", "")),
                "from": emp.get("from", emp.get("joiningDate", "")),
                "to": emp.get("to", emp.get("relievingDate", "Present")),
                "description": emp.get("description", emp.get("jobDescription", "")),
                "is_current": emp.get("isCurrent", emp.get("currentlyWorking", False)),
            })
        return result

    def _fetch_education(self, profile_id: str) -> list[dict]:
        url = f"{BASE_URL}{ENDPOINTS['education'].format(profile_id=profile_id)}"
        resp = self.session.get(url, headers=self._headers())
        if resp.status_code != 200:
            return []
        data = resp.json()
        educations = data if isinstance(data, list) else data.get("educations", data.get("education", []))
        result = []
        for edu in educations:
            result.append({
                "degree": edu.get("degree", edu.get("course", "")),
                "specialization": edu.get("specialization", edu.get("stream", "")),
                "institution": edu.get("institute", edu.get("university", "")),
                "year": edu.get("yearOfCompletion", edu.get("passOutYear", "")),
                "percentage": edu.get("percentage", edu.get("marks", "")),
            })
        return result

    def _extract(self, profile: dict, keys: list[str], fallback: dict = None) -> str:
        for key in keys:
            val = profile.get(key)
            if val:
                return str(val).strip()
        if fallback:
            for key in keys:
                val = fallback.get(key)
                if val:
                    return str(val).strip()
        return ""

    def _extract_ctc(self, profile: dict, dashboard: dict) -> str:
        for key in ["currentCtc", "currentSalary", "currentCTC", "ctc", "rawCtc"]:
            val = profile.get(key) or dashboard.get(key)
            if val:
                v = str(val).strip()
                if v.isdigit() and int(v) > 0:
                    lakhs = int(v) / 100000 if int(v) > 10000 else int(v)
                    return f"{lakhs:.1f} LPA"
                return v
        return ""

    def _extract_experience(self, profile: dict, dashboard: dict) -> str:
        for key in ["totalExperience", "experience", "workExperience", "rawTotalExperience"]:
            val = profile.get(key) or dashboard.get(key)
            if val:
                if isinstance(val, dict):
                    years = val.get("years", 0)
                    months = val.get("months", 0)
                    return f"{years} years {months} months" if months else f"{years} years"
                return str(val).strip()
        return ""

    def _extract_skills(self, profile: dict, dashboard: dict) -> list[str]:
        for key in ["keySkills", "skills", "skill", "keyskills"]:
            val = profile.get(key) or dashboard.get(key)
            if val:
                if isinstance(val, list):
                    return [self._skill_name(s) for s in val if self._skill_name(s)]
                if isinstance(val, str):
                    return [s.strip() for s in val.split(",") if s.strip()]
        return []

    def _extract_it_skills(self, profile: dict) -> list[str]:
        for key in ["itSkills", "itskills", "technicalSkills"]:
            val = profile.get(key)
            if val and isinstance(val, list):
                return [self._skill_name(s) for s in val if self._skill_name(s)]
        return []

    def _extract_list(self, profile: dict, keys: list[str]) -> list[str]:
        for key in keys:
            val = profile.get(key)
            if val:
                if isinstance(val, list):
                    return [str(v.get("name", v) if isinstance(v, dict) else v) for v in val]
                if isinstance(val, str):
                    return [v.strip() for v in val.split(",") if v.strip()]
        return []

    @staticmethod
    def _skill_name(skill) -> str:
        if isinstance(skill, dict):
            return str(skill.get("name", skill.get("skill", skill.get("value", "")))).strip()
        return str(skill).strip()

    def _get_form_key(self) -> Optional[str]:
        if self._form_key:
            return self._form_key

        url = f"{BASE_URL}{ENDPOINTS['profile_page']}"
        resp = self.session.get(url, headers=self._headers())
        if resp.status_code != 200:
            return None

        match = re.search(r'formKey["\s:]+["\']([^"\']+)', resp.text)
        if match:
            self._form_key = match.group(1)
        return self._form_key

    def update_headline(self, headline: str) -> bool:
        profile_id = self.get_profile_id()
        if not profile_id:
            error("Cannot update headline: profile ID not found.")
            return False

        url = f"{BASE_URL}{ENDPOINTS['profile_update']}"
        headers = {
            **self._headers(),
            "x-http-method-override": "PUT",
        }
        payload = {
            "profile": {"resumeHeadline": headline},
            "profileId": profile_id,
        }

        resp = self.session.post(url, json=payload, headers=headers)
        if resp.status_code == 200:
            self._cached_profile = None
            success(f"Headline updated: {headline[:60]}...")
            return True

        error(f"Headline update failed: {resp.status_code} ({resp.text[:200]})")
        return False

    def upload_resume(self, file_path: str) -> bool:
        form_key = self._get_form_key()
        profile_id = self.get_profile_id()
        if not form_key or not profile_id:
            error("Cannot upload resume: missing form key or profile ID.")
            return False

        info(f"Uploading resume: {file_path}")
        validate_url = ENDPOINTS["file_validation"]
        with open(file_path, "rb") as f:
            files = {"file": (file_path.split("\\")[-1].split("/")[-1], f)}
            data = {
                "formKey": form_key,
                "fileName": file_path.split("\\")[-1].split("/")[-1],
                "fileKey": "txtResume",
            }
            resp = self.session.post(validate_url, files=files, data=data, headers=self._headers())

        if resp.status_code != 200:
            error(f"Resume validation failed: {resp.status_code}")
            return False

        file_data = resp.json()
        attach_url = f"{BASE_URL}{ENDPOINTS['resume_attach'].format(profile_id=profile_id)}"
        headers = {
            **self._headers(),
            "x-http-method-override": "PUT",
        }
        payload = {
            "textCV": {
                "formKey": form_key,
                "fileKey": file_data.get("fileKey", "txtResume"),
            }
        }
        resp = self.session.post(attach_url, json=payload, headers=headers)
        if resp.status_code == 200:
            success("Resume uploaded successfully!")
            return True

        error(f"Resume attach failed: {resp.status_code}")
        return False
