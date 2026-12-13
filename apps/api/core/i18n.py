"""The language of the API's own sentences.

The web app sends the language a person reads the screens in as
`Accept-Language` (apps/web/lib/api.ts). This module reads it once per request
and lets any code ask for a sentence in that language:

    tr("This quote was declined, so there is nothing to invoice.")
    tr("Invoice {number} was already made.", number=doc.number)

English is the source text and stays the default, so every test and every
client that sends no language sees exactly the sentences it always did. A
sentence with no German entry is returned in English: a missing translation
never becomes a missing message.

The German catalogue (`core/messages/de.json`) maps the English template to
the German one. The German is written without "Sie" or "du" (infinitives and
passive: "Stattdessen eine neue Version erstellen."), so one wording serves
both forms of address and the API does not need to know which one a person
chose.

Two ways in, because sentences reach a person in two ways:

- `tr(template, **params)` where the code builds the sentence itself.
- `translate(text)` for a sentence that is already built (an f-string raised
  deep in a service): the catalogue entry is matched against the finished text
  and its `{placeholders}` take whatever stood in their place. The error
  handler in `main.py` does this for every HTTP error's `detail`, and
  `localised` does it for a function that returns a sentence.
"""

from __future__ import annotations

import functools
import json
import re
from contextvars import ContextVar
from pathlib import Path
from typing import Callable, Optional, TypeVar

SUPPORTED = ("en", "de")
DEFAULT = "en"

_language: ContextVar[str] = ContextVar("api_language", default=DEFAULT)


def current_language() -> str:
    return _language.get()


def set_language(language: str) -> object:
    """Set the language for the current request; returns a token for `reset`."""
    return _language.set(language if language in SUPPORTED else DEFAULT)


def reset_language(token: object) -> None:
    _language.reset(token)  # type: ignore[arg-type]


def parse_accept_language(header: Optional[str]) -> str:
    """The best supported language in an `Accept-Language` header, else English.

    Honours q-values ("de;q=0.5, en;q=0.9" is English) and region tags
    ("de-AT" is German). Anything it cannot read is English.
    """
    if not header:
        return DEFAULT
    best, best_q = DEFAULT, -1.0
    for position, part in enumerate(header.split(",")):
        tag, _, rest = part.strip().partition(";")
        primary = tag.strip().lower().split("-")[0]
        if primary not in SUPPORTED:
            continue
        q = 1.0
        rest = rest.strip()
        if rest.startswith("q="):
            try:
                q = float(rest[2:])
            except ValueError:
                q = 0.0
        # Earlier entries win a tie; a q of 0 means "not acceptable".
        if q > 0 and q > best_q:
            best, best_q = primary, q
    return best


# ─── The catalogue ───────────────────────────────────────────────────────────

_CATALOGUE_DIR = Path(__file__).parent / "messages"
_PLACEHOLDER = re.compile(r"\{(\w+)\}")


@functools.lru_cache(maxsize=None)
def _load(language: str) -> dict:
    path = _CATALOGUE_DIR / f"{language}.json"
    if not path.exists():
        return {"messages": {}, "words": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"messages": data.get("messages", {}), "words": data.get("words", {})}


@functools.lru_cache(maxsize=None)
def _patterns(language: str) -> tuple:
    """Entries with placeholders as (regex, template, german), most literal text
    first, so the most specific sentence wins when two could match."""
    compiled = []
    for template, german in _load(language)["messages"].items():
        if not _PLACEHOLDER.search(template):
            continue
        regex = ""
        position = 0
        for match in _PLACEHOLDER.finditer(template):
            regex += re.escape(template[position : match.start()])
            regex += f"(?P<{match.group(1)}>.+?)"
            position = match.end()
        regex += re.escape(template[position:])
        compiled.append((re.compile(f"^{regex}$", re.DOTALL), template, german))
    # The most literal text first: "{say} is listed twice for this person" must be tried
    # before "{say} is listed twice for {device_name}", which would also match it.
    compiled.sort(key=lambda entry: len(_PLACEHOLDER.sub("", entry[1])), reverse=True)
    return tuple(compiled)


def _fill(german: str, params: dict, language: str) -> str:
    words = _load(language)["words"]
    shown = {key: words.get(str(value), value) for key, value in params.items()}
    return german.format(**shown)


def tr(template: str, **params) -> str:
    """`template` in the request's language, its placeholders filled from `params`."""
    language = current_language()
    if language != DEFAULT:
        german = _load(language)["messages"].get(template)
        if german is not None:
            return _fill(german, params, language)
    return template.format(**params) if params else template


def translate(text: str) -> str:
    """A finished sentence in the request's language, if the catalogue knows it."""
    language = current_language()
    if language == DEFAULT or not isinstance(text, str) or not text:
        return text
    exact = _load(language)["messages"].get(text)
    if exact is not None and not _PLACEHOLDER.search(text):
        return exact
    for regex, _template, german in _patterns(language):
        found = regex.match(text)
        if found:
            return _fill(german, found.groupdict(), language)
    return text


F = TypeVar("F", bound=Callable)


def localised(function: F) -> F:
    """A function that returns a sentence (or None) returns it in the request's language."""

    @functools.wraps(function)
    def wrapper(*args, **kwargs):
        result = function(*args, **kwargs)
        return translate(result) if isinstance(result, str) else result

    return wrapper  # type: ignore[return-value]


class LanguageMiddleware:
    """Reads `Accept-Language` into the request's language.

    A plain ASGI middleware rather than a `BaseHTTPMiddleware`: it must set the
    context variable in the task that then runs the whole request, endpoints in
    the thread pool included, and it must reset it afterwards.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        header = None
        for name, value in scope.get("headers", []):
            if name == b"accept-language":
                header = value.decode("latin-1")
                break
        token = set_language(parse_accept_language(header))
        try:
            await self.app(scope, receive, send)
        finally:
            reset_language(token)
