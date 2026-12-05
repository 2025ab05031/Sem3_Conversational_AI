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


@dataclass(frozen=True)
class Settings:
    nlu_mode: str          # "rules" or "llm"
    api_key: str | None
    llm_model: str
    llm_temperature: float
    db_path: Path
    data_dir: Path
    today: date            # fixed date -> same answers every run
    api_url: str           # where the Streamlit UI finds the FastAPI app


def load_settings() -> Settings:
    mode = os.getenv("NLU_MODE", "rules").strip().lower()
    key = os.getenv("ANTHROPIC_API_KEY")
    if mode == "llm" and (not key or key.startswith("<")):
        mode = "rules"     # no usable key -> app still runs (faculty can run the tag)
    return Settings(
        nlu_mode=mode,
        api_key=key,
        llm_model=os.getenv("LLM_MODEL", "claude-haiku-5-5"),
        llm_temperature=float(os.getenv("LLM_TEMPERATURE", "0")),
        db_path=ROOT / os.getenv("DB_PATH", "state.sqlite"),
        data_dir=ROOT / "data",
        today=date.fromisoformat(os.getenv("TODAY", date.today().isoformat())),
        api_url=os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/"),
    )


SETTINGS = load_settings()
