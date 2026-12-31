from pick_list import Pick


class Stockroom:
    def __init__(self, counts: dict[str, int]):
        if any(count < 0 for count in counts.values()):
            raise ValueError("Negative stock")
        self._counts = counts.copy()

    def remaining(self) -> dict[str, int]:
        return self._counts.copy()

    def reserve(self, picks: list[Pick]) -> bool:
        """Return whether this order can go to the packing desk."""
        for pick in picks:
            available = self._counts.get(pick.item, 0)
            if pick.quantity > available:
                return False
            self._counts[pick.item] = available - pick.quantity
        return True
