"""What changed between two releases of a call sheet, in plain sentences (C1).

`diff_snapshots(old, new)` compares two RESOLVED documents — what was
printed, not what was stored — so a call time that moved because somebody
changed the strip shows up exactly like one typed on the sheet.

* **Crew tables** by person (the row's `key`): added, removed, call or wrap
  changed, position changed.
* **Schedule rows** by row id: added, removed, time changed, text changed.
* **Every other block**: changed or not.
* A block that is new, or gone, says so.

One sentence per block that changed, in the new layout's reading order, then
the removed blocks. The sentences are for the people in the app (whose
interface is English), so they are English whatever the sheet's language;
the dates in them follow the sheet's language.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any, Optional

from ..model import walk
from .labels import fmt_date

CREW_TYPES = ("crew_table",)
SCHEDULE_TYPES = ("schedule",)


def _blocks(snapshot: Optional[dict]) -> list[dict]:
    if not snapshot:
        return []
    return [block for block, _level, _parent in walk(snapshot.get("rows") or [])]


def _label(block: dict, data: dict, language: Optional[str]) -> str:
    title = ""
    given = block.get("title") or {}
    if given.get("source") == "manual" and (given.get("text") or "").strip():
        title = given["text"].strip()
    else:
        title = (data.get("title") or "").strip()
    if not title:
        title = str(block.get("type") or "Block").replace("_", " ").capitalize()
    day = data.get("day")
    if day and block.get("type") != "container":
        try:
            title = f"{title} ({fmt_date(date.fromisoformat(day), language, short=True)})"
        except ValueError:
            pass
    return title


def _t(value: Optional[str]) -> str:
    return value or "TBD"


def _people(data: dict) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for group in data.get("groups") or []:
        for row in group.get("rows") or []:
            key = str(row.get("key") or row.get("name") or "")
            if key and key not in out:
                out[key] = row
    return out


def _crew_changes(old: dict, new: dict) -> list[str]:
    before, after = _people(old), _people(new)
    parts: list[str] = []
    for key, row in after.items():
        if key not in before:
            parts.append(f"{row.get('name') or 'Somebody'} added")
    for key, row in before.items():
        if key not in after:
            parts.append(f"{row.get('name') or 'Somebody'} removed")
    for key, row in after.items():
        if key not in before:
            continue
        was = before[key]
        name = row.get("name") or was.get("name") or "Somebody"
        for field, word in (("call", "call"), ("wrap", "wrap")):
            if (was.get(field) or None) != (row.get(field) or None):
                parts.append(f"{name}'s {word} changed {_t(was.get(field))} → {_t(row.get(field))}")
        if (was.get("position") or "") != (row.get("position") or ""):
            parts.append(f"{name}'s position changed {was.get('position') or '—'} → {row.get('position') or '—'}")
        if (was.get("group") or "") != (row.get("group") or ""):
            parts.append(f"{name} moved to {row.get('group') or '—'}")
    return parts


def _row_text(row: dict) -> str:
    return " · ".join(str(row.get(k) or "").strip() for k in ("activity", "place", "notes") if str(row.get(k) or "").strip())


def _schedule_changes(old: dict, new: dict) -> list[str]:
    before = {str(r.get("id")): r for r in old.get("rows") or [] if r.get("id")}
    after = {str(r.get("id")): r for r in new.get("rows") or [] if r.get("id")}
    parts: list[str] = []
    for key, row in after.items():
        if key not in before:
            parts.append(f"{_t(row.get('time'))} {_row_text(row) or 'row'} added")
    for key, row in before.items():
        if key not in after:
            parts.append(f"{_t(row.get('time'))} {_row_text(row) or 'row'} removed")
    for key, row in after.items():
        if key not in before:
            continue
        was = before[key]
        what = _row_text(row) or _row_text(was) or "a row"
        if (was.get("time") or None) != (row.get("time") or None):
            parts.append(f"“{what}” time changed {_t(was.get('time'))} → {_t(row.get('time'))}")
        if _row_text(was) != _row_text(row):
            parts.append(f"“{_row_text(was) or 'a row'}” changed to “{_row_text(row) or 'an empty row'}”")
    return parts


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def diff_blocks(old: Optional[dict], new: Optional[dict]) -> list[tuple[str, str]]:
    """`(block id, sentence)` for every block that changed from `old` to
    `new`, so the editor can mark the block the sentence is about; `[]` when
    nothing did, and `[]` when there is no `old` (the first release)."""
    if not old or not new:
        return []
    old_data: dict = old.get("data") or {}
    new_data: dict = new.get("data") or {}
    old_blocks = {b.get("id"): b for b in _blocks(old)}
    new_blocks = _blocks(new)
    language = new.get("language")
    sentences: list[tuple[str, str]] = []
    for block in new_blocks:
        block_id = block.get("id")
        if block.get("type") == "container":
            # A container's own data is only its title; its children speak for it.
            if block_id not in old_blocks:
                sentences.append((block_id, f"{_label(block, new_data.get(block_id) or {}, language)} added."))
            continue
        data = new_data.get(block_id) or {}
        label = _label(block, data, language)
        if block_id not in old_blocks:
            sentences.append((block_id, f"{label} added."))
            continue
        was = old_data.get(block_id) or {}
        if block.get("type") in CREW_TYPES:
            parts = _crew_changes(was, data)
        elif block.get("type") in SCHEDULE_TYPES:
            parts = _schedule_changes(was, data)
        else:
            settings_same = _same((old_blocks[block_id] or {}).get("settings"), block.get("settings"))
            if block.get("type") == "weather":
                # A newer forecast that says the same is not a change.
                was, now = ({k: v for k, v in d.items() if k != "as_of"} for d in (was, data))
            else:
                now = data
            parts = [] if (_same(was, now) and settings_same) else ["changed"]
        if parts == ["changed"]:
            sentences.append((block_id, f"{label} changed."))
        elif parts:
            sentences.append((block_id, f"{label}: " + "; ".join(parts) + "."))
    new_ids = {b.get("id") for b in new_blocks}
    for block_id, block in old_blocks.items():
        if block_id not in new_ids:
            sentences.append((block_id, f"{_label(block, old_data.get(block_id) or {}, old.get('language'))} removed."))
    return sentences


def diff_snapshots(old: Optional[dict], new: Optional[dict]) -> list[str]:
    """Plain sentences for what changed from `old` to `new`."""
    return [sentence for _block_id, sentence in diff_blocks(old, new)]
