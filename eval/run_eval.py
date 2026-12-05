"""Block 9 evaluation: task success, NLU accuracy, corrections, turns, retrieval, latency, fallbacks.

Run from the repo root:
    python eval/run_eval.py --mode rules --repeats 5
    python eval/run_eval.py --mode llm --repeats 5 --sleep 4     # needs GEMINI_API_KEY
    python eval/run_eval.py --mode both

Writes eval/reports/eval_<mode>_<YYYY-MM-DD>.json and .md (the date is the day
the evaluation was run; the app's own fixed TODAY is logged in the header).
"""
import argparse
import hashlib
import json
import logging
import platform
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # so "vaxassist" imports when run as a script

from vaxassist.config import SETTINGS  # noqa: E402
from vaxassist.nlu import parse  # noqa: E402
from vaxassist.rag import MIN_SCORE, answer, retrieve  # noqa: E402

import metrics  # noqa: E402  (eval/ is on sys.path because this script lives there)
from dialogues import (CORRECTION_DIALOGUES, EXTRA_CORRECTIONS, USE_CASES,  # noqa: E402
                       isolated_env, judge, read_tickets, run_dialogue)
from eval_data import (FAQ_FILE, NLU_FILE, TestSetError, check_new_sentences,  # noqa: E402
                       load_faq_set, load_nlu_set)

REPORT_DIR = ROOT / "eval" / "reports"
PACKAGES = ["google-genai", "fastapi", "streamlit", "rank-bm25"]
STOP_AFTER_429S = 3    # this many rate-limit errors in a row -> stop the LLM run, keep results so far


class RateLimitStop(Exception):
    """Raised to end an LLM run early after repeated 429 (rate-limit) responses."""


# ------------------------------------------------------------- LLM call accounting

class FallbackLog(logging.Handler):
    """Collects the "LLM parse failed" warnings from vaxassist.nlu (they name the HTTP code)."""

    def __init__(self) -> None:
        """Start with an empty list of warning messages."""
        super().__init__(level=logging.WARNING)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        """Keep the text of each warning."""
        self.messages.append(record.getMessage())


class LLMBudget:
    """Counts LLM calls, waits between them, and stops the run on repeated 429s."""

    def __init__(self, mode: str, sleep_s: float, log: FallbackLog) -> None:
        """mode "rules" makes every method a no-op count, because no LLM is called."""
        self.mode = mode
        self.sleep_s = sleep_s
        self.log = log
        self.seen_messages = 0
        self.attempted = 0          # turns where the LLM was called
        self.succeeded = 0          # ... and its answer was used (source "llm")
        self.fallbacks = 0          # ... and the rules were used instead
        self.rate_limited = 0       # ... of those fallbacks, how many were HTTP 429
        self.no_llm_needed = 0      # safety intents answered by rules without calling the LLM
        self.consecutive_429 = 0

    def after_call(self, source: str) -> None:
        """Record one NLU call by its source, sleep if the LLM was called, stop on repeated 429s."""
        new_messages = self.log.messages[self.seen_messages:]
        self.seen_messages = len(self.log.messages)
        if self.mode != "llm":
            return
        if source not in ("llm", "rules-fallback"):
            self.no_llm_needed += 1
            return
        self.attempted += 1
        if source == "llm":
            self.succeeded += 1
            self.consecutive_429 = 0
        else:
            self.fallbacks += 1
            if any("HTTP 429" in message for message in new_messages):
                self.rate_limited += 1
                self.consecutive_429 += 1
            else:
                self.consecutive_429 = 0
        if self.consecutive_429 >= STOP_AFTER_429S:
            raise RateLimitStop(f"stopped after {STOP_AFTER_429S} rate-limit (HTTP 429) errors in a row")
        time.sleep(self.sleep_s)

    def summary(self) -> dict:
        """Counts for the report."""
        return {
            "llm_calls_attempted": self.attempted,
            "llm_calls_completed": self.succeeded,
            "fallbacks": self.fallbacks,
            "fallbacks_rate_limited_429": self.rate_limited,
            "safety_turns_without_llm": self.no_llm_needed,
            "fallback_rate": metrics.accuracy(self.fallbacks, self.attempted),
        }


# ------------------------------------------------------------------ evaluation parts

