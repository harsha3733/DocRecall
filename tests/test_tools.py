import pytest

from docrecall.tools import calculate


@pytest.mark.parametrize(
    "expression, result",
    [("(1200*3)/4", "900"), ("0.1+0.2", "0.3"), ("-2**2", "-4"), ("2480 * 15 / 100", "372"), ("1,250 * 2", "2500"), ("7 % 4", "3")],
)
def test_calculate(expression, result):
    assert calculate(expression) == result


@pytest.mark.parametrize(
    "expression",
    ["__import__('os')", "9**9**9", "1/0", "'a'*9", "(" * 10_000 + "1" + ")" * 10_000, "", "2 +", "True + 1", "10**99 * 10**99", "0**-1", "((10**-100)**100)**90"],
)
def test_calculate_refuses(expression):
    with pytest.raises(ValueError):
        calculate(expression)
