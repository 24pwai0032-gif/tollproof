import re

from warehouse_bins import Bin


def _label_key(item: Bin) -> list[str | int]:
    parts = re.findall(r"[a-z]+|[0-9]+", item.label.lower())
    return [int(part) if part.isdigit() else part for part in parts]


def pick_order(bins: list[Bin], minimum: int = 1) -> list[Bin]:
    """Return the bins with enough stock in the order a picker visits them."""
    if minimum < 1:
        raise ValueError("Minimum must be positive")

    ready = [item for item in bins if item.units >= minimum]
    return sorted(ready, key=_label_key)


def format_sheet(bins: list[Bin]) -> list[str]:
    return [item.display() for item in pick_order(bins)]
