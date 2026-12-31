from dataclasses import dataclass


@dataclass(frozen=True)
class Attendee:
    name: str
    team: str

    def label(self) -> str:
        if not self.team:
            return self.name
        return f"{self.name} [{self.team}]"


def badge_sheet(guests: list[Attendee]) -> list[str]:
    return [guest.label() for guest in guests]
