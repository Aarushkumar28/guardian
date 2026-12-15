"""Repository contract checks that do not require application code yet."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_agents_rules_exist() -> None:
    text = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "AI explains, code decides" in text
    assert "make check" in text


def test_env_example_has_no_real_values() -> None:
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    assignments = [line for line in lines if "=" in line and not line.startswith("#")]
    for line in assignments:
        key, value = line.split("=", 1)
        if key.endswith("KEY") or key.endswith("SECRET"):
            assert value == "", f"{key} must stay blank in .env.example"


def test_readme_carries_disclaimer() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8").lower()
    assert "not financial advice" in text
