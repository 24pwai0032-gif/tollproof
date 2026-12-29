"""The linter must keep refusing code that docs/SECURITY.md bans."""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


@pytest.mark.parametrize(
    ("code", "rule"),
    [
        ("import subprocess\nsubprocess.run('ls', shell=True)\n", "S602"),
        ("import pickle\npickle.loads(b'')\n", "S301"),
        ("import yaml\nyaml.load('a: 1')\n", "S506"),
        ("import socket\nsocket.socket()\n", "TID251"),
        ("import urllib.request\nurllib.request.urlopen('https://example.com')\n", "TID251"),
        ("import requests\nrequests.get('https://example.com', timeout=1)\n", "TID251"),
    ],
)
def test_linter_refuses_banned_code(code: str, rule: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--output-format=concise"]
        + ["--stdin-filename", "src/tollgate_ai/example.py", "-"],
        input=code,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 1, result.stderr
    assert f" {rule} " in result.stdout
