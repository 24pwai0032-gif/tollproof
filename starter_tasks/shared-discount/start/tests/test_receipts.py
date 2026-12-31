import pytest

from receipt import Line
from vouchers import net_total, split_discount


def test_whole_shares_include_quantity():
    lines = [Line("tea", 25, 2), Line("cake", 100)]
    assert split_discount(lines, 30) == [10, 20]
    assert net_total(lines, 30) == 120


def test_no_purchase():
    assert split_discount([], 0) == []
    assert split_discount([Line("sample", 0)], 0) == [0]


def test_full_discount():
    assert split_discount([Line("tea", 30), Line("cake", 80)], 110) == [30, 80]


def test_out_of_range_coupon():
    with pytest.raises(ValueError):
        split_discount([Line("tea", 30)], 31)
    with pytest.raises(ValueError):
        split_discount([], -1)
