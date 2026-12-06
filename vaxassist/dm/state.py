"""Dialogue state (what the bot remembers about one conversation) and its SQLite store."""
import json
import sqlite3
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from vaxassist.config import SETTINGS

MAX_HISTORY = 6   # keep only the last 6 turns, enough context without growing forever


@dataclass
class DialogueState:
    """Everything the bot remembers between turns of one session.

    goal is what the user is trying to do (e.g. "check_missing"); pending is a
    yes/no question the bot is waiting on (e.g. "confirm_flag").
    """

    session_id: str
    patient_id: str | None = None
    dob: str | None = None
    verified: bool = False
    goal: str | None = None
    active_vaccine: str | None = None
    pending: str | None = None
    verify_attempts: int = 0
    locked: bool = False
    turn: int = 0
    history: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Return the state as a plain dict, ready for json.dumps."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "DialogueState":
        """Rebuild a state from a dict made by to_dict()."""
        return cls(**data)

    def add_history(self, user_text: str, bot_text: str) -> None:
        """Remember one turn, keeping only the last MAX_HISTORY turns."""
        self.history.append({"user": user_text, "bot": bot_text})
        self.history = self.history[-MAX_HISTORY:]


class SessionStore:
    """Saves and loads DialogueState objects in a SQLite file, one row per session."""

    def __init__(self, db_path: Path | None = None) -> None:
        """Open (or create) the database file and make sure the sessions table exists."""
        self.db_path = Path(db_path) if db_path else SETTINGS.db_path
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS sessions ("
                "session_id TEXT PRIMARY KEY, state_json TEXT, updated_at TEXT)"
            )
            conn.commit()

    def load(self, session_id: str) -> DialogueState:
        """Return the saved state for this session, or a fresh state if there is none."""
        with closing(sqlite3.connect(self.db_path)) as conn:
            row = conn.execute(
                "SELECT state_json FROM sessions WHERE session_id = ?", (session_id,)
            ).fetchone()
        if row is None:
            return DialogueState(session_id=session_id)
        return DialogueState.from_dict(json.loads(row[0]))

    def save(self, state: DialogueState) -> None:
        """Insert or replace this session's row with the current state."""
        # updated_at is audit metadata only; no dialogue logic reads it.
        updated_at = datetime.now().isoformat(timespec="seconds")
        with closing(sqlite3.connect(self.db_path)) as conn:
            conn.execute(
                "INSERT OR REPLACE INTO sessions (session_id, state_json, updated_at) "
                "VALUES (?, ?, ?)",
                (state.session_id, json.dumps(state.to_dict()), updated_at),
            )
            conn.commit()
