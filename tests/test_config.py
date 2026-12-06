from vaxassist.config import ROOT, SPACE_STATE_DIR, load_settings


def test_placeholder_key_falls_back_to_rules(monkeypatch):
    monkeypatch.setenv("NLU_MODE", "llm")
    monkeypatch.setenv("GEMINI_API_KEY", "<your-key-here>")
    assert load_settings().nlu_mode == "rules"


def test_missing_key_falls_back_to_rules(monkeypatch):
    monkeypatch.setenv("NLU_MODE", "llm")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = load_settings()
    assert settings.nlu_mode == "rules"
    assert settings.api_key is None


def test_llm_mode_kept_with_key(monkeypatch):
    monkeypatch.setenv("NLU_MODE", "llm")
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    monkeypatch.setenv("LLM_TIMEOUT_S", "6")
    settings = load_settings()
    assert settings.nlu_mode == "llm"
    assert settings.llm_provider == "gemini"
    assert settings.llm_timeout_s == 6.0


def test_unknown_provider_falls_back_to_rules(monkeypatch):
    monkeypatch.setenv("NLU_MODE", "llm")
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-key")
    assert load_settings().nlu_mode == "rules"


def test_api_url_default_and_trailing_slash(monkeypatch):
    monkeypatch.delenv("API_URL", raising=False)
    assert load_settings().api_url == "http://127.0.0.1:8000"
    monkeypatch.setenv("API_URL", "http://localhost:9000/")
    assert load_settings().api_url == "http://localhost:9000"


def test_today_is_fixed(monkeypatch):
    monkeypatch.setenv("TODAY", "2026-12-03")
    assert load_settings().today.isoformat() == "2026-12-03"


def test_timeout_defaults_leave_room_for_fallback(monkeypatch):
    monkeypatch.delenv("LLM_TIMEOUT_S", raising=False)
    monkeypatch.delenv("UI_TIMEOUT_S", raising=False)
    settings = load_settings()
    assert settings.llm_timeout_s == 6.0
    assert settings.ui_timeout_s == 20.0
    assert settings.ui_timeout_s > settings.llm_timeout_s


def test_local_run_keeps_state_in_repo(monkeypatch):
    monkeypatch.delenv("SPACE_ID", raising=False)
    monkeypatch.setenv("DB_PATH", "state.sqlite")
    settings = load_settings()
    assert settings.on_space is False
    assert settings.state_dir == ROOT
    assert settings.db_path == ROOT / "state.sqlite"


def test_space_puts_state_under_tmp(monkeypatch):
    monkeypatch.setenv("SPACE_ID", "someone/some-space")
    monkeypatch.setenv("DB_PATH", "state.sqlite")
    settings = load_settings()
    assert settings.on_space is True
    assert settings.state_dir == SPACE_STATE_DIR
    assert settings.db_path == SPACE_STATE_DIR / "state.sqlite"
