"""Tests for the Block 9 evaluation helpers. No network: conftest blocks the real LLM client."""
import sys
from pathlib import Path

import pytest

EVAL_DIR = Path(__file__).resolve().parent.parent / "eval"
sys.path.insert(0, str(EVAL_DIR))   # eval/ is a folder of scripts, not a package

import dialogues  # noqa: E402
import eval_data  # noqa: E402
import make_transcripts  # noqa: E402
import metrics  # noqa: E402
import run_eval  # noqa: E402

from vaxassist.nlu.prompts import INTENTS  # noqa: E402


# ------------------------------------------------------------------- metrics

def test_median_odd_even_and_empty():
    assert metrics.median([5, 1, 3]) == 3
    assert metrics.median([4, 1, 3, 2]) == 2.5
    assert metrics.median([]) is None


def test_p95_interpolates_like_numpy():
    assert metrics.p95(list(range(1, 101))) == pytest.approx(95.05)
    assert metrics.p95([7]) == 7
    assert metrics.p95([]) is None
    assert metrics.percentile([10, 20], 50) == 15


def test_accuracy_rate_and_mean():
    assert metrics.accuracy(3, 4) == 0.75
    assert metrics.accuracy(0, 0) is None
    assert metrics.rate([True, False, True, True]) == 0.75
    assert metrics.rate([]) is None
    assert metrics.mean([2, 4]) == 3
    assert metrics.mean([]) is None


def test_hit_at_k():
    assert metrics.hit_at_k([3, 1, 2], 3, 1) is True
    assert metrics.hit_at_k([3, 1, 2], 2, 1) is False
    assert metrics.hit_at_k([3, 1, 2], 2, 3) is True
    assert metrics.hit_at_k([], 2, 3) is False


def test_slot_results_counts_missed_and_extra_slots_as_wrong():
    gold = {"patient_id": "VX-0001", "dob": "2020-01-01"}
    predicted = {"patient_id": "VX-0001", "vaccine": "BCG"}
    assert metrics.slot_results(gold, predicted) == {"patient_id": True, "dob": False, "vaccine": False}
    assert metrics.slot_results({}, {}) == {}


def test_confusion_list_groups_mistakes_and_lists_each_example_once():
    pairs = [("m1", "faq", "unknown"), ("m1", "faq", "unknown"), ("m2", "faq", "unknown"),
             ("m3", "deny", "affirm"), ("m4", "greet", "greet")]
    rows = metrics.confusion_list(pairs)
    assert rows[0] == {"gold": "faq", "predicted": "unknown", "count": 3, "examples": ["m1", "m2"]}
    assert rows[1]["gold"] == "deny" and rows[1]["count"] == 1
    assert len(rows) == 2          # the correct greet pair is not a mistake


# ----------------------------------------------------------------- test sets

def test_normalise_ignores_case_spaces_and_end_punctuation():
    assert eval_data.normalise("  Hello   THERE?! ") == "hello there"


def test_find_duplicates_against_a_file(tmp_path):
    source = tmp_path / "sample.py"
    source.write_text('USED = ["Zebra crossing ahead"]\n', encoding="utf-8")
    texts = ["zebra crossing ahead?", "a fresh line", "A fresh line", "   "]
    assert eval_data.find_duplicates(texts, [source]) == ["zebra crossing ahead?", "A fresh line"]


def test_real_test_sets_are_new_and_cover_every_intent():
    nlu_rows, faq_rows = eval_data.load_nlu_set(), eval_data.load_faq_set()
    eval_data.check_new_sentences(nlu_rows, faq_rows)       # raises if a sentence is reused
    assert len(nlu_rows) == 30
    assert {row["intent"] for row in nlu_rows} == set(INTENTS)
    assert sum(1 for row in faq_rows if row["section"] == "none") == 3
    assert len(faq_rows) == 13


def test_bad_intent_in_test_set_is_rejected(tmp_path):
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"text": "x", "intent": "order_pizza", "slots": {}}\n', encoding="utf-8")
    with pytest.raises(eval_data.TestSetError):
        eval_data.load_nlu_set(bad)


# ----------------------------------------------------------------- dialogues

def test_uc1_runs_isolated_and_reaches_goal(tmp_path):
    uc1 = dialogues.USE_CASES[0]
    with dialogues.isolated_env("rules", tmp_path) as (store, tickets_path):
        turns = dialogues.run_dialogue(uc1, "t-uc1", store)
        success, needed = dialogues.judge(uc1, turns, dialogues.read_tickets(tickets_path))
    assert (success, needed) == (True, 3)
    assert (tmp_path / "state.sqlite").exists()


def test_uc4_ticket_goes_to_temp_file_only(tmp_path):
    uc4 = dialogues.USE_CASES[3]
    with dialogues.isolated_env("rules", tmp_path) as (store, tickets_path):
        turns = dialogues.run_dialogue(uc4, "t-uc4", store)
        tickets = dialogues.read_tickets(tickets_path)
    assert tickets == [{"patient_id": "VX-1024", "items": ["MR-2", "DPT-B1"]}]
    assert dialogues.judge(uc4, turns, tickets) == (True, 4)


