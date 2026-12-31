from pathlib import Path

from badges import Attendee


def read_roster(path: Path) -> list[Attendee]:
    """Read a UTF-8 registration export in badge order."""
    text = path.read_text(encoding="utf-8")
    rows = [line.split(",") for line in text.splitlines() if line.strip()]
    if not rows or rows[0] != ["name", "team"]:
        raise ValueError("Expected a name,team header")

    guests = []
    for row in rows[1:]:
        if len(row) != 2:
            raise ValueError("Expected two fields")
        name, team = row
        guests.append(Attendee(name.strip(), team.strip()))
    return guests
