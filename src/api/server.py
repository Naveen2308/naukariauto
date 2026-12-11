import asyncio
import base64
import logging
import tempfile
from contextlib import asynccontextmanager

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s: %(message)s")
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.agent.autonomous_runner import AutonomousRunner, SensitiveQuestionPending
from src.agent.chat_manager import ChatSessionManager
from src.ai.questionnaire import QuestionnaireHandler
from src.client.job_client import JobClient
from src.client.naukri_auth import NaukriAuth
from src.client.profile_client import ProfileClient
from src.config.settings import (
    ApplyConfig,
    PROJECT_ROOT,
    SchedulerConfig,
    SearchConfig,
    VetoConfig,
    get_gemini_api_key,
    populate_from_naukri_profile,
)
from src.db.repository import DatabaseRepository
from src.scheduler.manager import SchedulerManager

SESSION_COOKIE = "naukri_app_session"


class EventHub:
    """Per-user thread-safe WebSocket broadcast hub."""

    def __init__(self) -> None:
        self.clients: dict[WebSocket, int] = {}
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.recent_events: list[dict] = []

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    async def _broadcast(self, payload: dict) -> None:
        target_uid = payload.get("user_id")
        dead: list[WebSocket] = []
        for ws, uid in list(self.clients.items()):
            if target_uid is not None and uid != target_uid:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.pop(ws, None)

    def emit(self, payload: dict) -> None:
        self.recent_events.append(payload)
        if len(self.recent_events) > 200:
            self.recent_events = self.recent_events[-200:]
        if self.loop and self.clients:
            asyncio.run_coroutine_threadsafe(self._broadcast(payload), self.loop)


hub = EventHub()
repo = DatabaseRepository()
scheduler = SchedulerManager(repo, event_cb=hub.emit)
chat_manager = ChatSessionManager(repo, event_cb=hub.emit)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    hub.bind_loop(asyncio.get_running_loop())
    scheduler.start()
    yield
    scheduler.stop()
    repo.close()


