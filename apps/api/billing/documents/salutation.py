"""The greeting a letter opens with, from the person it is made out to.

Pure. An organisation, or a person with no form of address recorded, gets the
general greeting. The comma is the template's, not the greeting's.
"""

from __future__ import annotations

from typing import Optional

#: `mr` / `ms` greet by surname; `neutral` greets by full name without either.
FORMS = ("mr", "ms", "neutral")

_GENERAL = {"de": "Sehr geehrte Damen und Herren", "en": "Dear Sir or Madam"}
_BY_SURNAME = {
    ("de", "mr"): "Sehr geehrter Herr",
    ("de", "ms"): "Sehr geehrte Frau",
}
_TITLE_EN = {"mr": "Mr", "ms": "Ms"}
_NEUTRAL = {"de": "Guten Tag", "en": "Dear"}


def greeting(person: Optional[dict], language: Optional[str]) -> str:
    lang = "en" if (language or "").lower().startswith("en") else "de"
    person = person or {}
    form = person.get("salutation")
    first = (person.get("first_name") or "").strip()
    last = (person.get("last_name") or "").strip()
    full = " ".join(p for p in (first, last) if p) or (person.get("name") or "").strip()
    if form not in FORMS or not full:
        return _GENERAL[lang]
    title = (person.get("title") or "").strip()
    if form == "neutral":
        return " ".join(p for p in (_NEUTRAL[lang], title, full) if p)
    surname = last or full
    if lang == "en":
        # English uses an academic title in place of Mr or Ms.
        return f"Dear {title or _TITLE_EN[form]} {surname}"
    return " ".join(p for p in (_BY_SURNAME[(lang, form)], title, surname) if p)
