from pathlib import Path
from typing import Optional

from src.db.repository import DatabaseRepository


class JobTracker(DatabaseRepository):
    """Backwards-compatible tracker facade bound to a specific user_id (default 1)."""

    def __init__(self, db_path: Optional[Path] = None, user_id: int = 1, migrate_legacy: bool = True):
        super().__init__(db_path=db_path, migrate_legacy=migrate_legacy)
        self.user_id = user_id