def run_dialogues_once(mode: str, repeat: int, budget: LLMBudget, results: list[dict]) -> None:
    """Run UC1-UC5 and the extra correction dialogues once, on a fresh temp DB and tickets file.

    Each finished dialogue is appended to results straight away, so if the run is
    stopped by rate limits the dialogues already finished are kept.
    """
    with tempfile.TemporaryDirectory() as tmp, isolated_env(mode, Path(tmp)) as (store, tickets_path):
        for dialogue in USE_CASES + EXTRA_CORRECTIONS:
            session_id = f"eval-{mode}-r{repeat}-{dialogue.name}"
            turns = run_dialogue(dialogue, session_id, store,
                                 after_turn=lambda turn: budget.after_call(turn["source"]))
            success, needed = judge(dialogue, turns, read_tickets(tickets_path))
            results.append({"repeat": repeat, "name": dialogue.name, "success": success,
                            "turns_to_completion": needed, "scripted_turns": len(dialogue.messages),
                            "latencies_ms": [round(t["latency_ms"], 2) for t in turns],
                            "sources": [t["source"] for t in turns]})


def run_nlu_once(mode: str, repeat: int, rows: list[dict], budget: LLMBudget,
                 predictions: list[dict]) -> None:
    """Parse every labelled message once, appending gold and predicted intent/slots to predictions."""
    for row in rows:
        result = parse(row["text"], mode)
        predictions.append({"repeat": repeat, "text": row["text"], "style": row.get("style", ""),
                            "gold_intent": row["intent"], "predicted_intent": result.intent,
                            "gold_slots": row["slots"], "predicted_slots": result.slots,
                            "source": result.source})
        budget.after_call(result.source)


def evaluate_retrieval(rows: list[dict]) -> dict:
    """Hit@1 and Hit@3 on guide questions, and correct "not found" on off-topic questions."""
    details = []
    for row in rows:
        hits = retrieve(row["question"], k=3)
        # A section with score 0 shares no word with the question; its place in the
        # list is just file order, so it must not count as "retrieved" for Hit@k.
        ranked = [hit.section.number for hit in hits if hit.score > 0]
        citation = answer(row["question"], hits).citation
        gold = row["section"]
        entry = {"question": row["question"], "gold": gold, "ranked": ranked,
                 "top_score": round(hits[0].score, 2), "answered": citation is not None}
        if gold == "none":
            entry["correct_not_found"] = citation is None
        else:
            entry["hit1"] = metrics.hit_at_k(ranked, gold, 1)
            entry["hit3"] = metrics.hit_at_k(ranked, gold, 3)
            entry["answered_correctly"] = citation is not None and ranked[0] == gold
        details.append(entry)
    on_topic = [d for d in details if d["gold"] != "none"]
    off_topic = [d for d in details if d["gold"] == "none"]
    return {
        "hit_at_1": metrics.rate([d["hit1"] for d in on_topic]),
        "hit_at_3": metrics.rate([d["hit3"] for d in on_topic]),
        "answered_correctly": metrics.rate([d["answered_correctly"] for d in on_topic]),
        "correct_not_found": metrics.rate([d["correct_not_found"] for d in off_topic]),
        "on_topic_count": len(on_topic),
        "off_topic_count": len(off_topic),
        "details": details,
    }


def summarise_nlu(predictions: list[dict]) -> dict:
    """Intent accuracy, slot accuracy (overall and per slot), accuracy by style, confusion list."""
    correct_intents = sum(1 for p in predictions if p["gold_intent"] == p["predicted_intent"])
    slot_hits = {name: [] for name in metrics.SLOT_NAMES}
    for p in predictions:
        for name, ok in metrics.slot_results(p["gold_slots"], p["predicted_slots"]).items():
            slot_hits[name].append(ok)
    all_slot_flags = [flag for flags in slot_hits.values() for flag in flags]
    styles = sorted({p["style"] for p in predictions})
    by_style = {style: metrics.rate([p["gold_intent"] == p["predicted_intent"]
                                     for p in predictions if p["style"] == style])
                for style in styles}
    pairs = [(p["text"], p["gold_intent"], p["predicted_intent"]) for p in predictions]
    return {
        "messages_scored": len(predictions),
        "intent_accuracy": metrics.accuracy(correct_intents, len(predictions)),
        "slot_accuracy": metrics.rate(all_slot_flags),
        "slot_decisions": len(all_slot_flags),
        "slot_accuracy_by_slot": {name: metrics.rate(flags) for name, flags in slot_hits.items()},
        "intent_accuracy_by_style": by_style,
        "confusions": metrics.confusion_list(pairs),
    }