app = FastAPI(title="Naukri Job Automation API", version="2.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# --- Request Schemas ---

class LoginRequest(BaseModel):
    username: str
    password: str


class OtpRequest(BaseModel):
    username: str
    otp: str


class CookieLoginRequest(BaseModel):
    nauk_at: str
    nauk_rt: str = ""
    email: str = ""


class SwitchAccountRequest(BaseModel):
    user_id: int


class ChatMessageRequest(BaseModel):
    message: str


class AgentRunRequest(BaseModel):
    auto_apply: bool = True
    max_applies: Optional[int] = None
    job_age_days: Optional[int] = None
    keywords: Optional[list[str]] = None
    locations: Optional[list[str]] = None


class ProfileRefreshRequest(BaseModel):
    headline_mode: Optional[str] = None
    custom_headline: Optional[str] = None


class ResumeUploadRequest(BaseModel):
    filename: str
    content_base64: str


class AnswerQuestionRequest(BaseModel):
    answer: str
    retry_apply: bool = True


class QaCacheEntry(BaseModel):
    question: str
    answer: str


class SettingsUpdateRequest(BaseModel):
    search: SearchConfig = Field(default_factory=SearchConfig)
    apply: ApplyConfig = Field(default_factory=ApplyConfig)
    veto: VetoConfig = Field(default_factory=VetoConfig)
    scheduler: SchedulerConfig = Field(default_factory=SchedulerConfig)
    expected_ctc_override: str = ""
    willing_to_relocate: bool = True
    gemini_api_key: Optional[str] = None


class GeminiKeyRequest(BaseModel):
    gemini_api_key: str = ""


class GeminiKeyTestRequest(BaseModel):
    gemini_api_key: Optional[str] = None


# --- Session & Auth Helpers ---

def _session_token_from_request(request: Request) -> str:
    return request.cookies.get(SESSION_COOKIE) or request.headers.get("x-session-token", "")


def _resolve_session(request: Request) -> Optional[dict]:
    token = _session_token_from_request(request)
    if not token:
        return None
    return repo.get_session_by_token(token)


def _require_user_id(request: Request) -> int:
    sess = _resolve_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Not signed in. Please connect your Naukri account.")
    return int(sess["user_id"])


def _set_session_cookie(response: Response, app_session_token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=app_session_token,
        httponly=True,
        samesite="lax",
        max_age=60 * 60 * 24 * 30,
        path="/",
    )


def _sync_user_profile(user_id: int, auth: NaukriAuth) -> Optional[dict]:
    session, _ = auth.get_authenticated_session()
    profile_client = ProfileClient(session, auth.token)
    profile = profile_client.fetch_full_profile()
    if profile:
        repo.save_naukri_profile(user_id, profile)
        cfg = populate_from_naukri_profile(repo.load_user_config(user_id), profile)
        repo.save_user_config(user_id, cfg)
        return repo.get_user_profile_data(user_id).model_dump()
    return None


def _get_naukri_auth_for_user(user_id: int) -> NaukriAuth:
    nauk_at, nauk_rt = repo.get_latest_naukri_tokens(user_id)
    auth = NaukriAuth(
        nauk_at=nauk_at,
        nauk_rt=nauk_rt,
        on_tokens_updated=lambda at, rt: repo.update_naukri_tokens(user_id, at, rt),
    )
    if not auth.restore_session():
        raise HTTPException(status_code=401, detail="Naukri session expired or missing. Please reconnect.")
    return auth


def _finalize_web_login(response: Response, auth: NaukriAuth, fallback_email: str = "") -> dict[str, Any]:
    claims = auth.decode_jwt_claims()
    session, _ = auth.get_authenticated_session()
    profile_client = ProfileClient(session, auth.token)
    profile = profile_client.fetch_full_profile()

    email = (
        (profile.email if profile else "")
        or str(claims.get("ud_username", "")).strip()
        or fallback_email.strip()
        or f"user_{claims.get('user_id', 'naukri')}@local"
    )
    display_name = (profile.name if profile else "") or email
    user_id = repo.get_or_create_user(email=email, display_name=display_name, naukri_username=email)

    exp_ts = claims.get("exp")
    app_token = repo.create_app_session(
        user_id=user_id,
        nauk_at=auth.token,
        nauk_rt=auth._nauk_rt,
        nauk_expires_at=int(exp_ts) if exp_ts else None,
    )
    _set_session_cookie(response, app_token)

    if profile:
        repo.save_naukri_profile(user_id, profile)
        cfg = populate_from_naukri_profile(repo.load_user_config(user_id), profile)
        repo.save_user_config(user_id, cfg)

    return {
        "authenticated": True,
        "user_id": user_id,
        "email": email,
        "user_data": repo.get_user_profile_data(user_id).model_dump(),
    }


def _auth_payload_for_session(sess: Optional[dict]) -> dict[str, Any]:
    if not sess:
        return {
            "authenticated": False,
            "user_id": None,
            "has_token": False,
            "expired": True,
            "expires_at": None,
            "username": "",
            "display_name": "",
            "has_gemini_key": bool(get_gemini_api_key()),
            "accounts": repo.list_users(),
        }

    uid = int(sess["user_id"])
    nauk_at, nauk_rt = repo.get_latest_naukri_tokens(uid)
    auth = NaukriAuth(
        nauk_at=nauk_at,
        nauk_rt=nauk_rt,
        on_tokens_updated=lambda at, rt: repo.update_naukri_tokens(uid, at, rt),
    )
    info = auth.token_info()
    has_key = bool(str(sess.get("gemini_api_key") or "").strip() or get_gemini_api_key())
    return {
        "authenticated": info["has_token"] and not info["expired"],
        "user_id": uid,
        "has_token": info["has_token"],
        "expired": info["expired"],
        "expires_at": info["expires_at"],
        "username": sess.get("email") or sess.get("naukri_username") or "",
        "display_name": sess.get("display_name") or sess.get("email") or "",
        "has_gemini_key": has_key,
        "accounts": repo.list_users(),
    }


# --- Auth Endpoints ---

@app.get("/api/auth/status")
def auth_status(request: Request) -> dict[str, Any]:
    return _auth_payload_for_session(_resolve_session(request))


@app.post("/api/auth/restore")
def auth_restore(request: Request, response: Response) -> dict[str, Any]:
    sess = _resolve_session(request)
    if sess:
        uid = int(sess["user_id"])
    else:
        users = repo.list_users()
        if not users:
            raise HTTPException(status_code=401, detail="No stored accounts found.")
        uid = int(users[0]["id"])

    auth = _get_naukri_auth_for_user(uid)
    if not sess:
        claims = auth.decode_jwt_claims()
        exp_ts = claims.get("exp")
        app_token = repo.create_app_session(
            user_id=uid,
            nauk_at=auth.token,
            nauk_rt=auth._nauk_rt,
            nauk_expires_at=int(exp_ts) if exp_ts else None,
        )
        _set_session_cookie(response, app_token)

    user_data = _sync_user_profile(uid, auth)
    return {"authenticated": True, "user_id": uid, "user_data": user_data}


@app.post("/api/auth/switch")
def auth_switch(req: SwitchAccountRequest, response: Response) -> dict[str, Any]:
    user = repo.get_user(req.user_id)
    if not user:
        raise HTTPException(status_code=404, detail="Account not found.")
    nauk_at, nauk_rt = repo.get_latest_naukri_tokens(req.user_id)
    claims = NaukriAuth(nauk_at=nauk_at, nauk_rt=nauk_rt, on_tokens_updated=lambda *_: None).decode_jwt_claims()
    exp_ts = claims.get("exp")
    app_token = repo.create_app_session(
        user_id=req.user_id,
        nauk_at=nauk_at,
        nauk_rt=nauk_rt,
        nauk_expires_at=int(exp_ts) if exp_ts else None,
    )
    _set_session_cookie(response, app_token)
    return {"switched": True, "user_id": req.user_id}


@app.post("/api/auth/login")
def auth_login(req: LoginRequest, response: Response) -> dict[str, Any]:
    auth = NaukriAuth(on_tokens_updated=lambda *_: None)
    res = auth.start_web_login(req.username, req.password)
    if res.get("authenticated"):
        return _finalize_web_login(response, auth, fallback_email=req.username)
    if res.get("otp_required"):
        return res
    raise HTTPException(status_code=400, detail=res.get("error", "Login failed"))


@app.post("/api/auth/verify-otp")
def auth_verify_otp(req: OtpRequest, response: Response) -> dict[str, Any]:
    auth = NaukriAuth(on_tokens_updated=lambda *_: None)
    if not auth._verify_otp(req.username, req.otp):
        raise HTTPException(status_code=400, detail="OTP verification failed.")
    return _finalize_web_login(response, auth, fallback_email=req.username)


@app.post("/api/auth/cookie")
def auth_cookie(req: CookieLoginRequest, response: Response) -> dict[str, Any]:
    token = req.nauk_at.strip()
    if not token:
        raise HTTPException(status_code=400, detail="nauk_at cookie value is required.")
    auth = NaukriAuth(
        nauk_at=token,
        nauk_rt=req.nauk_rt.strip(),
        on_tokens_updated=lambda *_: None,
    )
    if not auth.restore_session():
        raise HTTPException(status_code=401, detail="Provided nauk_at cookie is invalid or expired.")
    return _finalize_web_login(response, auth, fallback_email=req.email)


@app.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> dict[str, Any]:
    sess = _resolve_session(request)
    token = _session_token_from_request(request)
    if sess:
        repo.clear_naukri_tokens(int(sess["user_id"]), app_session_token=token)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return {"authenticated": False}


# --- Dashboard & Autonomous Agent ---

@app.get("/api/dashboard")
def get_dashboard(request: Request) -> dict[str, Any]:
    sess = _resolve_session(request)
    if not sess:
        raise HTTPException(status_code=401, detail="Not signed in.")
    uid = int(sess["user_id"])
    cfg = repo.load_user_config(uid)
    return {
        "auth": _auth_payload_for_session(sess),
        "stats": repo.get_dashboard_stats(user_id=uid),
        "limits": {
            "daily_limit": cfg.apply.daily_limit,
            "score_threshold": cfg.apply.score_threshold,
        },
        "user_data": cfg.user_data.model_dump(),
        "scheduler": scheduler.get_status(user_id=uid),
        "recent_runs": repo.get_agent_runs(limit=10, user_id=uid),
        "recent_applications": repo.get_applied_jobs(limit=10, user_id=uid),
        "pending_questions": repo.get_pending_questions(status="pending", limit=20, user_id=uid),
        "profile_updates": repo.get_profile_updates(limit=5, user_id=uid),
    }


@app.post("/api/agent/run")
def trigger_agent_run(req: AgentRunRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    started = scheduler.trigger_search_and_apply(
        user_id=uid,
        run_type="manual_agent",
        auto_apply=req.auto_apply,
        max_applies=req.max_applies,
        job_age_days=req.job_age_days,
        custom_keywords=req.keywords,
        custom_locations=req.locations,
    )
    if not started:
        raise HTTPException(status_code=409, detail="An agent search & apply run is already in progress.")
    return {"started": True}


@app.get("/api/agent/runs")
def list_agent_runs(request: Request, limit: int = 20) -> dict[str, Any]:
    uid = _require_user_id(request)
    user_events = [ev for ev in hub.recent_events if ev.get("user_id") == uid][-50:]
    return {
        "runs": repo.get_agent_runs(limit=limit, user_id=uid),
        "recent_events": user_events,
        "scheduler": scheduler.get_status(user_id=uid),
    }


@app.get("/api/agent/runs/{run_id}")
def get_agent_run_detail(run_id: str, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    detail = repo.get_agent_run_detail(run_id, user_id=uid)
    if not detail:
        raise HTTPException(status_code=404, detail="Run not found.")
    return {"run": detail}


@app.get("/api/jobs")
def list_jobs(request: Request, limit: int = 100, min_score: float = 0) -> dict[str, Any]:
    uid = _require_user_id(request)
    return {"jobs": repo.get_jobs(limit=limit, min_score=min_score, user_id=uid)}


def _apply_for_user(uid: int, job_id: str) -> dict[str, Any]:
    if repo.has_applied(job_id, user_id=uid):
        return {"success": True, "already_applied": True, "message": "Already applied to this job."}
    auth = _get_naukri_auth_for_user(uid)
    cfg = repo.load_user_config(uid)
    if repo.get_applied_count_today(user_id=uid) >= cfg.apply.daily_limit:
        raise HTTPException(status_code=429, detail=f"Daily apply limit reached ({cfg.apply.daily_limit}).")

    user_row = repo.get_user(uid) or {}
    gemini_key = str(user_row.get("gemini_api_key") or "")

    session, _ = auth.get_authenticated_session()
    job_client = JobClient(session, auth.token, refresh_token_fn=auth.refresh_session)
    res = job_client.apply_to_job(job_id)

    if res.get("needs_questionnaire"):
        questions = res["questionnaire"].get(
            "questions", res["questionnaire"] if isinstance(res["questionnaire"], list) else []
        )
        q_handler = QuestionnaireHandler(cfg, repo=repo, user_id=uid, api_key=gemini_key)

        def _queue(q_text: str, opts: list = None) -> str:
            q_id = repo.add_pending_question("", job_id, job_id, "", q_text, opts or [], user_id=uid)
            hub.emit({"user_id": uid, "kind": "question_needed", "question_id": q_id, "job_id": job_id, "message": q_text})
            raise SensitiveQuestionPending(q_text)

        try:
            answers = q_handler.answer_questions(questions, ask_user_fn=_queue)
            res = job_client.apply_to_job(job_id, answers=answers)
        except SensitiveQuestionPending as exc:
            return {"success": False, "question_needed": True, "message": str(exc)}

    if res.get("auth_error"):
        raise HTTPException(status_code=401, detail=res.get("error", "Authentication expired"))

    if res.get("success"):
        repo.mark_applied(job_id, status="applied", user_id=uid)
        hub.emit({"user_id": uid, "kind": "applied", "job_id": job_id, "message": f"Applied to job {job_id}"})
        return {"success": True}

    err = res.get("error", "Apply failed")
    repo.mark_applied(job_id, status="failed", error_msg=err, user_id=uid)
    return {"success": False, "error": err}


@app.post("/api/jobs/{job_id}/apply")
def apply_single_job(job_id: str, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    return _apply_for_user(uid, job_id)


# --- Pending Questions & Per-User Q&A Cache ---

@app.get("/api/questions")
def list_questions(request: Request, status: Optional[str] = "pending") -> dict[str, Any]:
    uid = _require_user_id(request)
    return {"questions": repo.get_pending_questions(status=status, user_id=uid)}


@app.post("/api/questions/{question_id}/answer")
def answer_question(question_id: int, req: AnswerQuestionRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    ans = req.answer.strip()
    if not ans:
        raise HTTPException(status_code=400, detail="Answer cannot be empty.")

    item = repo.resolve_pending_question(question_id, answer=ans, status="answered", user_id=uid)
    if not item:
        raise HTTPException(status_code=404, detail="Question not found.")

    repo.upsert_qa_cache(item["question_text"], ans, source="user", user_id=uid)

    apply_result = None
    if req.retry_apply and item.get("job_id"):
        try:
            apply_result = _apply_for_user(uid, item["job_id"])
        except HTTPException as exc:
            apply_result = {"success": False, "error": exc.detail}

    return {"question": item, "apply_result": apply_result}


@app.post("/api/questions/{question_id}/skip")
def skip_question(question_id: int, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    item = repo.resolve_pending_question(question_id, answer="", status="skipped", user_id=uid)
    if not item:
        raise HTTPException(status_code=404, detail="Question not found.")
    return {"question": item}


@app.get("/api/qa-cache")
def get_qa_cache(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    cache = repo.get_qa_cache(user_id=uid)
    return {"entries": [{"question": k, "answer": v} for k, v in cache.items()]}


@app.put("/api/qa-cache")
def upsert_qa_cache(entry: QaCacheEntry, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    if not entry.question.strip() or not entry.answer.strip():
        raise HTTPException(status_code=400, detail="Question and answer are required.")
    cache = repo.upsert_qa_cache(entry.question, entry.answer, source="user", user_id=uid)
    return {"entries": [{"question": k, "answer": v} for k, v in cache.items()]}


@app.delete("/api/qa-cache")
def delete_qa_cache(question: str, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    cache = repo.delete_qa_cache(question, user_id=uid)
    return {"entries": [{"question": k, "answer": v} for k, v in cache.items()]}


# --- Activity & History ---

@app.get("/api/applications")
def list_applications(request: Request, limit: int = 200, status: Optional[str] = None) -> dict[str, Any]:
    uid = _require_user_id(request)
    return {"applications": repo.get_applied_jobs(limit=limit, status=status, user_id=uid)}


@app.get("/api/searches")
def list_searches(request: Request, limit: int = 50) -> dict[str, Any]:
    uid = _require_user_id(request)
    return {"searches": repo.get_search_history(limit=limit, user_id=uid)}


# --- Profile & Booster ---

@app.get("/api/profile")
def get_profile(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    return {
        "user_data": repo.get_user_profile_data(uid).model_dump(),
        "profile_updates": repo.get_profile_updates(limit=20, user_id=uid),
    }


@app.post("/api/profile/sync")
def sync_profile(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    auth = _get_naukri_auth_for_user(uid)
    user_data = _sync_user_profile(uid, auth)
    if not user_data:
        raise HTTPException(status_code=502, detail="Could not fetch Naukri profile.")
    return {"user_data": user_data}


@app.post("/api/profile/refresh")
def refresh_profile_now(req: ProfileRefreshRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    runner = AutonomousRunner(repo, user_id=uid, event_cb=hub.emit)
    res = runner.run_profile_refresh(
        source="manual",
        headline_mode=req.headline_mode,
        custom_headline=req.custom_headline,
    )
    if res.get("status") == "auth_required":
        raise HTTPException(status_code=401, detail=res.get("message", "Authentication required."))
    if res.get("status") == "failed":
        raise HTTPException(status_code=400, detail=res.get("message", "Profile refresh failed."))
    return {
        **res,
        "profile_updates": repo.get_profile_updates(limit=20, user_id=uid),
    }


@app.post("/api/profile/resume")
def upload_resume_endpoint(req: ResumeUploadRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    auth = _get_naukri_auth_for_user(uid)
    session, _ = auth.get_authenticated_session()
    profile_client = ProfileClient(session, auth.token)
    suffix = Path(req.filename).suffix or ".pdf"
    tmp_path: Optional[Path] = None
    try:
        raw = base64.b64decode(req.content_base64)
        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
            tmp.write(raw)
            tmp_path = Path(tmp.name)
        ok = profile_client.upload_resume(str(tmp_path))
        if not ok:
            raise HTTPException(status_code=400, detail="Resume upload failed on Naukri.")
        repo.log_profile_update(source="manual", mode="resume_upload", headline=req.filename, status="success", user_id=uid)
        return {"success": True, "filename": req.filename}
    finally:
        if tmp_path:
            tmp_path.unlink(missing_ok=True)


# --- Settings & Schedulers ---

def _gemini_key_status(uid: int) -> dict[str, Any]:
    user_row = repo.get_user(uid) or {}
    personal = str(user_row.get("gemini_api_key") or "").strip()
    server_default = str(get_gemini_api_key() or "").strip()
    preview = (
        f"{personal[:6]}...{personal[-4:]}"
        if len(personal) > 10
        else ("*" * len(personal) if personal else "")
    )
    return {
        "has_gemini_key": bool(personal or server_default),
        "has_personal_gemini_key": bool(personal),
        "has_server_gemini_key": bool(server_default),
        "gemini_key_preview": preview,
    }


@app.get("/api/settings")
def get_settings(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    cfg = repo.load_user_config(uid)
    return {
        "settings": cfg.model_dump(),
        "scheduler": scheduler.get_status(user_id=uid),
        **_gemini_key_status(uid),
    }


@app.put("/api/settings")
def update_settings(req: SettingsUpdateRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    cfg = repo.load_user_config(uid)
    cfg.search = req.search
    cfg.apply = req.apply
    cfg.veto = req.veto
    cfg.scheduler = req.scheduler
    cfg.expected_ctc_override = req.expected_ctc_override
    cfg.willing_to_relocate = req.willing_to_relocate
    repo.save_user_config(uid, cfg)
    if req.gemini_api_key is not None:
        repo.update_user_gemini_key(uid, req.gemini_api_key.strip())
    scheduler.recalculate_schedules(user_id=uid)
    return {
        "settings": repo.load_user_config(uid).model_dump(),
        "scheduler": scheduler.get_status(user_id=uid),
        **_gemini_key_status(uid),
    }


@app.put("/api/settings/gemini-key")
def save_gemini_key(req: GeminiKeyRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    repo.update_user_gemini_key(uid, req.gemini_api_key.strip())
    return _gemini_key_status(uid)


@app.post("/api/settings/gemini-key/test")
def test_gemini_key(req: GeminiKeyTestRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    candidate = (req.gemini_api_key or "").strip()
    if not candidate:
        user_row = repo.get_user(uid) or {}
        candidate = str(user_row.get("gemini_api_key") or "").strip() or str(get_gemini_api_key() or "").strip()
    if not candidate:
        return {"ok": False, "model": "gemini-3.5-flash-lite", "message": "No Gemini API key configured."}
    try:
        from langchain_google_genai import ChatGoogleGenerativeAI

        llm = ChatGoogleGenerativeAI(model="gemini-3.5-flash-lite", google_api_key=candidate)
        resp = llm.invoke("Reply with OK")
        text = resp.content if hasattr(resp, "content") else str(resp)
        return {
            "ok": True,
            "model": "gemini-3.5-flash-lite",
            "message": f"Gemini key verified ({str(text).strip()[:40] or 'OK'}).",
        }
    except Exception as exc:
        return {"ok": False, "model": "gemini-3.5-flash-lite", "message": str(exc)[:240]}


@app.post("/api/schedules/search/run")
def run_search_schedule_now(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    cfg = repo.load_user_config(uid).scheduler.job_search
    started = scheduler.trigger_search_and_apply(
        user_id=uid,
        run_type="manual_agent",
        auto_apply=cfg.auto_apply,
        max_applies=cfg.max_applies_per_run,
        job_age_days=cfg.job_age_days,
    )
    if not started:
        raise HTTPException(status_code=409, detail="Search & apply run already in progress.")
    return {"started": True}


@app.post("/api/schedules/profile/run")
def run_profile_schedule_now(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    cfg = repo.load_user_config(uid).scheduler.profile_update
    started = scheduler.trigger_profile_refresh(
        user_id=uid,
        source="manual",
        headline_mode=cfg.headline_mode,
    )
    if not started:
        raise HTTPException(status_code=409, detail="Profile refresh already in progress.")
    return {"started": True}


# --- Interactive AI Chat ---

@app.get("/api/chat")
def get_chat_state(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    return {
        **chat_manager.get_state(user_id=uid),
        "pending_questions": repo.get_pending_questions(status="pending", limit=20, user_id=uid),
    }


@app.post("/api/chat/message")
def post_chat_message(req: ChatMessageRequest, request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    state = chat_manager.send_user_message(req.message, user_id=uid)
    return {
        **state,
        "pending_questions": repo.get_pending_questions(status="pending", limit=20, user_id=uid),
    }


@app.post("/api/chat/clear")
def clear_chat(request: Request) -> dict[str, Any]:
    uid = _require_user_id(request)
    state = chat_manager.clear(user_id=uid)
    return {
        **state,
        "pending_questions": repo.get_pending_questions(status="pending", limit=20, user_id=uid),
    }


# --- WebSocket Stream (Scoped per User) ---

@app.websocket("/ws/events")
async def ws_events(websocket: WebSocket) -> None:
    token = websocket.cookies.get(SESSION_COOKIE, "")
    sess = repo.get_session_by_token(token)
    if not sess:
        await websocket.close(code=4401)
        return
    uid = int(sess["user_id"])
    await websocket.accept()
    hub.clients[websocket] = uid
    try:
        user_events = [ev for ev in hub.recent_events if ev.get("user_id") == uid][-20:]
        for ev in user_events:
            await websocket.send_json({**ev, "replay": True})
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        hub.clients.pop(websocket, None)
    except Exception:
        hub.clients.pop(websocket, None)


# --- Serve React Build if Present ---

FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        target = FRONTEND_DIST / full_path
        if target.is_file():
            return FileResponse(target)
        return FileResponse(FRONTEND_DIST / "index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("src.api.server:app", host="127.0.0.1", port=8000, reload=False)
