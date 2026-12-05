"""NLU entry point. The dialogue manager calls only parse()."""
import logging

from vaxassist.nlu import llm_parser
from vaxassist.nlu.rule_parser import parse_rules
from vaxassist.nlu.schema import NLUResult

__all__ = ["NLUResult", "parse"]

log = logging.getLogger(__name__)

# The rule parser alone decides these. They are never sent to the LLM, so a
# prompt-injection message cannot talk the LLM out of being labelled "injection".
SAFETY_INTENTS = {"empty", "injection", "out_of_scope"}


def _fallback_reason(exc: Exception) -> str:
    """Short, key-free description of why the LLM call failed (for the log only)."""
    code = getattr(exc, "code", None)      # google.genai errors carry the HTTP code, e.g. 429
    if code is not None:
        return f"{type(exc).__name__} (HTTP {code})"
    return type(exc).__name__


def parse(text: str, mode: str) -> NLUResult:
    """Understand one user message.

    1. Always run the rule parser first.
    2. Return it directly if mode is "rules" or the message is empty / injection / out_of_scope.
    3. Otherwise ask the LLM. On ANY failure (error, 429, timeout, invalid output)
       return the rule result with source "rules-fallback".

    source tells the trace which parser produced the result: "rules", "llm" or "rules-fallback".
    """
    rules_result = parse_rules(text)
    rules_result.source = "rules"
    if mode != "llm" or rules_result.intent in SAFETY_INTENTS:
        return rules_result

    try:
        llm_result = llm_parser.parse_llm(text)
    except Exception as exc:               # noqa: BLE001 - any failure means "use rules"
        log.warning("LLM parse failed, using rules: %s", _fallback_reason(exc))
        rules_result.source = "rules-fallback"
        return rules_result

    # invalid_id is a pure pattern check ("VX-12"), so keep the rule parser's answer.
    llm_result.invalid_id = rules_result.invalid_id and "patient_id" not in llm_result.slots
    return llm_result
