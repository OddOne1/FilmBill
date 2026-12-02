"""An item's name in two languages, and which one is shown (UI-2).

**English is required, German is optional** — unless the company switched
German on (`companies.item_name_languages = "en+de"`), then a new item needs
both. Decided with Mathias on 2026-12-01: "both need to be in the system
unless the user only has English selected".

**One display rule, here and nowhere else**: a German document or a German
interface shows the German name, falling back to the English one when there
is none; everything else shows the English name. FilmBill's interface is
English today (`INTERFACE_LANGUAGE`); translating the interface is a later
slice, and when it lands only that constant becomes a per-user value.

The same pair and the same rule apply to a unit's label (`units.label_en`
required, `units.label_de` optional), because units had the same pair with
the same "German required" history.

Nothing here commits, and nothing here rewrites a stored name: changing the
company setting changes which names are REQUIRED on the next save, never
the names already there.
"""

from typing import Optional

from sqlalchemy import func

#: The two values of `companies.item_name_languages`.
ENGLISH_ONLY = "en"
ENGLISH_AND_GERMAN = "en+de"
SETTINGS = (ENGLISH_ONLY, ENGLISH_AND_GERMAN)

#: What the screens are written in. English until interface translation
#: exists; documents carry their own language.
INTERFACE_LANGUAGE = "en"


def _clean(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    text = value.strip()
    return text or None


def is_german(language: Optional[str]) -> bool:
    return (language or "").strip().lower().startswith("de")


def display_name(name_en: Optional[str], name_de: Optional[str], language: Optional[str] = INTERFACE_LANGUAGE) -> str:
    """The name to show in `language` (`"de"`, `"en"`, `"de-AT"` …).

    German → the German name if there is one, else the English one.
    Anything else → the English one. Never empty while either name exists.
    """
    german = _clean(name_de)
    english = _clean(name_en)
    if is_german(language) and german:
        return german
    return english or german or ""


def item_name(item, language: Optional[str] = INTERFACE_LANGUAGE) -> str:
    return display_name(item.name_en, item.name_de, language)


def unit_label(unit, language: Optional[str] = INTERFACE_LANGUAGE) -> str:
    return display_name(unit.label_en, unit.label_de, language)


def display_name_sql(name_en_column, name_de_column, language: Optional[str] = INTERFACE_LANGUAGE):
    """The same rule as a SQL expression, for sorting by what is shown."""
    if is_german(language):
        return func.coalesce(func.nullif(func.btrim(name_de_column), ""), name_en_column)
    return name_en_column


def german_required(setting: Optional[str]) -> bool:
    return (setting or ENGLISH_ONLY) == ENGLISH_AND_GERMAN


def check_names(
    name_en: Optional[str],
    name_de: Optional[str],
    *,
    setting: Optional[str],
    had_german: bool = True,
    subject: str = "the item",
) -> Optional[str]:
    """None when the pair may be saved, else the sentence why not.

    `had_german` is False for an existing row that never had a German name:
    such a row stays valid after the company switched German on (it is
    listed under "German name missing", not blocked). A NEW row passes
    `had_german=True`, so German is required for it under `en+de`.
    """
    if not _clean(name_en):
        return f"Give {subject} an English name."
    if german_required(setting) and had_german and not _clean(name_de):
        return (
            f"Your company names items in German too. Give {subject} a German name, "
            "or switch German off under Settings → Company."
        )
    return None


def clean(value: Optional[str]) -> Optional[str]:
    """Trimmed, empty → None. What is stored."""
    return _clean(value)