def summarise_dialogues(runs: list[dict]) -> dict:
    """Task success, correction success, turns to completion and per-turn latency."""
    per_uc = {}
    for dialogue in USE_CASES:
        uc_runs = [r for r in runs if r["name"] == dialogue.name]
        turns = [r["turns_to_completion"] for r in uc_runs if r["success"]]
        per_uc[dialogue.name] = {
            "title": dialogue.title,
            "runs": len(uc_runs),
            "success_rate": metrics.rate([r["success"] for r in uc_runs]),
            "avg_turns_to_completion": metrics.mean(turns),
            "scripted_turns": len(dialogue.messages),
        }
    uc_names = {d.name for d in USE_CASES}
    correction_names = {d.name for d in CORRECTION_DIALOGUES}
    latencies = [ms for r in runs for ms in r["latencies_ms"]]
    return {
        "task_success_rate": metrics.rate([r["success"] for r in runs if r["name"] in uc_names]),
        "per_use_case": per_uc,
        "correction_success_rate": metrics.rate([r["success"] for r in runs
                                                 if r["name"] in correction_names]),
        "per_correction": {
            d.name: {"title": d.title,
                     "success_rate": metrics.rate([r["success"] for r in runs if r["name"] == d.name])}
            for d in CORRECTION_DIALOGUES
        },
        "latency_ms": {"turns": len(latencies), "median": metrics.median(latencies),
                       "p95": metrics.p95(latencies)},
    }


# ------------------------------------------------------------------------ header

def _git(*args: str) -> str:
    """Run a git command in the repo and return its output ("unknown" if git fails)."""
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _file_info(path: Path) -> dict:
    """Name, number of items (non-blank lines), size in bytes and a short sha256 of a test-set file."""
    data = path.read_bytes()
    items = sum(1 for line in data.decode("utf-8").splitlines() if line.strip())
    return {"file": path.relative_to(ROOT).as_posix(), "items": items, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()[:12]}


