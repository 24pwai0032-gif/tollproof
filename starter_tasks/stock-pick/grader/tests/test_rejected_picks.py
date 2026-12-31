from pick_list import Pick
from stockroom import Stockroom


def test_unknown_item_after_valid_picks():
    stock = Stockroom({"nut": 5, "bolt": 2})
    assert stock.reserve([Pick("nut", 3), Pick("bolt", 2), Pick("cap", 1)]) is False
    assert stock.remaining() == {"nut": 5, "bolt": 2}


def test_repeated_lines_exceed_stock_together():
    stock = Stockroom({"bulb": 4, "wire": 6})
    assert stock.reserve([Pick("bulb", 2), Pick("wire", 1), Pick("bulb", 3)]) is False
    assert stock.remaining() == {"bulb": 4, "wire": 6}


def test_prior_reservation_stands():
    stock = Stockroom({"red": 8, "blue": 5})
    assert stock.reserve([Pick("blue", 4)])
    assert stock.reserve([Pick("red", 4), Pick("blue", 2)]) is False
    assert stock.remaining() == {"red": 8, "blue": 1}


def test_retry_can_use_all_released_stock():
    stock = Stockroom({"bag": 2, "tag": 0})
    assert stock.reserve([Pick("bag", 2), Pick("tag", 1)]) is False
    assert stock.reserve([Pick("bag", 2)]) is True
    assert stock.remaining() == {"bag": 0, "tag": 0}
