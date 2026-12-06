"""Run UC1-UC5 once and write a readable transcript per use case to eval/transcripts/UC<n>.md.

Run from the repo root:
    python eval/make_transcripts.py --mode rules
    python eval/make_transcripts.py --mode llm      # needs GEMINI_API_KEY

Each turn shows the user message, the bot reply, the NLU intent and source,
and the dialogue-manager trace. Uses a temporary DB and tickets file.
"""
import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))   # so "vaxassist" imports when run as a script

from vaxassist.config import SETTINGS  # noqa: E402

from dialogues import USE_CASES, Dialogue, isolated_env, judge, read_tickets, run_dialogue  # noqa: E402

TRANSCRIPT_DIR = ROOT / "eval" / "transcripts"


def git_commit() -> str:
    """Current commit hash, or "unknown" if git is not available."""
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def render_transcript(dialogue: Dialogue, turns: list[dict], mode: str, success: bool) -> str:
    """Markdown for one use case: header (mode, model, dates, outcome) and one block per turn."""
    model = SETTINGS.llm_model if mode == "llm" else "none (rules mode)"
    lines = [
        f"# {dialogue.name} – {dialogue.title}",
        "",
        f"- **Mode:** {mode}",
        f"- **LLM model:** {model}",
        f"- **TODAY (fixed app date):** {SETTINGS.today.isoformat()}",
        f"- **Git commit:** `{git_commit()}`",
        f"- **Goal reached:** {'yes' if success else 'NO'}",
        "",
    ]
    for number, turn in enumerate(turns, start=1):
        lines += [
            f"## Turn {number}",
            f"**User:** {turn['user'] or '(empty)'}",
            "",
            f"**Bot:** {turn['bot']}",
            "",
            f"- intent: `{turn['intent']}` · source: `{turn['source']}`",
            f"- trace: {' → '.join(turn['trace'])}",
            "",
        ]
    return "\n".join(lines)


def make_transcripts(mode: str, out_dir: Path = TRANSCRIPT_DIR, sleep_s: float = 0) -> list[Path]:
    """Run each use case once in `mode` and write UC1.md ... UC5.md; return the written paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    pause = (lambda turn: time.sleep(sleep_s)) if sleep_s else None
    paths = []
    with tempfile.TemporaryDirectory() as tmp, isolated_env(mode, Path(tmp)) as (store, tickets_path):
        for dialogue in USE_CASES:
            turns = run_dialogue(dialogue, f"transcript-{mode}-{dialogue.name}", store, after_turn=pause)
            success, _ = judge(dialogue, turns, read_tickets(tickets_path))
            path = out_dir / f"{dialogue.name}.md"
            path.write_text(render_transcript(dialogue, turns, mode, success), encoding="utf-8")
            paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    """Parse --mode and write the transcripts (llm mode is skipped without a key)."""
    parser = argparse.ArgumentParser(description="Write UC1-UC5 transcripts.")
    parser.add_argument("--mode", choices=["rules", "llm"], default="rules")
    args = parser.parse_args(argv)
    if args.mode == "llm" and not SETTINGS.api_key:
        print("SKIP: set GEMINI_API_KEY in .env to make LLM transcripts.")
        return 0
    sleep_s = 4.0 if args.mode == "llm" else 0     # free-tier rate limits
    for path in make_transcripts(args.mode, sleep_s=sleep_s):
        print(f"Wrote {path.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
