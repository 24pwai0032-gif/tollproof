def render(template: str, fields: dict[str, str]) -> str:
    """Fill in known fields in a notice, preserving the rest of the text."""
    text = template
    for key, value in fields.items():
        placeholder = "{" + key + "}"
        text = text.replace(placeholder, value)
    return text
