from vaxassist.config import load_settings


def test_defaults_fall_back_to_rules_without_key(monkeypatch):
    monkeypatch.setenv("NLU_MODE", "llm")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "<your-key-here>")
    assert load_settings().nlu_mode == "rules"


def test_api_url_default_and_trailing_slash(monkeypatch):
    monkeypatch.delenv("API_URL", raising=False)
    assert load_settings().api_url == "http://127.0.0.1:8000"
    monkeypatch.setenv("API_URL", "http://localhost:9000/")
    assert load_settings().api_url == "http://localhost:9000"


def test_today_is_fixed(monkeypatch):
    monkeypatch.setenv("TODAY", "2026-12-03")
    assert load_settings().today.isoformat() == "2026-12-03"
