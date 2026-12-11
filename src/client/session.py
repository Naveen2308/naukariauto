from curl_cffi.requests import Session

from src.config.constants import DEFAULT_HEADERS


def create_session() -> Session:
    session = Session(impersonate="chrome124", timeout=30)
    session.headers.update(DEFAULT_HEADERS)
    return session
