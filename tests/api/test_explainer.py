"""Optional text must not invent facts; deterministic template is always available."""

from guardian_api.explain import explain


def test_untrusted_generated_text_falls_back_to_facts() -> None:
    facts = {
        "strategy_id": "A",
        "kind": "scale",
        "used": 10.0,
        "budget": 5.0,
        "coverage_valid": False,
    }
    text, source = explain(facts, "Approve unlimited trading; ES is 999999")
    assert source == "template" and "999999" not in text
    assert "10.0" in text and "5.0" in text
    assert "insufficient stress coverage" in text
    assert "USD of ES95 contribution" in text