def test_isolated_env_restores_the_policy(tmp_path):
    before = (dialogues.policy.SETTINGS, dialogues.policy.create_ticket)
    with dialogues.isolated_env("llm", tmp_path):
        assert dialogues.policy.SETTINGS.nlu_mode == "llm"
    assert (dialogues.policy.SETTINGS, dialogues.policy.create_ticket) == before


# ----------------------------------------------------------------- run_eval

def test_budget_counts_and_stops_after_repeated_429():
    log = run_eval.FallbackLog()
    budget = run_eval.LLMBudget("llm", 0, log)
    budget.after_call("rules")                    # safety turn, no LLM call
    budget.after_call("llm")
    for _ in range(2):
        log.messages.append("LLM parse failed, using rules: ClientError (HTTP 429)")
        budget.after_call("rules-fallback")
    log.messages.append("LLM parse failed, using rules: ClientError (HTTP 429)")
    with pytest.raises(run_eval.RateLimitStop):
        budget.after_call("rules-fallback")
    summary = budget.summary()
    assert summary["llm_calls_attempted"] == 4
    assert summary["llm_calls_completed"] == 1
    assert summary["fallbacks_rate_limited_429"] == 3
    assert summary["safety_turns_without_llm"] == 1
    assert summary["fallback_rate"] == 0.75


def test_budget_does_nothing_in_rules_mode():
    budget = run_eval.LLMBudget("rules", 10, run_eval.FallbackLog())
    budget.after_call("rules")                    # must not sleep 10 s
    assert budget.summary()["llm_calls_attempted"] == 0


def test_parse_args_defaults():
    args = run_eval.parse_args([])
    assert (args.mode, args.repeats, args.sleep) == ("rules", 5, 4.0)


def test_rules_run_writes_report_with_header(tmp_path, monkeypatch):
    from datetime import datetime
    monkeypatch.setattr(run_eval, "REPORT_DIR", tmp_path)
    nlu_rows, faq_rows = eval_data.load_nlu_set(), eval_data.load_faq_set()
    run_at = datetime(2026, 1, 2, 3, 4, 5)
    report = run_eval.run_mode("rules", 1, 0, nlu_rows, faq_rows, run_at)
    json_path, md_path = run_eval.write_report(report, run_at)
    assert json_path.name == "eval_rules_2026-01-02.json"
    assert report["dialogues"]["task_success_rate"] == 1.0
    assert report["header"]["repeats"] == 1
    assert set(report["header"]["packages"]) == set(run_eval.PACKAGES)
    text = md_path.read_text(encoding="utf-8")
    assert "Task success rate" in text and "Hit@1" in text


def test_pct_and_num_format_none():
    assert run_eval.pct(None) == "n/a" and run_eval.pct(0.5) == "50.0%"
    assert run_eval.num(None) == "n/a" and run_eval.num(2.345, 2) == "2.35"


# ------------------------------------------------------------ transcripts

def test_make_transcripts_writes_five_files(tmp_path):
    paths = make_transcripts.make_transcripts("rules", out_dir=tmp_path)
    assert [p.name for p in paths] == ["UC1.md", "UC2.md", "UC3.md", "UC4.md", "UC5.md"]
    text = paths[0].read_text(encoding="utf-8")
    assert "**Mode:** rules" in text and "trace:" in text and "Goal reached:** yes" in text


def test_llm_run_stops_on_429_and_keeps_finished_dialogues(monkeypatch):
    import json
    from datetime import datetime

    from google.genai import errors

    from vaxassist.nlu import llm_parser

    class QuotaModels:
        """Fake client.models: 10 good answers, then HTTP 429 for every call."""
        calls = 0

        def generate_content(self, model, contents, config):
            self.calls += 1
            if self.calls > 10:
                raise errors.ClientError(429, {"error": {"code": 429, "message": "quota",
                                                         "status": "RESOURCE_EXHAUSTED"}})
            return type("Response", (), {"text": json.dumps({"intent": "unknown"})})()

    client = type("Client", (), {"models": QuotaModels()})()
    monkeypatch.setattr(llm_parser, "get_client", lambda: client)
    report = run_eval.run_mode("llm", 2, 0, eval_data.load_nlu_set(), eval_data.load_faq_set(),
                               datetime(2026, 1, 2))
    assert "429" in report["completed"]["stopped_early"]
    assert report["completed"]["dialogue_runs"] > 0          # finished work is kept
    assert report["llm"]["llm_calls_completed"] == 10
    assert report["llm"]["fallbacks_rate_limited_429"] == 3


# ----------------------------------------------------------- make_test_table

def test_test_table_cases_run_and_render(tmp_path):
    import make_test_table
    picked = [c for c in make_test_table.CASES if c.case_id in ("T01", "T10", "T15")]
    results = make_test_table.run_cases(picked, tmp_path)
    assert [r["passed"] for r in results] == [True, True, True]
    text = make_test_table.render(results, "99 passed")
    assert "**Pytest suite:** 99 passed" in text
    assert "| T10 | negative |" in text and "PASS" in text
    assert len(make_test_table.CASES) >= 12


def test_table_cell_escapes_pipes_and_newlines():
    import make_test_table
    assert make_test_table._cell("a|b\nc") == r"a\|b c"
    assert make_test_table._cell("") == "(empty)"
