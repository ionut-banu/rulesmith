import pandas as pd
import pytest

from rulesmith.expression import InvalidExpressionError, MissingColumnError, evaluate


def test_simple_comparison():
    df = pd.DataFrame({"age": [17, 18, 25]})

    result = evaluate(df, "age > 18")

    assert list(result) == [False, False, True]


def test_combined_boolean_and_arithmetic_expression():
    df = pd.DataFrame(
        {
            "amount": [10, 500, 10],
            "quantity": [10, 5, 200],
            "status": ["active", "active", "active"],
        }
    )

    result = evaluate(df, "amount * quantity <= 1000 and status == 'active'")

    assert list(result) == [True, False, False]


def test_missing_column_raises_before_evaluating_rows():
    df = pd.DataFrame({"age": [17, 18]})

    with pytest.raises(MissingColumnError) as exc_info:
        evaluate(df, "age > 18 and height < 200")

    assert exc_info.value.column_name == "height"


def test_invalid_syntax_raises_invalid_expression_error():
    df = pd.DataFrame({"age": [17, 18]})

    with pytest.raises(InvalidExpressionError):
        evaluate(df, "age >")


def test_disallowed_construct_raises_invalid_expression_error():
    df = pd.DataFrame({"age": [17, 18]})

    with pytest.raises(InvalidExpressionError):
        evaluate(df, "undefined_function(age)")


def test_evaluation_is_deterministic():
    df = pd.DataFrame({"age": [17, 18, 25]})

    first = evaluate(df, "age > 18")
    second = evaluate(df, "age > 18")

    assert list(first) == list(second)


def test_result_index_matches_input_index():
    df = pd.DataFrame({"age": [17, 18, 25]}, index=[10, 20, 30])

    result = evaluate(df, "age > 18")

    assert list(result.index) == [10, 20, 30]


def test_empty_dataframe_returns_empty_series():
    df = pd.DataFrame({"age": pd.Series([], dtype=int)})

    result = evaluate(df, "age > 18")

    assert len(result) == 0


def test_nan_in_referenced_column_does_not_raise():
    df = pd.DataFrame({"age": [float("nan"), 25]})

    result = evaluate(df, "age > 18")

    assert list(result) == [False, True]


# --- per-row runtime errors (issue #32) ---------------------------------------


def test_text_in_numeric_column_fails_that_row_without_raising():
    df = pd.DataFrame({"amount": [10, "abc", 5]})

    result = evaluate(df, "amount > 0")

    assert list(result) == [True, False, True]


def test_division_by_zero_fails_that_row_without_raising():
    df = pd.DataFrame({"amount": [10, 4], "quantity": [2, 0]})

    result = evaluate(df, "amount / quantity > 1")

    assert list(result) == [True, False]


def test_other_runtime_error_fails_that_row_without_raising():
    df = pd.DataFrame({"code": ["1", "x"]})

    result = evaluate(df, "int(code) > 0")  # ValueError on row 2

    assert list(result) == [True, False]


def test_none_in_object_column_fails_that_row():
    df = pd.DataFrame({"amount": [1, None]}, dtype=object)

    result = evaluate(df, "amount > 0")

    assert list(result) == [True, False]


def test_invalid_expression_on_a_later_row_wins_over_earlier_runtime_error():
    df = pd.DataFrame({"amount": ["abc", 5]})

    with pytest.raises(InvalidExpressionError):
        evaluate(df, "amount > 0 and undefined_function(amount)")


def test_error_raised_while_converting_result_to_bool_fails_that_row():
    class Unbooleanable:
        def __bool__(self):
            raise ValueError("cannot be a bool")

        def __gt__(self, other):
            return self

    df = pd.DataFrame({"amount": [Unbooleanable(), 5]}, dtype=object)

    result = evaluate(df, "amount > 0")

    assert list(result) == [False, True]


def test_base_exceptions_that_are_not_exceptions_propagate():
    class Interrupting:
        def __gt__(self, other):
            raise KeyboardInterrupt

    df = pd.DataFrame({"amount": [Interrupting()]}, dtype=object)

    with pytest.raises(KeyboardInterrupt):
        evaluate(df, "amount > 0")


def test_row_errors_are_deterministic():
    df = pd.DataFrame({"amount": [10, "abc", 5]})

    first = evaluate(df, "amount > 0")
    second = evaluate(df, "amount > 0")

    assert list(first) == list(second)
    assert list(first.index) == list(second.index)
