from pick_sheet import format_sheet, pick_order
from warehouse_bins import Bin


def test_numeric_aisles_and_shelves():
    bins = [Bin(label, 1) for label in ["B10Z", "B2J11", "B2J3", "B2", "B10A"]]
    assert [b.label for b in pick_order(bins)] == ["B2", "B2J3", "B2J11", "B10A", "B10Z"]


def test_equal_labels_keep_order_and_spelling():
    bins = [Bin("p7", 3), Bin("P007", 4), Bin("P7", 1), Bin("p07", 2)]
    assert format_sheet(bins) == ["p7 (3)", "P007 (4)", "P7 (1)", "p07 (2)"]


def test_compare_every_letter_run():
    bins = [Bin(code, 1) for code in ["D3Z", "d3a", "d3b", "CA", "c"]]
    assert [b.label for b in pick_order(bins)] == ["c", "CA", "d3a", "d3b", "D3Z"]


def test_numeric_ties_continue_to_next_run():
    bins = [Bin("K001B", 5), Bin("K1A", 2), Bin("K1", 0), Bin("K01A", 1)]
    assert pick_order(bins, minimum=2) == [Bin("K1A", 2), Bin("K001B", 5)]
