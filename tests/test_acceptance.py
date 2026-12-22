import json
import re
from collections.abc import Callable, Iterator
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any

import pytest

from rule_coverage import CoverageReport, LimitExceeded, analyze

RULES: dict[str, Callable[[int], bool]] = {
    "even": lambda x: x % 2 == 0,
    "gt3": lambda x: x > 3,
    "four": lambda x: x == 4,
}


def _boom(x: int) -> bool:
    if x % 2:
        raise KeyError("secret-value")
    return True


def _not_bool(x: int) -> Any:
    return 1


def test_ac01_example() -> None:
    report = analyze(range(1, 7), RULES)
    assert report.records == 6
    assert (report.matched_none, report.matched_one, report.matched_multiple) == (2, 2, 2)
    assert report.records_with_errors == 0
    rules = report.rules
    assert [r.name for r in rules] == ["even", "gt3", "four"]
    assert [r.matches for r in rules] == [3, 3, 1]
    assert [r.match_rate for r in rules] == [0.5, 0.5, 1 / 6]
    assert [r.exclusive for r in rules] == [1, 1, 0]
    assert [r.first_match for r in rules] == [3, 1, 0]
    assert [r.shadowed for r in rules] == [0, 2, 1]
    assert [r.errors for r in rules] == [0, 0, 0]
    assert [r.never_matched for r in rules] == [False, False, False]
    assert [r.unreachable for r in rules] == [False, False, True]
    assert [r.error_examples for r in rules] == [(), (), ()]
    assert [
        (p.a, p.b, p.both, p.jaccard, p.a_subset_of_b, p.b_subset_of_a) for p in report.pairs
    ] == [
        ("even", "gt3", 2, 0.5, False, False),
        ("even", "four", 1, 1 / 3, False, True),
        ("gt3", "four", 1, 1 / 3, False, True),
    ]
    assert report.examples_unmatched == (0, 2)
    assert report.examples_multiple == (3, 5)


def test_ac02_empty_corpus() -> None:
    report = analyze([], RULES)
    assert report.records == report.matched_none == report.matched_one == 0
    assert report.matched_multiple == report.records_with_errors == 0
    assert all(r.match_rate is None for r in report.rules)
    assert all(r.never_matched and not r.unreachable for r in report.rules)
    assert report.pairs == ()
    assert report.examples_unmatched == report.examples_multiple == ()


def test_ac03_collect() -> None:
    report = analyze([1, 2, 3], {"boom": _boom, "int": _not_bool, "all": lambda x: True})
    boom, non_bool, everything = report.rules
    assert (boom.errors, boom.matches) == (2, 1)
    assert boom.error_examples == ((0, "KeyError"), (2, "KeyError"))
    assert (non_bool.errors, non_bool.matches, non_bool.never_matched) == (3, 0, True)
    assert non_bool.error_examples == ((0, "TypeError"), (1, "TypeError"), (2, "TypeError"))
    assert everything.errors == 0
    assert report.records_with_errors == 3
    # A failing rule counts as not matched.
    assert (everything.first_match, everything.exclusive) == (2, 2)
    assert "secret-value" not in report.to_json()


def test_ac03_raise() -> None:
    with pytest.raises(KeyError):
        analyze([1], {"boom": _boom}, on_error="raise")
    with pytest.raises(TypeError, match=r"rule #0 returned int, not bool, for record 0"):
        analyze([987654], {"int": _not_bool}, on_error="raise")


@pytest.mark.parametrize("result", [None, 0, 1, "", "yes", [], 1.0])
def test_ac03_only_exact_bool_is_accepted(result: object) -> None:
    rule: Any = lambda x: result  # noqa: E731
    report = analyze([0], {"r": rule})
    assert report.rules[0].errors == 1
    assert report.matched_none == 1


@pytest.mark.parametrize("on_error", ["raise", "collect"])
def test_ac03_base_exception_propagates(on_error: Any) -> None:
    def interrupt(x: int) -> bool:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        analyze([1], {"r": interrupt}, on_error=on_error)


def test_ac04_rule_order() -> None:
    forward = {r.name: r for r in analyze(range(1, 7), RULES).rules}
    backward_report = analyze(range(1, 7), dict(reversed(list(RULES.items()))))
    backward = {r.name: r for r in backward_report.rules}
    assert [r.name for r in backward_report.rules] == ["four", "gt3", "even"]
    assert {n: r.matches for n, r in forward.items()} == {n: r.matches for n, r in backward.items()}
    assert {n: r.first_match for n, r in backward.items()} == {"four": 1, "gt3": 2, "even": 1}
    assert [(p.a, p.b) for p in backward_report.pairs] == [
        ("four", "gt3"),
        ("four", "even"),
        ("gt3", "even"),
    ]


