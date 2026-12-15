"""Guardian risk package: pure deterministic risk maths."""

from guardian_risk.collision import DatedPnL, empirical_collision
from guardian_risk.context import RiskCache, RiskContext, build_context
from guardian_risk.coverage import scenario_coverage
from guardian_risk.fingerprint import fingerprint_book, strategy_fingerprint
from guardian_risk.preview import preview_candidate, rank_candidates
from guardian_risk.snapshot import RiskSnapshot, snapshot

__all__ = [
    "DatedPnL",
    "RiskCache",
    "RiskContext",
    "RiskSnapshot",
    "build_context",
    "empirical_collision",
    "fingerprint_book",
    "preview_candidate",
    "rank_candidates",
    "scenario_coverage",
    "snapshot",
    "strategy_fingerprint",
]
__version__ = "0.1.0"
