"""Load the evaluation test sets and check they are really new (not reused from tests or tuning).

A test set is only a fair test if the parser was never tuned on it. So before
any evaluation we collect every string literal from tests/*.py, eval/llm_smoke.py
and the few-shot prompt (vaxassist/nlu/prompts.py) and stop with an error if a
test-set sentence matches one of them.
"""
import ast
import json
import re
from pathlib import Path

from vaxassist.nlu.prompts import INTENTS
from vaxassist.rag.index import load_sections

ROOT = Path(__file__).resolve().parent.parent
TESTSET_DIR = ROOT / "eval" / "testsets"
NLU_FILE = TESTSET_DIR / "nlu_labelled.jsonl"
FAQ_FILE = TESTSET_DIR / "faq_questions.jsonl"
SLOT_NAMES = {"patient_id", "dob", "vaccine"}


class TestSetError(ValueError):
    """A test set is malformed or reuses a sentence from tests/tuning."""

    __test__ = False   # tell pytest this is not a test class despite the name


def normalise(text: str) -> str:
    """Lower-case, collapse spaces and drop end punctuation, so tiny differences still match."""
    text = re.sub(r"\s+", " ", text.lower()).strip()
    return text.rstrip(" ?!.")


def read_jsonl(path: Path) -> list[dict]:
    """Read one JSON object per non-blank line."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for number, line in enumerate(f, start=1):
            if not line.strip():
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise TestSetError(f"{path.name} line {number}: not valid JSON") from exc
    return rows


def load_nlu_set(path: Path = NLU_FILE) -> list[dict]:
    """Load the labelled NLU messages and check intents and slot names are valid."""
    rows = read_jsonl(path)
    for row in rows:
        if row.get("intent") not in INTENTS:
            raise TestSetError(f"{path.name}: unknown intent {row.get('intent')!r}")
        unknown_slots = set(row.get("slots", {})) - SLOT_NAMES
        if unknown_slots:
            raise TestSetError(f"{path.name}: unknown slot names {sorted(unknown_slots)}")
    return rows


def load_faq_set(path: Path = FAQ_FILE) -> list[dict]:
    """Load the FAQ questions; gold section must be an existing section number or "none"."""
    rows = read_jsonl(path)
    numbers = {section.number for section in load_sections()}
    for row in rows:
        gold = row.get("section")
        if gold != "none" and gold not in numbers:
            raise TestSetError(f"{path.name}: section {gold!r} is not in the guide")
    return rows


def string_literals(path: Path) -> set[str]:
    """Every string constant written in a Python file (found with the ast module, not regex)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)}


def reference_files(root: Path = ROOT) -> list[Path]:
    """Files whose sentences the test sets must not reuse: tests, the smoke test, the few-shot prompt."""
    files = sorted((root / "tests").glob("*.py"))
    files.append(root / "eval" / "llm_smoke.py")
    files.append(root / "vaxassist" / "nlu" / "prompts.py")
    return files


def find_duplicates(texts: list[str], files: list[Path]) -> list[str]:
    """Return test-set texts that also appear in the given files, or twice in the test sets.

    Empty or whitespace-only texts are skipped: "empty input" is a case, not a sentence.
    """
    used = set()
    for path in files:
        used |= {normalise(s) for s in string_literals(path)}
    duplicates = []
    seen = set()
    for text in texts:
        key = normalise(text)
        if not key:
            continue
        if key in used or key in seen:
            duplicates.append(text)
        seen.add(key)
    return duplicates


def check_new_sentences(nlu_rows: list[dict], faq_rows: list[dict]) -> None:
    """Raise TestSetError if any test-set sentence was already used in tests or tuning."""
    texts = [row["text"] for row in nlu_rows] + [row["question"] for row in faq_rows]
    duplicates = find_duplicates(texts, reference_files())
    if duplicates:
        raise TestSetError(f"Test-set sentences reused from tests/tuning: {duplicates}")
