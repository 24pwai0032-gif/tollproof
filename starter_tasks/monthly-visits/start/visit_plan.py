from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class VisitPlan:
    first: date
    count: int

    def __post_init__(self):
        if self.count < 0:
            raise ValueError("Visit count cannot be negative")
