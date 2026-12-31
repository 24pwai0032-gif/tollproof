from pick_sheet import format_sheet, pick_order
from warehouse_bins import Bin


def test_orders_without_rearranging_stock():
    stock = [Bin("C", 2), Bin("A", 4), Bin("A1", 3)]
    assert pick_order(stock) == [Bin("A", 4), Bin("A1", 3), Bin("C", 2)]
    assert stock == [Bin("C", 2), Bin("A", 4), Bin("A1", 3)]


def test_only_in_stock_by_default():
    assert format_sheet([Bin("B", 1), Bin("A", 0)]) == ["B (1)"]
    assert format_sheet([]) == []


def test_minimum_is_inclusive():
    bins = [Bin("F", 2), Bin("D", 4), Bin("E", 1)]
    assert pick_order(bins, minimum=2) == [Bin("D", 4), Bin("F", 2)]


def test_labels_may_have_several_sections():
    bins = [Bin("C3D1", 2), Bin("C2D5", 1)]
    assert format_sheet(bins) == ["C2D5 (1)", "C3D1 (2)"]
