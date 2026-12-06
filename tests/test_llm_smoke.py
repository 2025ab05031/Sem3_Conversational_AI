"""Tests for eval/llm_smoke.py without network (conftest blocks the real client)."""
import importlib.util
from dataclasses import replace
from pathlib import Path

SMOKE_PATH = Path(__file__).resolve().parent.parent / "eval" / "llm_smoke.py"


def _load_smoke():
    """Import eval/llm_smoke.py as a module (eval/ is not a package)."""
    spec = importlib.util.spec_from_file_location("llm_smoke", SMOKE_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_skips_cleanly_without_key(monkeypatch, capsys):
    smoke = _load_smoke()
    monkeypatch.setattr(smoke, "SETTINGS", replace(smoke.SETTINGS, nlu_mode="rules", api_key=None))
    assert smoke.main() == 0
    assert "SKIP" in capsys.readouterr().out


def test_run_smoke_reports_source_and_latency():
    smoke = _load_smoke()
    rows = smoke.run_smoke(["Hello", ""], delay_s=0)
    assert rows[0]["source"] == "rules-fallback"    # real client blocked -> fallback
    assert rows[1]["intent"] == "empty" and rows[1]["source"] == "rules"
    assert all(row["latency_ms"] >= 0 for row in rows)


def test_has_ten_sentences():
    assert len(_load_smoke().SENTENCES) == 10
