"""A block's title: automatic or manual, never overwritten once manual (D167).

Every block has ``title = {text, source}``. With ``source = "auto"`` the
title comes from the data the block is bound to (in D1 the sample data; from
C1 the production), and a refresh replaces it. The moment a person edits it,
``source`` becomes ``"manual"`` and no refresh touches it again — a producer
who renamed "Contacts" to "Crew list" must not find it renamed back by the
next data change. "Reset to automatic" is the only way back.
"""

from __future__ import annotations


def edited(title: dict, text: str) -> dict:
    """What a person typing a title makes of it."""
    return {"text": text, "source": "manual"}


def refreshed(title: dict, automatic: str | None) -> dict:
    """What a data refresh makes of it: a manual title is left alone."""
    title = title or {}
    if title.get("source") == "manual":
        return {"text": title.get("text") or "", "source": "manual"}
    return {"text": automatic or "", "source": "auto"}


def reset(title: dict, automatic: str | None) -> dict:
    """"Reset to automatic"."""
    return {"text": automatic or "", "source": "auto"}


def effective(title: dict, automatic: str | None) -> str:
    """The text printed."""
    return refreshed(title, automatic)["text"]
