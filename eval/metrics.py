"""Pure metric helpers for the evaluation. No I/O, no network, so they are easy to unit-test."""
import math

SLOT_NAMES = ("patient_id", "dob", "vaccine")


def accuracy(correct: int, total: int) -> float | None:
    """Return correct / total, or None when there is nothing to count (total == 0)."""
    if total == 0:
        return None
    return correct / total


def median(values: list[float]) -> float | None:
    """Middle value of the sorted list (mean of the two middle values for an even count)."""
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def percentile(values: list[float], pct: float) -> float | None:
    """pct-th percentile with linear interpolation between neighbours (same as numpy's default).

    Example: p95 of 1..100 is 95.05.
    """
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * pct / 100
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    weight = position - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * weight


def p95(values: list[float]) -> float | None:
    """95th percentile: 95% of values are at or below this."""
    return percentile(values, 95)


def hit_at_k(ranked: list[int], gold: int, k: int) -> bool:
    """True if the gold section number is among the first k ranked section numbers."""
    return gold in ranked[:k]


def slot_results(gold: dict, predicted: dict) -> dict[str, bool]:
    """Return {slot name: correct?} for one message, for the slots that count.

    A slot counts when it is in the gold OR the prediction; it is correct only if
    both have exactly the same value. A slot in neither is not counted, so a
    message without slots adds nothing. A missed slot and an extra slot both count
    as wrong.
    """
    results = {}
    for name in SLOT_NAMES:
        if name not in gold and name not in predicted:
            continue
        results[name] = gold.get(name) == predicted.get(name)
    return results


def confusion_list(pairs: list[tuple[str, str, str]]) -> list[dict]:
    """Group intent mistakes as "gold -> predicted" with a count and the example texts.

    pairs: (text, gold_intent, predicted_intent). Correct pairs are ignored.
    count is every mistake (so over 5 repeats one sentence can count 5 times);
    examples lists each sentence once. Sorted by count (most frequent mistake first), then by name.
    """
    groups: dict[tuple[str, str], list[str]] = {}
    for text, gold, predicted in pairs:
        if gold != predicted:
            groups.setdefault((gold, predicted), []).append(text)
    rows = [
        {"gold": gold, "predicted": predicted, "count": len(texts),
         "examples": list(dict.fromkeys(texts))}          # each sentence once, first-seen order
        for (gold, predicted), texts in groups.items()
    ]
    rows.sort(key=lambda row: (-row["count"], row["gold"], row["predicted"]))
    return rows


def rate(flags: list[bool]) -> float | None:
    """Share of True values in a list (e.g. task success per run), or None if empty."""
    return accuracy(sum(1 for flag in flags if flag), len(flags))


def mean(values: list[float]) -> float | None:
    """Arithmetic mean, or None for an empty list."""
    if not values:
        return None
    return sum(values) / len(values)
