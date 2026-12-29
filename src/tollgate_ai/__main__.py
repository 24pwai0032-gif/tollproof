"""Lets `python -m tollgate_ai` work where Windows blocks the `tollgate.exe` launcher."""

from tollgate_ai.cli import app

app(prog_name="tollgate")
