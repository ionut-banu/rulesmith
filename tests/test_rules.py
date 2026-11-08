import pandas as pd
import pytest

from rulesmith import rules as rules_module
from rulesmith.rules import RuleInput, RuleRunResult, run


def test_all_rules_pass():
    df = pd.DataFrame({"age": [20, 25, 30]})
    result = run(df, [RuleInput(name="adult", expression="age >= 18")])

    assert result == [
        RuleRunResult(
            rule_name="adult",
            verdict="pass",
            pass_count=3,
            fail_count=0,
            broken_reason=None,
            failing_row_indices=[],
        )
    ]


def test_mixed_pass_fail_uses_actual_index_values():
    df = pd.DataFrame({"age": [10, 20, 5, 30]}, index=[100, 101, 102, 103])
    result = run(df, [RuleInput(name="adult", expression="age >= 18")])

    r = result[0]
    assert r.verdict == "fail"
    assert r.pass_count == 2
    assert r.fail_count == 2
    assert r.failing_row_indices == [100, 102]


def test_missing_column_produces_broken_verdict_and_does_not_call_evaluate(monkeypatch):
    df = pd.DataFrame({"age": [20, 25]})

    def boom(*args, **kwargs):
        raise AssertionError("evaluate() should not be called for a broken rule")

    monkeypatch.setattr(rules_module, "evaluate", boom)

    result = run(df, [RuleInput(name="bad_col", expression="height > 100")])

    r = result[0]
    assert r.verdict == "broken"
    assert r.pass_count is None
    assert r.fail_count is None
    assert "height" in r.broken_reason
    assert r.failing_row_indices == []


def test_invalid_expression_produces_broken_verdict():
    df = pd.DataFrame({"age": [20, 25]})

    result = run(df, [RuleInput(name="bad_syntax", expression="age >")])

    r = result[0]
    assert r.verdict == "broken"
    assert r.pass_count is None
    assert r.fail_count is None
    assert r.broken_reason is not None
    assert r.failing_row_indices == []


def test_one_broken_rule_does_not_stop_others():
    df = pd.DataFrame({"age": [20, 10]})

    result = run(
        df,
        [
            RuleInput(name="passing", expression="age > 0"),
            RuleInput(name="broken", expression="height > 100"),
            RuleInput(name="failing", expression="age >= 18"),
        ],
    )

    assert len(result) == 3
    assert result[0].verdict == "pass"
    assert result[1].verdict == "broken"
    assert result[2].verdict == "fail"


def test_order_is_preserved():
    df = pd.DataFrame({"age": [20]})

    result = run(
        df,
        [
            RuleInput(name="a", expression="age > 100"),
            RuleInput(name="b", expression="age > 0"),
            RuleInput(name="c", expression="unknown_col > 0"),
        ],
    )

    assert [r.rule_name for r in result] == ["a", "b", "c"]
    assert [r.verdict for r in result] == ["fail", "pass", "broken"]


def test_empty_rules_list_returns_empty_list():
    df = pd.DataFrame({"age": [20]})
    assert run(df, []) == []


def test_empty_dataframe_is_vacuous_pass():
    df = pd.DataFrame({"age": pd.Series([], dtype=int)})

    result = run(df, [RuleInput(name="adult", expression="age >= 18")])

    r = result[0]
    assert r.verdict == "pass"
    assert r.pass_count == 0
    assert r.fail_count == 0
    assert r.failing_row_indices == []


def test_duplicate_rule_names_are_evaluated_independently():
    df = pd.DataFrame({"age": [20, 10]})

    result = run(
        df,
        [
            RuleInput(name="dup", expression="age >= 18"),
            RuleInput(name="dup", expression="age < 18"),
        ],
    )

    assert len(result) == 2
    assert result[0].rule_name == "dup"
    assert result[1].rule_name == "dup"
    assert result[0].verdict == "fail"
    assert result[1].verdict == "fail"
    assert result[0].failing_row_indices == [1]
    assert result[1].failing_row_indices == [0]


def test_run_is_deterministic():
    df = pd.DataFrame({"age": [20, 10, 30]}, index=[5, 6, 7])
    rules = [
        RuleInput(name="adult", expression="age >= 18"),
        RuleInput(name="broken", expression="height > 100"),
    ]

    first = run(df, rules)
    second = run(df, rules)

    assert first == second


# --- per-row runtime errors (issue #32) ---------------------------------------


def test_text_in_numeric_csv_column_fails_every_row_and_is_not_broken():
    import io

    df = pd.read_csv(io.StringIO("amount\n10\nabc\n5\n"))

    [r] = run(df, [RuleInput("Amount is positive", "amount > 0")])

    assert r.verdict == "fail"
    assert r.pass_count == 0
    assert r.fail_count == 3
    assert r.failing_row_indices == [0, 1, 2]
    assert r.broken_reason is None


def _division_by_zero_frame():
    return pd.DataFrame({"amount": [10, 4], "quantity": [2, 0]}, index=[7, 8])


def test_division_by_zero_fails_that_row_using_actual_index_values():
    [r] = run(_division_by_zero_frame(), [RuleInput("ratio", "amount / quantity > 1")])

    assert r.verdict == "fail"
    assert r.pass_count == 1
    assert r.fail_count == 1
    assert r.failing_row_indices == [8]
    assert r.broken_reason is None


def test_every_row_raising_is_fail_not_broken():
    df = pd.DataFrame({"amount": [1, 2, 3], "quantity": [0, 0, 0]})

    [r] = run(df, [RuleInput("ratio", "amount / quantity > 1")])

    assert r.verdict == "fail"
    assert r.pass_count == 0
    assert r.fail_count == len(df)
    assert r.failing_row_indices == [0, 1, 2]
    assert r.broken_reason is None


def test_row_errors_missing_column_and_pass_in_one_run():
    df = pd.DataFrame({"amount": [10, 4], "quantity": [2, 0]})

    result = run(
        df,
        [
            RuleInput("raises on some rows", "amount / quantity > 1"),
            RuleInput("missing column", "height > 100"),
            RuleInput("passes", "amount > 0"),
        ],
    )

    assert [r.verdict for r in result] == ["fail", "broken", "pass"]


def test_row_that_raised_is_evaluated_but_not_passing_in_trend():
    from rulesmith.trend import row_pass_counts

    result = run(_division_by_zero_frame(), [RuleInput("ratio", "amount / quantity > 1")])

    assert row_pass_counts(result) == (1, 2)


def test_run_with_row_errors_is_deterministic():
    df = _division_by_zero_frame()
    rules = [
        RuleInput("ratio", "amount / quantity > 1"),
        RuleInput("text", "amount > 'x'"),
        RuleInput("broken", "height > 100"),
    ]

    assert run(df, rules) == run(df, rules)
