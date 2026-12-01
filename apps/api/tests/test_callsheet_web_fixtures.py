"""The call sheet screens' test fixtures are the API's real answers (C1).

The web tests (`apps/web/components/callsheet/__tests__/`) stub `@/lib/api`,
so what they prove is only as good as the answers they are handed (rule
17b). These are not written by hand: each is what the real route returned
for the world of `test_call_sheets_api.py` (five people on a strip, a
location with a position, a hotel, an unverified hospital), through the real
resolver, saved as JSON. This test asks the routes again and compares, so a
change to a response's shape, a warning or a change sentence fails HERE, by
name, instead of leaving the web suite green against an API that is gone.

Ids and times differ on every run, so both sides are normalised the same
way: every UUID becomes a stable placeholder in the order it first appears,
every timestamp one fixed instant, the PDF's hash and size fixed numbers.
The preview's HTML is not stored (it is ~400 kB of fonts); the web tests use
their own marked page for it.

To regenerate after a deliberate change:

    REGEN_WEB_FIXTURES=1 python -m pytest apps/api/tests/test_callsheet_web_fixtures.py

and commit the JSON with the change.
"""

from __future__ import annotations

import json
import os
import re
from datetime import time
from pathlib import Path

from .test_call_sheets_api import _h, gotenberg_stub, s3, world  # noqa: F401 - fixtures

FIXTURES = Path(__file__).resolve().parents[2] / "web" / "components" / "callsheet" / "__tests__" / "fixtures" / "api.json"

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})?")
RELEASED = re.compile(r"released \d{1,2} [A-Z][a-z]+ \d{4}, \d{2}:\d{2}")


def _normalise(answers: dict) -> dict:
    text = json.dumps(answers, sort_keys=True, ensure_ascii=False)
    mapping: dict[str, str] = {}

    def stable(match: re.Match) -> str:
        value = match.group(0)
        if value not in mapping:
            mapping[value] = f"00000000-0000-4000-8000-{len(mapping) + 1:012d}"
        return mapping[value]

    text = UUID.sub(stable, text)
    text = STAMP.sub("2026-07-01T10:00:00Z", text)
    text = RELEASED.sub("released 1 July 2026, 12:00", text)
    out = json.loads(text)

    def fix(node):
        if isinstance(node, dict):
            for key in list(node):
                if key == "pdf_sha256":
                    node[key] = "0" * 64
                elif key == "pdf_bytes":
                    node[key] = 1000
                else:
                    fix(node[key])
        elif isinstance(node, list):
            for item in node:
                fix(item)

    fix(out)
    return out


def _answers(client, world) -> dict:
    created = client.post(
        f"/projects/{world['project'].id}/call-sheets",
        headers=_h(world),
        json={"block_id": str(world["strip"].id), "language": "en", "days": ["2026-07-14", "2026-07-15"]},
    )
    assert created.status_code == 201, created.text
    sheet_id = created.json()["id"]
    resolved = client.get(f"/call-sheets/{sheet_id}/resolved", headers=_h(world)).json()
    anna = str(world["crew"]["Anna Berger"].id)
    overridden = client.post(
        f"/call-sheets/{sheet_id}/overrides", headers=_h(world),
        json={"block_id": "crew-2026-07-14", "key": anna, "field": "call", "value": "06:45"},
    )
    assert overridden.status_code == 200, overridden.text
    resolved_overridden = client.get(f"/call-sheets/{sheet_id}/resolved", headers=_h(world)).json()
    released = client.post(f"/call-sheets/{sheet_id}/release", headers=_h(world), json={"note": "First version"})
    assert released.status_code == 201, released.text
    world["ben_day1"].call_time = time(7, 0)
    world["assignments"]["Clara Wagner"].status = "booked"
    world["db"].commit()
    changes = client.get(f"/call-sheets/{sheet_id}/changes", headers=_h(world)).json()
    client.post(
        f"/call-sheets/{sheet_id}/revisions/1/mark-sent", headers=_h(world),
        json={"via": "whatsapp", "recipients": "Crew group", "note": None},
    )
    calendar = client.get(f"/projects/{world['project'].id}/calendar", headers=_h(world)).json()
    released_body = released.json()
    released_body.pop("snapshot")
    return {
        "created": created.json(),
        "sheet": client.get(f"/call-sheets/{sheet_id}", headers=_h(world)).json(),
        "resolved": resolved,
        "resolved_overridden": resolved_overridden,
        "released": released_body,
        "changes": changes,
        "changes_none": {"base_revision": None, "sentences": [], "changed_blocks": []},
        "revisions": client.get(f"/call-sheets/{sheet_id}/revisions", headers=_h(world)).json(),
        "events": client.get(f"/call-sheets/{sheet_id}/events", headers=_h(world)).json(),
        "list": client.get(f"/projects/{world['project'].id}/call-sheets", headers=_h(world)).json(),
        "calendar": calendar,
    }


def test_the_web_fixtures_are_the_apis_answers(pg_client, world, s3, gotenberg_stub):  # noqa: F811
    answers = _normalise(_answers(pg_client, world))
    # The answers say what the web tests rely on, so a fixture regenerated
    # from a broken API cannot pass silently.
    assert [r["number"] for r in answers["revisions"]["revisions"]] == [1]
    assert answers["changes"]["sentences"] == [
        "Crew (Tue 14 Jul): Clara Wagner added; Ben Huber's call changed 07:30 → 07:00.",
        "Crew (Wed 15 Jul): Clara Wagner added.",
    ]
    assert any("still scheduled" in w["message"] for w in answers["resolved"]["warnings"])
    if os.environ.get("REGEN_WEB_FIXTURES"):
        FIXTURES.parent.mkdir(parents=True, exist_ok=True)
        FIXTURES.write_text(json.dumps(answers, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    stored = json.loads(FIXTURES.read_text())
    assert stored == answers, "the call sheet web fixtures are stale; regenerate them (see the docstring)"
