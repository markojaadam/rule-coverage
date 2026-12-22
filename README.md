# rule-coverage

Measure empirical coverage and overlap of named predicates.

Status: pre-release.

Routing, classification and validation rules are often plain predicates. Given a
corpus of records, `rule-coverage` reports which rules match nothing, which
overlap, and which never win under first-match order. It works on arbitrary
record types, counts predicate failures, and has no dependencies.

## Install

Requires Python 3.11 or newer.

    pip install rule-coverage

## Quickstart

```python
from rule_coverage import analyze

report = analyze(
    range(1, 7),
    {
        "even": lambda x: x % 2 == 0,
        "gt3": lambda x: x > 3,
        "four": lambda x: x == 4,
    },
)

assert (report.matched_none, report.matched_one, report.matched_multiple) == (2, 2, 2)
assert [rule.first_match for rule in report.rules] == [3, 1, 0]
assert report.rules[2].unreachable  # "even" always wins before "four"
assert report.pairs[0].jaccard == 0.5  # "even" and "gt3"

print(report.to_json())
```

## API

```python
analyze(records, rules, *, on_error="collect", max_records=1_000_000,
        max_rules=64, max_examples=5) -> CoverageReport
```

- `records`: any iterable, including a generator. It is consumed once.
- `rules`: a mapping of non-empty name to predicate. Rule order is the mapping's
  insertion order.
- `on_error`: what to do when a predicate fails (see below).

The package exports `analyze`, `CoverageReport`, `RuleStats`, `PairStats` and
`LimitExceeded`.

### Predicates

Every rule is evaluated on every record, without short-circuiting. The same
record object is passed to all rules, so **predicates must not mutate records**.

A predicate must return exactly `bool`. Any other result (including `0`, `1`,
`None` or a NumPy boolean) is a `TypeError` failure.

- `on_error="collect"` (default): an `Exception` or non-`bool` result is counted
  as an error, and the rule counts as not matched for that record.
  `BaseException`s such as `KeyboardInterrupt` always propagate.
- `on_error="raise"`: the first failure stops the analysis. A predicate's
  exception propagates unchanged; a non-`bool` result raises `TypeError`.

Because a failed rule counts as not matched, errors affect the other numbers: a
later rule can get the first match, a record can count as exclusive or
unmatched, and a rule that fails on every record is `never_matched`. Check
`records_with_errors` before drawing conclusions.

## Report

`CoverageReport`, `RuleStats` and `PairStats` are frozen dataclasses.
`CoverageReport.to_dict()` returns a JSON-compatible dictionary that also has
`schema_version` (1) and `tool`; `to_json()` serializes it deterministically.
Record indices are zero-based positions in `records`. Records themselves are
never stored in the report; rule names and exception type names are.

| `CoverageReport` field | Meaning |
| --- | --- |
| `records` | records analyzed |
| `matched_none` | records no rule matched |
| `matched_one` | records exactly one rule matched |
| `matched_multiple` | records two or more rules matched |
| `records_with_errors` | records on which at least one rule failed |
| `rules` | one `RuleStats` per rule, in rule order |
| `pairs` | one `PairStats` per overlapping pair, in rule order |
| `examples_unmatched` | first `max_examples` unmatched record indices |
| `examples_multiple` | first `max_examples` multiply matched record indices |

| `RuleStats` field | Meaning |
| --- | --- |
| `name` | rule name |
| `matches` | records the rule matched |
| `match_rate` | `matches / records`; `None` if there are no records |
| `exclusive` | records only this rule matched |
| `first_match` | records on which this is the first matching rule |
| `shadowed` | `matches - first_match` |
| `errors` | records on which the rule failed |
| `never_matched` | `matches == 0` |
| `unreachable` | `matches > 0` and `first_match == 0` |
| `error_examples` | first `max_examples` `(record index, error type name)` |

| `PairStats` field | Meaning |
| --- | --- |
| `a`, `b` | rule names, `a` earlier in rule order |
| `both` | records both rules matched (always above 0) |
| `jaccard` | `both / records matched by either rule` |
| `a_subset_of_b` | every record `a` matched was also matched by `b` |
| `b_subset_of_a` | every record `b` matched was also matched by `a` |

## Complexity and limits

Time is O(records × (rules + matched²)), where `matched` is the number of rules
matching a record, plus the cost of the predicates. Memory used by the analysis
is O(rules² + rules × max_examples); records are not retained.

- More than `max_rules` rules raises `LimitExceeded` (a `ValueError`) before any
  record is read.
- More than `max_records` records raises `LimitExceeded` when the first excess
  record is read; no partial report is returned.
- `max_examples` bounds each example list; `0` disables examples.

## Limitations

- There is no logical proof of equivalence or redundancy. Results, including
  `unreachable` and the subset flags, describe this corpus only.
- There are no conflict or label semantics: the tool does not know what a rule
  decides, only whether it matched.
- Predicates run in-process, one at a time, with no timeout or isolation.
- `async` predicates are not supported.

## Alternatives

Snorkel's `LFAnalysis` and `flippers` report coverage and overlap over
weak-supervision label matrices. `rule-coverage` instead evaluates plain Python
predicates on records, reports first-match shadowing and predicate failures, and
needs no numeric stack.
