"""Gotenberg may load the page and data: URIs, and nothing else (D168).

The flag names come from `gotenberg --help` of the pinned image (8.40.0), not
from memory. What they do was observed, not assumed: a page asking for an
``<img>``, a ``<link>``, an ``<iframe>`` and a CSS ``url()`` on another
container was rendered by an unrestricted Gotenberg — the other container's
log showed all four requests — and by one with these flags — no request, and
four "does not match the expression from the allowed list" lines in
Gotenberg's log. (D1 report, Step 0.)

What these tests hold in place:

* every compose file starts Gotenberg with the same restricting flags;
* CI's Gotenberg — the one the real-PDF tests run against — has exactly the
  same flags, so CI cannot be kinder than the server (rule 17b);
* the two expressions, read as regular expressions, let the page Gotenberg
  writes to /tmp and data: URIs through and stop the addresses that matter.
"""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parents[3]
COMPOSE_FILES = ("docker-compose.dev.yml", "docker-compose.prod.yml", "docker-compose.server-test.yml")
IMAGE = "gotenberg/gotenberg:8.40.0"

ALLOW = "^(file:///tmp/.*|data:.*)"
DENY = "^(?!(file:///tmp/|data:)).*"
REQUIRED = (
    f"--chromium-allow-list={ALLOW}",
    f"--chromium-deny-list={DENY}",
    "--chromium-disable-javascript=true",
    "--api-disable-download-from",
    "--webhook-disable",
)


def _compose_command(name: str) -> list[str]:
    data = yaml.safe_load((REPO / name).read_text())
    service = data["services"]["gotenberg"]
    assert service["image"] == IMAGE
    return [str(part) for part in service["command"]]


@pytest.mark.parametrize("name", COMPOSE_FILES)
def test_every_compose_file_restricts_what_chromium_may_load(name):
    command = _compose_command(name)
    assert command[0] == "gotenberg"
    for flag in REQUIRED:
        assert flag in command, f"{name}: Gotenberg is missing {flag}"
    assert "--chromium-disable-javascript=false" not in command


def _ci_gotenberg_command() -> list[str]:
    workflow = yaml.safe_load((REPO / ".github" / "workflows" / "ci.yml").read_text())
    for step in workflow["jobs"]["api-tests"]["steps"]:
        if step.get("name") == "Start Gotenberg":
            first = step["run"].split("for attempt")[0]
            return shlex.split(first.replace("\\\n", " "))
    raise AssertionError("ci.yml has no 'Start Gotenberg' step in the api-tests job")


def test_ci_runs_the_same_gotenberg_as_the_compose_files():
    ci = _ci_gotenberg_command()
    assert IMAGE in ci
    flags = ci[ci.index(IMAGE) + 2:]  # after the image and the `gotenberg` binary
    compose = _compose_command("docker-compose.server-test.yml")[1:]
    assert sorted(flags) == sorted(compose)


@pytest.mark.parametrize(
    "url, allowed",
    [
        ("file:///tmp/2f1c3a/index.html", True),
        ("data:image/png;base64,iVBORw0KGgo=", True),
        ("data:font/woff2;base64,d09GMgABAAAA", True),
        ("http://169.254.169.254/latest/meta-data/", False),
        ("http://filmbill-v2-api:8000/health", False),
        ("http://postgres:5432/", False),
        ("https://evil.example/x.css", False),
        ("file:///etc/passwd", False),
        ("about:blank", False),
    ],
)
def test_the_expressions_let_through_only_the_page_and_data(url, allowed):
    """Gotenberg applies both: a URL must match the allow-list and must not
    match the deny-list. Python's `re` reads these two expressions the same
    way Gotenberg's engine does (anchors, a group, a negative lookahead)."""
    passes = re.search(ALLOW, url) is not None and re.search(DENY, url) is None
    assert passes is allowed
