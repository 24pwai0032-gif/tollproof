"""Lets `python -m tollproof` work where Windows blocks the `tollproof.exe` launcher."""

from tollproof.cli import app

app(prog_name="tollproof")
