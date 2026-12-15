"""One-sentence explanation fallback. Text never controls a decision."""

from typing import Any


def explain(facts: dict[str, Any], suggested: str | None = None) -> tuple[str, str]:
    """Only the exact canonical sentence is accepted; all other text falls back."""
    sentence = (
        f"{facts['strategy_id']}: {facts['kind']}; "
        f"{facts['used']} of {facts['budget']} USD of ES95 contribution."
    )
    if not facts["coverage_valid"]:
        sentence += " insufficient stress coverage."
    return sentence, "validated" if suggested == sentence else "template"
