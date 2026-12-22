"""Frozen result objects and their serialization."""

import json
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class RuleStats:
    """Counts for one rule over the analyzed corpus."""

    name: str
    matches: int
    match_rate: float | None
    exclusive: int
    first_match: int
    shadowed: int
    errors: int
    never_matched: bool
    unreachable: bool
    error_examples: tuple[tuple[int, str], ...]


@dataclass(frozen=True)
class PairStats:
    """Overlap of two rules that both matched at least one common record."""

    a: str
    b: str
    both: int
    jaccard: float
    a_subset_of_b: bool
    b_subset_of_a: bool


@dataclass(frozen=True)
class CoverageReport:
    """Result of :func:`rule_coverage.analyze`."""

    records: int
    matched_none: int
    matched_one: int
    matched_multiple: int
    records_with_errors: int
    rules: tuple[RuleStats, ...]
    pairs: tuple[PairStats, ...]
    examples_unmatched: tuple[int, ...]
    examples_multiple: tuple[int, ...]

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-compatible dictionary (tuples become lists)."""
        rules = []
        for rule in self.rules:
            item = asdict(rule)
            item["error_examples"] = [list(example) for example in rule.error_examples]
            rules.append(item)
        return {
            "schema_version": 1,
            "tool": "rule-coverage",
            "records": self.records,
            "matched_none": self.matched_none,
            "matched_one": self.matched_one,
            "matched_multiple": self.matched_multiple,
            "records_with_errors": self.records_with_errors,
            "rules": rules,
            "pairs": [asdict(pair) for pair in self.pairs],
            "examples_unmatched": list(self.examples_unmatched),
            "examples_multiple": list(self.examples_multiple),
        }

    def to_json(self) -> str:
        """Serialize :meth:`to_dict` deterministically."""
        return json.dumps(
            self.to_dict(), sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False
        )
