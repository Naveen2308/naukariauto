import base64
import json
import os
import time
from typing import Callable, Optional

from curl_cffi.requests import Session

from src.config.constants import BASE_URL, ENDPOINTS, APPID_LOGIN, SYSTEMID_LOGIN
from src.config.settings import get_naukri_username, get_naukri_password, get_nauk_at, get_nauk_rt
from src.client.session import create_session
from src.client.anti_bot import generate_vid, generate_nkparam
from src.utils.logger import info, success, error, warning


class NaukriAuth:
    def __init__(
        self,
        nauk_at: Optional[str] = None,
        nauk_rt: Optional[str] = None,
        on_tokens_updated: Optional[Callable[[str, str], None]] = None,
    ):
        self.session: Session = create_session()
        self._on_tokens_updated = on_tokens_updated
        if on_tokens_updated is not None:
            self._nauk_at = nauk_at or ""
            self._nauk_rt = nauk_rt or ""
        else:
            self._nauk_at = nauk_at if nauk_at is not None else get_nauk_at()
            self._nauk_rt = nauk_rt if nauk_rt is not None else get_nauk_rt()

    def decode_jwt_claims(self) -> dict:
        if not self._nauk_at or "." not in self._nauk_at:
            return {}
        try:
            payload_b64 = self._nauk_at.split(".")[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            return json.loads(base64.b64decode(payload_b64))
        except Exception:
            return {}

    @property
    def is_authenticated(self) -> bool:
        return bool(self._nauk_at)

    @property
    def auth_headers(self) -> dict:
        return {
            "authorization": f"Bearer {self._nauk_at}",
            "appid": APPID_LOGIN,
            "systemid": SYSTEMID_LOGIN,
        }

    def start_web_login(self, username: str, password: str) -> dict:
        """Non-blocking login helper for the web API (returns status instead of calling input())."""
        if not username or not password:
            return {"authenticated": False, "error": "Username and password are required."}

        headers = {
            "appid": "105",
            "systemid": "jobseeker",
            "clientid": "d3skt0p",
            "gid": "LOCATION,INDUSTRY,EDUCATION,FAREA_ROLE",
        }
        try:
            nkparam = generate_nkparam("login")
            if nkparam:
                headers["nkparam"] = nkparam
        except Exception:
            pass
        vid = generate_vid("nlogin-login")
        if vid:
            headers["vid"] = vid

        url = f"{BASE_URL}{ENDPOINTS['login']}"
        resp = self.session.post(url, json={"username": username, "password": password}, headers=headers)
        if resp.status_code == 200:
            self._extract_tokens(resp)
            if self._nauk_at:
                self._save_tokens()
                return {"authenticated": True}
            return {"authenticated": False, "error": "Login response OK but no auth token found."}

        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        if resp.status_code == 400 and data.get("otp"):
            otp_url = f"{BASE_URL}{ENDPOINTS['otp_send']}"
            otp_payload = {
                "username": username,
                "flowId": "login",
                "isEmail": "@" in username,
                "isMobile": "@" not in username,
            }
            otp_resp = self.session.post(
                otp_url,
                json=otp_payload,
                headers={"appid": APPID_LOGIN, "systemid": SYSTEMID_LOGIN},
            )
            if otp_resp.status_code == 200:
                return {"authenticated": False, "otp_required": True, "message": "OTP sent to your email/phone."}
            return {"authenticated": False, "error": f"OTP required, but failed to send OTP ({otp_resp.status_code})."}

        msg = data.get("message") or resp.text[:200] or f"HTTP {resp.status_code}"
        return {"authenticated": False, "error": f"Login failed ({resp.status_code}): {msg}"}

    def logout(self) -> None:
        self._nauk_at = ""
        self._nauk_rt = ""
        self.session.cookies.clear()
        self._save_tokens()

    def token_info(self) -> dict:
        if not self._nauk_at:
            return {"has_token": False, "expired": True, "expires_at": None}
        exp_ts = None
        try:
            payload_b64 = self._nauk_at.split(".")[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            payload = json.loads(base64.b64decode(payload_b64))
            exp_ts = payload.get("exp")
        except Exception:
            pass
        return {
            "has_token": True,
            "expired": self._is_token_expired(skew_seconds=0),
            "expires_at": exp_ts,
        }

    def login(self, username: Optional[str] = None, password: Optional[str] = None) -> bool:
        uname = username or get_naukri_username()
        passwd = password or get_naukri_password()
        if not uname or not passwd:
            error("No credentials provided. Set them in config.json or pass as arguments.")
            return False

        info(f"Logging in as {uname}...")

        headers = {
            "appid": "105",
            "systemid": "jobseeker",
            "clientid": "d3skt0p",
            "gid": "LOCATION,INDUSTRY,EDUCATION,FAREA_ROLE",
        }

        try:
            nkparam = generate_nkparam("login")
            if nkparam:
                headers["nkparam"] = nkparam
        except Exception:
            pass

        vid = generate_vid("nlogin-login")
        if vid:
            headers["vid"] = vid
        else:
            warning("Could not generate vid token. Login may fail.")

        url = f"{BASE_URL}{ENDPOINTS['login']}"
        payload = {"username": uname, "password": passwd}

        info(f"Login headers: vid={'yes' if headers.get('vid') else 'no'}, nkparam={'yes' if headers.get('nkparam') else 'no'}")
        resp = self.session.post(url, json=payload, headers=headers)
        info(f"Login response: {resp.status_code} — {resp.text[:500]}")

        if resp.status_code == 200:
            self._extract_tokens(resp)
            if self._nauk_at:
                success("Login successful!")
                self._save_tokens()
                return True
            error("Login response OK but no auth token found.")
            return False

        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}

        if resp.status_code == 400 and data.get("otp"):
            info("OTP verification required.")
            return self._handle_otp(uname, data)

        error(f"Login failed: {resp.status_code} — {data.get('message', resp.text[:200])}")
        return False

    def _handle_otp(self, username: str, login_response: dict) -> bool:
        info("Sending OTP...")
        url = f"{BASE_URL}{ENDPOINTS['otp_send']}"
        payload = {
            "username": username,
            "flowId": "login",
            "isEmail": "@" in username,
            "isMobile": "@" not in username,
        }
        headers = {"appid": APPID_LOGIN, "systemid": SYSTEMID_LOGIN}
        resp = self.session.post(url, json=payload, headers=headers)
        if resp.status_code != 200:
            error(f"Failed to send OTP: {resp.status_code}")
            return False

        success("OTP sent! Check your email/phone.")
        otp = input("Enter OTP: ").strip()
        if not otp:
            error("No OTP provided.")
            return False

        return self._verify_otp(username, otp)

    def _verify_otp(self, username: str, otp: str) -> bool:
        url = f"{BASE_URL}{ENDPOINTS['otp_verify']}"
        payload = {
            "username": username,
            "token": otp,
            "isEmail": "@" in username,
            "isMobile": "@" not in username,
        }
        headers = {"appid": APPID_LOGIN, "systemid": SYSTEMID_LOGIN}
        resp = self.session.post(url, json=payload, headers=headers)
        if resp.status_code == 200:
            self._extract_tokens(resp)
            if self._nauk_at:
                success("OTP verification successful!")
                self._save_tokens()
                return True
        error(f"OTP verification failed: {resp.status_code}")
        return False

    def from_browser_cookies(self, nauk_at: str, nauk_rt: str = "") -> None:
        self._nauk_at = nauk_at
        self._nauk_rt = nauk_rt
        self._save_tokens()
        success("Session restored from browser cookies.")

    def _sync_session_cookies(self) -> None:
        if self._nauk_at:
            self.session.cookies.set("nauk_at", self._nauk_at, domain=".naukri.com")
        if self._nauk_rt:
            self.session.cookies.set("nauk_rt", self._nauk_rt, domain=".naukri.com")

    def _is_token_expired(self, skew_seconds: int = 120) -> bool:
        if not self._nauk_at or "." not in self._nauk_at:
            return True
        try:
            payload_b64 = self._nauk_at.split(".")[1]
            payload_b64 += "=" * (-len(payload_b64) % 4)
            payload = json.loads(base64.b64decode(payload_b64))
            exp = payload.get("exp")
            if exp is None:
                return False
            return time.time() >= float(exp) - skew_seconds
        except Exception:
            return False

    def restore_session(self) -> bool:
        if self._nauk_at:
            info("Restoring session from stored tokens...")
            if self._is_token_expired():
                warning("Stored nauk_at token is expired or near expiry.")
            else:
                self._sync_session_cookies()
                url = f"{BASE_URL}{ENDPOINTS['profile_dashboard']}"
                headers = {
                    "authorization": f"Bearer {self._nauk_at}",
                    "appid": APPID_LOGIN,
                    "systemid": SYSTEMID_LOGIN,
                }
                try:
                    resp = self.session.get(url, headers=headers)
                    if resp.status_code == 200:
                        success("Session restored successfully.")
                        return True
                    warning(f"Stored token expired (status {resp.status_code}).")
                except Exception as e:
                    warning(f"Session restore failed: {e}")

            if self._nauk_rt:
                info("Attempting token refresh...")
                if self._refresh_token():
                    return True

            self._nauk_at = ""
            self._nauk_rt = ""
        return False

    def refresh_session(self) -> Optional[str]:
        if self._refresh_token():
            return self._nauk_at
        return None

    def _refresh_token(self) -> bool:
        if not self._nauk_rt:
            return False

        refresh_endpoints = [
            "/central-login-services/v1/token/refresh",
            "/central-login-services/v1/refresh",
        ]
        headers = {
            "appid": APPID_LOGIN,
            "systemid": SYSTEMID_LOGIN,
            "clientid": "d3skt0p",
        }
        for endpoint in refresh_endpoints:
            url = f"{BASE_URL}{endpoint}"
            payload = {"refreshToken": self._nauk_rt}
            try:
                resp = self.session.post(url, json=payload, headers=headers)
                if resp.status_code == 200:
                    self._extract_tokens(resp)
                    if self._nauk_at:
                        success("Token refreshed successfully!")
                        self._save_tokens()
                        return True
            except Exception:
                continue
        warning("Token refresh failed.")
        return False

    def _extract_tokens(self, resp) -> None:
        for cookie in self.session.cookies.jar:
            if cookie.name == "nauk_at":
                self._nauk_at = cookie.value
            elif cookie.name == "nauk_rt":
                self._nauk_rt = cookie.value

        if not self._nauk_at:
            try:
                data = resp.json()
                self._nauk_at = data.get("authToken") or data.get("token", "")
            except Exception:
                pass

    def _save_tokens(self) -> None:
        self._sync_session_cookies()
        if self._on_tokens_updated is not None:
            self._on_tokens_updated(self._nauk_at, self._nauk_rt)
            return
        os.environ["NAUK_AT"] = self._nauk_at
        os.environ["NAUK_RT"] = self._nauk_rt
        self._update_env_file()

    def get_authenticated_session(self) -> tuple[Session, dict]:
        if not self.is_authenticated:
            raise RuntimeError("Not authenticated. Call login() first.")
        return self.session, {"authorization": f"Bearer {self._nauk_at}"}

    @property
    def token(self) -> str:
        return self._nauk_at

    def _update_env_file(self) -> None:
        from src.config.settings import ENV_PATH
        lines = []
        if ENV_PATH.exists():
            lines = ENV_PATH.read_text(encoding="utf-8").splitlines()

        updated = {"NAUK_AT": self._nauk_at, "NAUK_RT": self._nauk_rt}
        found_keys = set()
        new_lines = []
        for line in lines:
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and "=" in stripped:
                key = stripped.split("=", 1)[0].strip()
                if key in updated:
                    new_lines.append(f"{key}={updated[key]}")
                    found_keys.add(key)
                    continue
            new_lines.append(line)

        for key, val in updated.items():
            if key not in found_keys:
                new_lines.append(f"{key}={val}")

        ENV_PATH.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