def build_header(mode: str, repeats: int, sleep_s: float, run_at: datetime) -> dict:
    """Everything needed to reproduce the run: code version, library versions, settings, data files."""
    versions = {}
    for package in PACKAGES:
        try:
            versions[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            versions[package] = "not installed"
    return {
        "mode": mode,
        "run_at": run_at.isoformat(timespec="seconds"),
        "git_commit": _git("rev-parse", "HEAD"),
        "git_dirty": _git("status", "--porcelain") not in ("", "unknown"),
        "python": platform.python_version(),
        "packages": versions,
        "llm_provider": SETTINGS.llm_provider,
        "llm_model": SETTINGS.llm_model,
        "llm_used": mode == "llm",
        "temperature": SETTINGS.llm_temperature,
        "llm_timeout_s": SETTINGS.llm_timeout_s,
        "today": SETTINGS.today.isoformat(),
        "min_score": MIN_SCORE,
        "repeats": repeats,
        "sleep_s": sleep_s,
        "test_sets": [_file_info(NLU_FILE), _file_info(FAQ_FILE)],
    }


# ---------------------------------------------------------------------- one mode

def run_mode(mode: str, repeats: int, sleep_s: float, nlu_rows: list[dict],
             faq_rows: list[dict], run_at: datetime) -> dict:
    """Run every metric for one NLU mode and return the full report dict."""
    log = FallbackLog()
    nlu_logger = logging.getLogger("vaxassist.nlu")
    nlu_logger.addHandler(log)
    budget = LLMBudget(mode, sleep_s if mode == "llm" else 0, log)
    dialogue_runs, predictions = [], []
    stopped_early = None
    try:
        for repeat in range(1, repeats + 1):
            print(f"[{mode}] repeat {repeat}/{repeats}", flush=True)
            run_dialogues_once(mode, repeat, budget, dialogue_runs)
            run_nlu_once(mode, repeat, nlu_rows, budget, predictions)
    except RateLimitStop as exc:
        stopped_early = str(exc)
        print(f"[{mode}] {stopped_early}; keeping the results completed so far", flush=True)
    finally:
        nlu_logger.removeHandler(log)

    return {
        "header": build_header(mode, repeats, sleep_s, run_at),
        "completed": {"stopped_early": stopped_early,
                      "dialogue_runs": len(dialogue_runs),
                      "nlu_predictions": len(predictions)},
        "dialogues": summarise_dialogues(dialogue_runs),
        "nlu": summarise_nlu(predictions),
        "retrieval": evaluate_retrieval(faq_rows),
        "llm": budget.summary() if mode == "llm" else None,
        "raw": {"dialogue_runs": dialogue_runs, "nlu_predictions": predictions},
    }


# -------------------------------------------------------------------- reporting

def pct(value: float | None) -> str:
    """Format a 0-1 rate as a percentage, or "n/a"."""
    return "n/a" if value is None else f"{value * 100:.1f}%"


def num(value: float | None, digits: int = 1) -> str:
    """Format a number, or "n/a"."""
    return "n/a" if value is None else f"{value:.{digits}f}"


def render_markdown(report: dict) -> str:
    """Turn the report dict into a readable Markdown page."""
    h, d, n, r, llm = (report["header"], report["dialogues"], report["nlu"],
                       report["retrieval"], report["llm"])
    model = h["llm_model"] if h["llm_used"] else f"{h['llm_model']} (not used in rules mode)"
    lines = [
        f"# VaxAssist evaluation – {h['mode']} mode",
        "",
        "## Run",
        "| Item | Value |",
        "|---|---|",
        f"| Run at | {h['run_at']} |",
        f"| Git commit | `{h['git_commit']}`{' (uncommitted changes present)' if h['git_dirty'] else ''} |",
        f"| Python | {h['python']} |",
        "| Packages | " + ", ".join(f"{k} {v}" for k, v in h["packages"].items()) + " |",
        f"| LLM | {h['llm_provider']} / {model}, temperature {h['temperature']}, timeout {h['llm_timeout_s']:g} s |",
        f"| TODAY (fixed app date) | {h['today']} |",
        f"| MIN_SCORE (retrieval) | {h['min_score']} |",
        f"| Repeats / sleep | {h['repeats']} / {h['sleep_s']:g} s |",
    ]
    for ts in h["test_sets"]:
        lines.append(f"| Test set | `{ts['file']}`: {ts['items']} items, {ts['bytes']} bytes, sha256 {ts['sha256']} |")
    if report["completed"]["stopped_early"]:
        lines += ["", f"**Run stopped early:** {report['completed']['stopped_early']}. "
                      f"Completed: {report['completed']['dialogue_runs']} dialogue runs, "
                      f"{report['completed']['nlu_predictions']} NLU predictions."]

    lines += [
        "", "## Summary",
        "| Metric | Value |",
        "|---|---|",
        f"| (a) Task success rate, UC1-UC5 | {pct(d['task_success_rate'])} |",
        f"| (b) Intent accuracy ({n['messages_scored']} predictions = {h['test_sets'][0]['items']} messages × repeats) | {pct(n['intent_accuracy'])} |",
        f"| (b) Slot accuracy, exact match ({n['slot_decisions']} slot decisions) | {pct(n['slot_accuracy'])} |",
        f"| (c) Correction success rate (UC3 + 3 extra) | {pct(d['correction_success_rate'])} |",
        f"| (e) Retrieval Hit@1 ({r['on_topic_count']} guide questions) | {pct(r['hit_at_1'])} |",
        f"| (e) Retrieval Hit@3 | {pct(r['hit_at_3'])} |",
        f"| (e) Answered with the right citation (top-1 right and score ≥ MIN_SCORE) | {pct(r['answered_correctly'])} |",
        f"| (e) Correct \"not found\" ({r['off_topic_count']} off-topic questions) | {pct(r['correct_not_found'])} |",
        f"| (f) Latency per turn, median / p95 ({d['latency_ms']['turns']} turns) | "
        f"{num(d['latency_ms']['median'])} ms / {num(d['latency_ms']['p95'])} ms |",
        f"| (g) LLM fallback rate | {pct(llm['fallback_rate']) if llm else 'n/a (rules mode, no LLM calls)'} |",
        "",
        "## (a, d) Use cases",
        "| Use case | Runs | Success | Avg user turns to completion | Scripted turns |",
        "|---|---|---|---|---|",
    ]
    for name, uc in d["per_use_case"].items():
        lines.append(f"| {name} {uc['title']} | {uc['runs']} | {pct(uc['success_rate'])} | "
                     f"{num(uc['avg_turns_to_completion'])} | {uc['scripted_turns']} |")
    lines += ["", "## (c) Corrections", "| Dialogue | Success |", "|---|---|"]
    for name, c in d["per_correction"].items():
        lines.append(f"| {name} {c['title']} | {pct(c['success_rate'])} |")

    lines += ["", "## (b) NLU detail",
              "| Slot | Accuracy |", "|---|---|"]
    for name, value in n["slot_accuracy_by_slot"].items():
        lines.append(f"| {name} | {pct(value)} |")
    lines += ["", "| Message style | Intent accuracy |", "|---|---|"]
    for style, value in n["intent_accuracy_by_style"].items():
        lines.append(f"| {style} | {pct(value)} |")
    lines += ["", "Intent mistakes (count is over all repeats):", "",
              "| Gold | Predicted | Count | Examples |", "|---|---|---|---|"]
    if not n["confusions"]:
        lines.append("| – | – | 0 | no mistakes |")
    for row in n["confusions"]:
        examples = "; ".join(f"\"{text.strip() or '(blank)'}\"" for text in row["examples"])
        lines.append(f"| {row['gold']} | {row['predicted']} | {row['count']} | {examples} |")

    lines += ["", "## (e) Retrieval detail",
              "| Question | Gold § | Top-3 § | Top score | Result |", "|---|---|---|---|---|"]
    for q in r["details"]:
        if q["gold"] == "none":
            result = "correct not found" if q["correct_not_found"] else "WRONG: answered"
        elif not q["ranked"]:
            result = "WRONG: nothing retrieved (no word in common with any section)"
        elif q["answered_correctly"]:
            result = "correct"
        elif q["hit1"]:
            result = "right section but below MIN_SCORE"
        else:
            result = "WRONG section first" + (" (gold in top 3)" if q["hit3"] else "")
        lines.append(f"| {q['question']} | {q['gold']} | {q['ranked']} | {q['top_score']} | {result} |")

    if llm:
        lines += ["", "## (g) LLM calls",
                  "| Count | Value |", "|---|---|",
                  f"| LLM calls attempted | {llm['llm_calls_attempted']} |",
                  f"| Completed (LLM answer used) | {llm['llm_calls_completed']} |",
                  f"| Fell back to rules | {llm['fallbacks']} (of which HTTP 429: {llm['fallbacks_rate_limited_429']}) |",
                  f"| Safety turns answered without the LLM | {llm['safety_turns_without_llm']} |"]
    return "\n".join(lines) + "\n"


def write_report(report: dict, run_at: datetime) -> tuple[Path, Path]:
    """Save the report as eval/reports/eval_<mode>_<date>.json and .md; return both paths."""
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stem = f"eval_{report['header']['mode']}_{run_at.date().isoformat()}"
    json_path = REPORT_DIR / f"{stem}.json"
    md_path = REPORT_DIR / f"{stem}.md"
    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report), encoding="utf-8")
    return json_path, md_path


