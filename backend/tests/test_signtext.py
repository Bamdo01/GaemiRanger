"""부호 글자: 반올림해 0 이면 부호를 붙이지 않는다."""
from app import company


def test_sp_zero_and_rounding():
    assert company._sp(0) == "0.0"
    assert company._sp(0.04) == "0.0"
    assert company._sp(-0.04) == "0.0"
    assert company._sp(0.05) == "+0.1"
    assert company._sp(-2.345, 2) == "-2.35" or company._sp(-2.345, 2) == "-2.34"
    assert company._sp(1.5) == "+1.5"
