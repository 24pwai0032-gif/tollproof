import pytest

from pick_list import Pick
from stockroom import Stockroom


def test_picks_several_items():
    stock = Stockroom({"nut": 4, "bolt": 3})
    assert stock.reserve([Pick("nut", 1), Pick("bolt", 3)]) is True
    assert stock.remaining() == {"nut": 3, "bolt": 0}


def test_empty_list_succeeds():
    stock = Stockroom({"nut": 2})
    assert stock.reserve([]) is True
    assert stock.remaining() == {"nut": 2}


def test_can_repeat_an_item():
    stock = Stockroom({"nut": 6})
    assert stock.reserve([Pick("nut", 1), Pick("nut", 3)]) is True
    assert stock.remaining() == {"nut": 2}


def test_only_positive_picks():
    with pytest.raises(ValueError):
        Pick("nut", 0)
