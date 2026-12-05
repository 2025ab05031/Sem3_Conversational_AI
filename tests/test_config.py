from vaxassist.config import load_settings


def test_defaults_fall_back_to_rules_without_key(monkeypatch):
    monkeypatch.setenv("NLU_MODE", "llm")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "<your-key-here>")
    assert load_settings().nlu_mode == "rules"


def test_today_is_fixed(monkeypatch):
    monkeypatch.setenv("TODAY", "2026-12-03")
    assert load_settings().today.isoformat() == "2026-12-03"
