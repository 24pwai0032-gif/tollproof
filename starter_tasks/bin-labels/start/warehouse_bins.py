from dataclasses import dataclass


@dataclass(frozen=True)
class Bin:
    label: str
    units: int

    def __post_init__(self):
        if self.units < 0:
            raise ValueError("Negative stock")

    def display(self) -> str:
        return f"{self.label} ({self.units})"
