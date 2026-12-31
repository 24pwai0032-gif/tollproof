from dataclasses import dataclass

from notice_text import render


@dataclass(frozen=True)
class Notice:
    subject: str
    body: str

    def lines(self, fields: dict[str, str]) -> list[str]:
        """Prepare the heading and text for the notice board."""
        return [render(self.subject, fields), render(self.body, fields)]
