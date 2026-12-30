"""Every third-party package our code imports must be declared.

Inherited from FreeFrame, where a whole feature had never once worked:
faster-whisper imported `requests` at module scope without declaring it and
relied on another package to pull it in. That package dropped `requests` in
a later version, so a --no-cache rebuild produced an image where the import
raised, on every attempt, forever — a dependency nobody wrote down being
provided by accident.

This checks our own half of that: a module we import directly has to appear
in requirements.txt, rather than arriving because some other package happens
to want it too. It found botocore and starlette when it was written upstream,
and `requests` — which services/pdf_service.py imports to talk to Gotenberg —
is declared here for the same reason.

Static and stdlib-only, so it runs in the container, in CI, and on a laptop
with none of these packages installed.
"""

import ast
import re
from pathlib import Path

API = Path(__file__).resolve().parents[1]
REPO = API.parents[1]
ROOTS = (API,)

# Top-level stdlib names this codebase actually imports. A allowlist rather
# than sys.stdlib_module_names, which does not exist before 3.10 and would
# make this check silently pass everything on an older interpreter.
STDLIB = {
    "abc", "argparse", "ast", "asyncio", "base64", "binascii", "calendar",
    "collections", "contextlib", "contextvars", "copy", "csv", "dataclasses", "datetime",
    "errno", "fnmatch", "importlib", "sysconfig", "weakref",
    "decimal", "difflib", "email", "enum", "functools", "glob", "gzip",
    "hashlib",
    # `ipaddress`: the CalDAV address guard (CAL2b).
    "ipaddress",
    # `http.server`: the tests' local stand-ins for OpenStreetMap and a
    # short-link host (L1b).
    "hmac", "html", "http", "inspect", "io", "itertools", "json", "logging", "math",
    "mimetypes", "operator", "os", "pathlib", "platform", "posixpath",
    "pprint", "queue", "random", "re", "secrets", "shlex", "shutil", "signal",
    # `socketserver`: the real SMTP server `test_quote_email.py` receives
    # a quote's mail with (Q3).
    "smtplib", "socket", "socketserver", "ssl", "statistics", "string", "struct",
    "subprocess", "sys", "tempfile", "textwrap", "threading", "time",
    "traceback", "types", "typing", "unicodedata", "unittest", "urllib",
    "uuid", "warnings",
    "xml", "zipfile", "zlib",
    # Stdlib since 3.9. The `tzdata` PyPI package in requirements.txt is NOT
    # this module: it is the data zoneinfo reads when the host has no system
    # zone database, and is declared there for that reason.
    "zoneinfo",
}

# Local packages, reached without a relative import in scripts, tests and
# alembic (which runs with `apps/api` on sys.path, so every module there is
# importable by its bare name).
#
# The ones under `apps/api` are DERIVED rather than listed. The hand-written
# list was fine until `models/tax.py` added an alembic-path fallback
# `from core.money import QtyColumn`, at which point this file reported
# `core` as an undeclared PyPI package — a false positive that costs an edit
# here every time the API grows a package. Deriving it means adding
# `billing/` is adding a directory.
LOCAL = {"apps", "packages", "conftest", "utils"}


def _api_packages() -> set:
    import pathlib

    api = pathlib.Path(__file__).resolve().parents[1]
    names = {
        path.name
        for path in api.iterdir()
        if path.is_dir() and not path.name.startswith(("_", "."))
    }
    names |= {
        path.stem
        for path in api.glob("*.py")
        if not path.stem.startswith("_")
    }
    return names


LOCAL |= _api_packages()


def _repo_scripts() -> set:
    """Module names under `scripts/`, which tests import by path.

    Derived rather than listed, so the next repo-local tool a test imports
    needs no edit here. `test_image_references.py` imports
    `scripts/image_references.py` this way, and without this the scanner
    reported it as an undeclared PyPI package called "image-references" — a
    false positive that would have to be silenced one name at a time.
    """
    import pathlib

    scripts = pathlib.Path(__file__).resolve().parents[3] / "scripts"
    return {
        path.stem
        for path in scripts.glob("*.py")
        if not path.stem.startswith("_")
    }


LOCAL |= _repo_scripts()

# import name -> distribution name, where pip's name differs.
ALIAS = {
    "PIL": "pillow",
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "email_validator": "email-validator",
    "jose": "python-jose",
    "multipart": "python-multipart",
    "psycopg2": "psycopg2-binary",
    "pydantic_settings": "pydantic-settings",
    "yaml": "pyyaml",
}


def _declared() -> set:
    text = (API / "requirements.txt").read_text()
    out = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        out.add(re.split(r"[<>=\[;]", line)[0].strip().lower().replace("_", "-"))
    return out


def _imported() -> dict:
    """{distribution name -> the files importing it}."""
    found = {}
    for root in ROOTS:
        for path in root.rglob("*.py"):
            if "__pycache__" in str(path):
                continue
            try:
                tree = ast.parse(path.read_text())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                names = []
                if isinstance(node, ast.Import):
                    names = [a.name.split(".")[0] for a in node.names]
                elif isinstance(node, ast.ImportFrom):
                    # A relative import is always local.
                    if node.level or not node.module:
                        continue
                    names = [node.module.split(".")[0]]
                for name in names:
                    if name in STDLIB or name in LOCAL or name.startswith("_"):
                        continue
                    dist = ALIAS.get(name, name).lower().replace("_", "-")
                    found.setdefault(dist, set()).add(str(path.relative_to(REPO)))
    return found


def test_every_imported_package_is_declared():
    declared = _declared()
    missing = {d: sorted(f)[:3] for d, f in _imported().items() if d not in declared}
    assert not missing, (
        "imported but not in requirements.txt -- these work only for as long "
        f"as another package keeps pulling them in: {missing}"
    )


def test_requests_is_declared():
    """services/pdf_service.py imports it to reach Gotenberg.

    Called out by name because it is the package whose accidental,
    undeclared presence caused the original incident, and because PDF
    rendering is not optional in a billing system.
    """
    assert "requests" in _declared()


def test_nothing_media_related_is_still_declared():
    """The media stack is gone; its dependencies must not linger.

    A leftover pin is not merely dead weight — faster-whisper's own
    dependency chain is what pulled `requests` in by accident in the first
    place, and a stale ceiling on a package nothing imports is a constraint
    on resolution that nobody can explain later.
    """
    declared = _declared()
    for gone in ("faster-whisper", "huggingface-hub", "pillow-avif-plugin"):
        assert gone not in declared, f"{gone} is media-only and should be gone"


if __name__ == "__main__":
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"  PASS  {name}")
            except AssertionError as exc:
                failures += 1
                print(f"  FAIL  {name}: {exc}")
    print("\nOK" if not failures else f"\n{failures} FAILED")
    raise SystemExit(1 if failures else 0)