# -------------------------------------------------------------------------- main

def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Command-line flags: --mode, --repeats, --sleep."""
    parser = argparse.ArgumentParser(description="Evaluate VaxAssist (Block 9).")
    parser.add_argument("--mode", choices=["rules", "llm", "both"], default="rules")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--sleep", type=float, default=4.0,
                        help="seconds to wait after each LLM call (free-tier rate limits)")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    """Check the test sets, run the chosen mode(s) and write the reports."""
    args = parse_args(argv)
    try:
        nlu_rows, faq_rows = load_nlu_set(), load_faq_set()
        check_new_sentences(nlu_rows, faq_rows)
    except TestSetError as exc:
        print(f"ERROR: {exc}")
        return 2

    modes = ["rules", "llm"] if args.mode == "both" else [args.mode]
    for mode in modes:
        if mode == "llm" and (SETTINGS.llm_provider != "gemini" or not SETTINGS.api_key):
            print("SKIP llm: set GEMINI_API_KEY (and LLM_PROVIDER=gemini) in .env to evaluate the LLM.")
            continue
        run_at = datetime.now().astimezone()   # wall-clock time of the run, only for the report name
        report = run_mode(mode, args.repeats, args.sleep, nlu_rows, faq_rows, run_at)
        json_path, md_path = write_report(report, run_at)
        print(f"Wrote {json_path.relative_to(ROOT)} and {md_path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
