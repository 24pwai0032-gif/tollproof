from dataclasses import dataclass


@dataclass(frozen=True)
class Pick:
    item: str
    quantity: int

    def __post_init__(self):
        if self.quantity < 1:
            raise ValueError("A pick needs at least one unit")
