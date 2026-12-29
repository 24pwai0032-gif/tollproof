"""The linter must keep refusing code that docs/SECURITY.md bans.

A linter only sees the names that are written in the code. The Phase 1 test that runs `scan`
with the network switched off is the stronger check.
"""

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]


def lint(code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "ruff", "check", "--output-format=concise"]
        + ["--stdin-filename", "src/tollgate_ai/example.py", "-"],
        input=code,
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


@pytest.mark.parametrize(
    ("code", "rule"),
    [
        ("import subprocess\nsubprocess.run('ls', shell=True)\n", "S602"),
        ("import pickle\npickle.loads(b'')\n", "S301"),
        ("import yaml\nyaml.load('a: 1')\n", "S506"),
        ("import socket\nsocket.socket()\n", "TID251"),
        ("import urllib.request\nurllib.request.urlopen('https://example.com')\n", "TID251"),
        ("import requests\nrequests.get('https://example.com', timeout=1)\n", "TID251"),
        # These passed until the review of Phase 0 found them.
        ("import pickle\npickle.dumps(42)\n", "TID251"),
        ("from pickle import dumps\ndumps(42)\n", "TID251"),
        ("import yaml\nyaml.full_load('a: 1')\n", "TID251"),
        ("import yaml\nyaml.unsafe_load('a: 1')\n", "TID251"),
        ("import asyncio\nasyncio.open_connection('example.com', 80)\n", "TID251"),
        ("import asyncio\nasyncio.start_server(print, 'localhost', 80)\n", "TID251"),
        ("import http.server\nhttp.server.HTTPServer(('', 80), None)\n", "TID251"),
        ("import socketserver\nsocketserver.TCPServer(('', 80), None)\n", "TID251"),
        ("import webbrowser\nwebbrowser.open('https://example.com')\n", "TID251"),
        ("import xmlrpc.client\nxmlrpc.client.ServerProxy('https://example.com')\n", "TID251"),
        ("import imaplib\nimaplib.IMAP4('example.com')\n", "TID251"),
        ("import poplib\npoplib.POP3('example.com')\n", "TID251"),
    ],
)
def test_linter_refuses_banned_code(code: str, rule: str) -> None:
    result = lint(code)
    assert result.returncode == 1, result.stderr
    assert f" {rule} " in result.stdout


def test_linter_accepts_ordinary_code() -> None:
    """Without this, the tests above would also pass if the linter refused everything."""
    result = lint("import asyncio\nimport json\n\nasyncio.run(json.loads('1'))\n")
    assert result.returncode == 0, result.stdout + result.stderr
