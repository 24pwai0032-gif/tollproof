from dataclasses import dataclass


@dataclass(frozen=True)
class Line:
    name: str
    unit_cents: int
    quantity: int = 1

    def __post_init__(self):
        if self.unit_cents < 0 or self.quantity < 1:
            raise ValueError("Invalid receipt line")

    @property
    def price(self) -> int:
        return self.unit_cents * self.quantity
