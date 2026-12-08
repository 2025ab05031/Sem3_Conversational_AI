"""The NLU output shape shared by the rule parser and (later) the LLM parser."""
from dataclasses import dataclass, field

# Natural Language Understanding
# figures out what a user actually means and wants from messy human text or speech

@dataclass
class NLUResult:
    """What the NLU understood from one user message.

    intent:     one of the intents listed in CLAUDE.md (e.g. "lookup_record").
    slots:      extracted values, e.g. {"patient_id": "VX-1024", "dob": "2023-03-14", "vaccine": "MR"}.
    invalid_id: True if the user typed something ID-like that is not valid (e.g. "VX-12").
    source:     which parser produced this result: "rules" or "llm".
    """

    intent: str
    slots: dict = field(default_factory=dict)
    invalid_id: bool = False
    source: str = "rules"
