"""Single-pass evaluation of named predicates."""

from collections.abc import Callable, Iterable, Mapping
from itertools import combinations
from typing import Literal, TypeVar

from ._report import CoverageReport, PairStats, RuleStats

R = TypeVar("R")


class LimitExceeded(ValueError):
    """A documented hard limit was exceeded."""


def _check_limit(name: str, value: int, minimum: int) -> None:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"{name} must be an int")
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")


def _check_rules(
    rules: Mapping[str, Callable[[R], bool]], max_rules: int
) -> list[tuple[str, Callable[[R], bool]]]:
    if not isinstance(rules, Mapping):
        raise TypeError("rules must be a mapping of name to predicate")
    if not rules:
        raise ValueError("rules must not be empty")
    if len(rules) > max_rules:
        raise LimitExceeded(f"number of rules exceeds max_rules={max_rules}")
    # A private copy, so that a predicate changing the mapping has no effect.
    items = list(rules.items())
    for position, (name, predicate) in enumerate(items):
        if not isinstance(name, str):
            raise TypeError(f"name of rule #{position} must be a str")
        if not name:
            raise ValueError(f"name of rule #{position} must not be empty")
        if any("\ud800" <= char <= "\udfff" for char in name):
            raise ValueError(f"name of rule #{position} is not valid Unicode")
        if not callable(predicate):
            raise TypeError(f"rule #{position} is not callable")
    return items


def analyze(
    records: Iterable[R],
    rules: Mapping[str, Callable[[R], bool]],
    *,
    on_error: Literal["raise", "collect"] = "collect",
    max_records: int = 1_000_000,
    max_rules: int = 64,
    max_examples: int = 5,
) -> CoverageReport:
    """Evaluate every rule on every record and report coverage and overlap.

    Rule order is the mapping's iteration (insertion) order. Each record object
    is passed to all rules, so predicates must not mutate it.

    A predicate must return exactly ``bool``. With ``on_error="collect"``, an
    ``Exception`` or a non-``bool`` result is counted as an error and as "not
    matched"; with ``on_error="raise"``, the exception propagates unchanged and a
    non-``bool`` result raises ``TypeError``.

    Raises:
        TypeError: an argument has the wrong type.
        ValueError: an argument has an invalid value.
        LimitExceeded: there are more than ``max_rules`` rules or more than
            ``max_records`` records.
    """
    if on_error not in ("raise", "collect"):
        raise ValueError("on_error must be 'raise' or 'collect'")
    _check_limit("max_records", max_records, 0)
    _check_limit("max_rules", max_rules, 1)
    _check_limit("max_examples", max_examples, 0)
    items = _check_rules(rules, max_rules)
    iterator = iter(records)

    size = len(items)
    matches = [0] * size
    exclusive = [0] * size
    first_match = [0] * size
    errors = [0] * size
    error_examples: list[list[tuple[int, str]]] = [[] for _ in range(size)]
    both: dict[tuple[int, int], int] = {}
    total = matched_none = matched_one = matched_multiple = records_with_errors = 0
    examples_unmatched: list[int] = []
    examples_multiple: list[int] = []

    for index, record in enumerate(iterator):
        if index >= max_records:
            raise LimitExceeded(f"number of records exceeds max_records={max_records}")
        total += 1
        matched: list[int] = []
        failed = False
        for position, (_, predicate) in enumerate(items):
            try:
                result: object = predicate(record)
                if type(result) is not bool:
                    raise TypeError(
                        f"rule #{position} returned {type(result).__name__}, not bool, "
                        f"for record {index}"
                    )
            except Exception as error:
                if on_error == "raise":
                    raise
                failed = True
                errors[position] += 1
                if len(error_examples[position]) < max_examples:
                    error_examples[position].append((index, type(error).__name__))
                continue
            if result:
                matched.append(position)

        records_with_errors += failed
        for position in matched:
            matches[position] += 1
        if not matched:
            matched_none += 1
            if len(examples_unmatched) < max_examples:
                examples_unmatched.append(index)
            continue
        first_match[matched[0]] += 1
        if len(matched) == 1:
            matched_one += 1
            exclusive[matched[0]] += 1
            continue
        matched_multiple += 1
        if len(examples_multiple) < max_examples:
            examples_multiple.append(index)
        for pair in combinations(matched, 2):
            both[pair] = both.get(pair, 0) + 1

    rule_stats = tuple(
        RuleStats(
            name=name,
            matches=matches[i],
            match_rate=matches[i] / total if total else None,
            exclusive=exclusive[i],
            first_match=first_match[i],
            shadowed=matches[i] - first_match[i],
            errors=errors[i],
            never_matched=matches[i] == 0,
            unreachable=matches[i] > 0 and first_match[i] == 0,
            error_examples=tuple(error_examples[i]),
        )
        for i, (name, _) in enumerate(items)
    )
    pair_stats = tuple(
        PairStats(
            a=items[i][0],
            b=items[j][0],
            both=count,
            jaccard=count / (matches[i] + matches[j] - count),
            a_subset_of_b=count == matches[i],
            b_subset_of_a=count == matches[j],
        )
        for (i, j), count in sorted(both.items())
    )
    return CoverageReport(
        records=total,
        matched_none=matched_none,
        matched_one=matched_one,
        matched_multiple=matched_multiple,
        records_with_errors=records_with_errors,
        rules=rule_stats,
        pairs=pair_stats,
        examples_unmatched=tuple(examples_unmatched),
        examples_multiple=tuple(examples_multiple),
    )
