from receipt import Line
from vouchers import net_total, split_discount


def test_largest_remainder_can_belong_to_the_cheapest_line():
    lines = [Line("pie", 5), Line("roll", 2), Line("soup", 4)]
    assert split_discount(lines, 5) == [2, 1, 2]
    assert net_total(lines, 5) == 6


def test_tie_breaks_by_receipt_order():
    lines = [Line("z", 50), Line("a", 25, 2), Line("b", 50)]
    shares = split_discount(lines, 5)
    assert shares == [2, 2, 1]
    assert all(type(share) is int for share in shares)


def test_no_cent_for_free_item():
    lines = [Line("card", 0), Line("pen", 3, 2), Line("tape", 2)]
    assert split_discount(lines, 3) == [0, 2, 1]


def test_nearly_equal_fractions_at_large_prices():
    price = 10**18
    lines = [Line("A", price), Line("B", price + 1)]
    assert split_discount(lines, 1) == [0, 1]