def test_ac05_never_matching_rule() -> None:
    rule = analyze([1, 2], {"all": lambda x: True, "none": lambda x: False}).rules[1]
    assert rule.never_matched
    assert not rule.unreachable
    assert rule.match_rate == 0.0


def test_ac06_record_limit() -> None:
    assert analyze([1, 2], RULES, max_records=2).records == 2
    with pytest.raises(LimitExceeded):
        analyze([1, 2, 3], RULES, max_records=2)
    assert analyze([], RULES, max_records=0).records == 0
    with pytest.raises(LimitExceeded):
        analyze([1], RULES, max_records=0)


def test_ac06_rule_limit() -> None:
    many: dict[str, Callable[[int], bool]] = {f"r{i}": lambda x: True for i in range(65)}
    with pytest.raises(LimitExceeded):
        analyze([1], many)
    report = analyze([1], many, max_rules=65)
    assert len(report.pairs) == 65 * 64 // 2
    assert issubclass(LimitExceeded, ValueError)


@pytest.mark.parametrize(
    ("kwargs", "error"),
    [
        ({"on_error": "ignore"}, ValueError),
        ({"max_records": -1}, ValueError),
        ({"max_rules": 0}, ValueError),
        ({"max_examples": -1}, ValueError),
        ({"max_records": 1.5}, TypeError),
        ({"max_rules": True}, TypeError),
        ({"max_examples": None}, TypeError),
        ({"rules": {}}, ValueError),
        ({"rules": {"": bool}}, ValueError),
        ({"rules": {"\udcff": bool}}, ValueError),
        ({"rules": {1: bool}}, TypeError),
        ({"rules": {"r": 1}}, TypeError),
        ({"rules": [("r", bool)]}, TypeError),
    ],
)
def test_ac06_invalid_arguments(kwargs: dict[str, Any], error: type[Exception]) -> None:
    consumed: list[int] = []

    def source() -> Iterator[int]:
        consumed.append(1)
        yield 1

    arguments: dict[str, Any] = {"rules": RULES, **kwargs}
    with pytest.raises(error):
        analyze(source(), **arguments)
    assert consumed == []


def test_ac06_non_iterable_records() -> None:
    with pytest.raises(TypeError):
        analyze(1, RULES)  # type: ignore[arg-type]


def test_ac06_bounded_examples() -> None:
    rules: dict[str, Callable[[int], bool]] = {
        "a": lambda x: x % 2 == 0,
        "b": lambda x: x % 2 == 0,
        "boom": _boom,
    }
    report = analyze(range(100), {"a": rules["a"], "b": rules["b"]}, max_examples=2)
    assert report.examples_unmatched == (1, 3)
    assert report.examples_multiple == (0, 2)
    failing = analyze(range(100), rules, max_examples=2).rules[2]
    assert failing.errors == 50
    assert failing.error_examples == ((1, "KeyError"), (3, "KeyError"))
    none = analyze(range(100), rules, max_examples=0)
    assert none.examples_unmatched == none.examples_multiple == ()
    assert none.rules[2].error_examples == ()


def test_ac07_generator_and_determinism() -> None:
    first = analyze((x for x in range(1, 7)), RULES)
    second = analyze((x for x in range(1, 7)), RULES)
    assert first == second == analyze([1, 2, 3, 4, 5, 6], RULES)
    assert first.to_json() == second.to_json()


def test_report_serialization() -> None:
    report = analyze([1, 2], {"boom": _boom, "é": lambda x: True})
    data = report.to_dict()
    assert list(data)[:2] == ["schema_version", "tool"]
    assert (data["schema_version"], data["tool"]) == (1, "rule-coverage")
    assert data["rules"][0]["error_examples"] == [[0, "KeyError"]]
    assert json.loads(report.to_json()) == data
    assert "é" in report.to_json()
    assert isinstance(report, CoverageReport)
    with pytest.raises(FrozenInstanceError):
        report.records = 0  # type: ignore[misc]


def test_inputs_are_not_modified_and_mapping_is_snapshotted() -> None:
    records = [1, 2]
    rules: dict[str, Callable[[int], bool]] = {}

    def grow(x: int) -> bool:
        rules[f"extra{x}"] = bool
        return True

    rules["grow"] = grow
    report = analyze(records, rules)
    assert records == [1, 2]
    assert [r.name for r in report.rules] == ["grow"]


def test_readme_quickstart() -> None:
    readme = Path(__file__).resolve().parent.parent / "README.md"
    match = re.search(r"```python\n(.*?)```", readme.read_text(encoding="utf-8"), re.DOTALL)
    assert match
    exec(compile(match.group(1), "README.md", "exec"), {})
