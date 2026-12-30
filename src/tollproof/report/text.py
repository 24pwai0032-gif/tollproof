"""Small pieces of text that every report needs."""

WIDTH = 78


def count(number: int, one: str, more: str = "") -> str:
    return f"{number:,} {one if number == 1 else more or one + 's'}"


def money(dollars: float, without_price: bool = False) -> str:
    """An unknown price must never look like $0.00. `>$0.40` means that we only know a part."""
    if without_price:
        cents = int(100 * dollars)  # rounded down, because more than that was paid for sure
        return f">${cents / 100:,.2f}" if cents > 0 else "unknown"
    return "<$0.01" if 0 < dollars < 0.005 else f"${max(dollars, 0.0):,.2f}"
