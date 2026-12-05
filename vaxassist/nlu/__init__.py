"""NLU entry point. The dialogue manager calls only parse()."""
from vaxassist.nlu.rule_parser import parse_rules
from vaxassist.nlu.schema import NLUResult

__all__ = ["NLUResult", "parse"]


def parse(text: str, mode: str) -> NLUResult:
    """Understand one user message.

    mode is "rules" or "llm". For now (Block 3) both use the rule parser;
    the LLM parser is added in Block 4. source always says which parser
    actually produced the result, so here it is "rules".
    """
    result = parse_rules(text)
    result.source = "rules"
    return result
