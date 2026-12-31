from receipt import Line


def split_discount(lines: list[Line], cents: int) -> list[int]:
    """Return one discount for each receipt line."""
    total = sum(line.price for line in lines)
    if not 0 <= cents <= total:
        raise ValueError("Coupon outside receipt total")
    if total == 0:
        return [0] * len(lines)

    parts = [divmod(line.price * cents, total) for line in lines]
    amounts = [whole for whole, _ in parts]
    left = cents - sum(amounts)
    order = sorted(range(len(lines)), key=lambda i: parts[i][1], reverse=True)
    for index in order[:left]:
        amounts[index] += 1
    return amounts


def net_total(lines: list[Line], cents: int) -> int:
    discounts = split_discount(lines, cents)
    return sum(line.price for line in lines) - sum(discounts)
