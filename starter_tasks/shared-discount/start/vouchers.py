from receipt import Line


def split_discount(lines: list[Line], cents: int) -> list[int]:
    """Return one discount for each receipt line."""
    total = sum(line.price for line in lines)
    if not 0 <= cents <= total:
        raise ValueError("Coupon outside receipt total")
    if total == 0:
        return [0] * len(lines)

    return [line.price * cents // total for line in lines]


def net_total(lines: list[Line], cents: int) -> int:
    discounts = split_discount(lines, cents)
    return sum(line.price for line in lines) - sum(discounts)
