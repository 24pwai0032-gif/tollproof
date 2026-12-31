from dataclasses import dataclass


@dataclass(frozen=True)
class Span:
    """Minutes from midnight on one day."""

    start: int
    end: int

    def __post_init__(self):
        if not 0 <= self.start < self.end <= 1440:
            raise ValueError("Invalid time span")
