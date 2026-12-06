"""Central configuration. Every module reads settings from here, never from os.environ directly.

Why: one place to see every knob that changes behaviour, which is what the
reproducibility guideline asks us to document.
"""
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

DEFAULT_MODEL = "gemini-3.6-flash"   # overridden by LLM_MODEL in .env

# On a Hugging Face Space the app folder is not the place for runtime files,
# so SQLite and tickets go under /tmp there. Hugging Face sets SPACE_ID.
SPACE_STATE_DIR = Path("/tmp/vaxassist")


@dataclass(frozen=True)
class Settings:
    nlu_mode: str          # "rules" or "llm"
    llm_provider: str      # "gemini" (the only provider we support)
    api_key: str | None    # GEMINI_API_KEY; never print or log it
    llm_model: str
    llm_temperature: float
    llm_timeout_s: float   # hard limit for one LLM call; after it we use the rule parser
    ui_timeout_s: float    # how long the Streamlit UI waits for one /chat reply
    on_space: bool         # True when running on a Hugging Face Space (SPACE_ID is set)
    state_dir: Path        # where runtime files go: repo root locally, /tmp/vaxassist on a Space
    db_path: Path
    data_dir: Path
    today: date            # fixed date -> same answers every run
    api_url: str           # where the Streamlit UI finds the FastAPI app


def _usable_key(key: str | None) -> str | None:
    """Return the key, or None if it is missing, blank or still the "<your-key-here>" placeholder."""
    if key is None:
        return None
    key = key.strip()
    if not key or key.startswith("<"):
        return None
    return key


def _state_dir(on_space: bool) -> Path:
    """Folder for runtime files (SQLite, tickets): the repo root locally, /tmp/vaxassist on a Space."""
    return SPACE_STATE_DIR if on_space else ROOT


def load_settings() -> Settings:
    """Read every setting from the environment (and .env), with safe defaults."""
    mode = os.getenv("NLU_MODE", "rules").strip().lower()
    provider = os.getenv("LLM_PROVIDER", "gemini").strip().lower()
    key = _usable_key(os.getenv("GEMINI_API_KEY"))
    if mode == "llm" and (provider != "gemini" or key is None):
        mode = "rules"     # no usable key -> app still runs (faculty can run the tag)
    on_space = bool(os.getenv("SPACE_ID"))
    state_dir = _state_dir(on_space)
    return Settings(
        nlu_mode=mode,
        llm_provider=provider,
        api_key=key,
        llm_model=os.getenv("LLM_MODEL", DEFAULT_MODEL),
        llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0")),
        llm_timeout_s=float(os.getenv("LLM_TIMEOUT_S", "6")),
        ui_timeout_s=float(os.getenv("UI_TIMEOUT_S", "20")),
        on_space=on_space,
        state_dir=state_dir,
        db_path=state_dir / os.getenv("DB_PATH", "state.sqlite"),
        data_dir=ROOT / "data",
        today=date.fromisoformat(os.getenv("TODAY", date.today().isoformat())),
        api_url=os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/"),
    )


SETTINGS = load_settings()
