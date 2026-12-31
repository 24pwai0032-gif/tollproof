import re

_TOKEN = re.compile(r"{{|}}|{([a-z_]+)}")


def render(template: str, fields: dict[str, str]) -> str:
    """Fill in known fields in a notice, preserving the rest of the text."""

    def expand(match: re.Match[str]) -> str:
        key = match.group(1)
        if key is None:
            return match[0][0]
        return fields.get(key, match[0])

    return _TOKEN.sub(expand, template)
