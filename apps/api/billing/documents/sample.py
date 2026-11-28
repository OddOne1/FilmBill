"""Sample data for the editor's preview (D1). Deterministic, fictional.

The preview has to show what a sheet looks like with 5, 10, 25 or 40 people
on it before any real crew is bound (C1 does that). The same size always
gives the same rows, so a preview and its PDF agree and a test can count.
"""

from __future__ import annotations

FIRST = (
    "Anna", "Ben", "Clara", "David", "Eva", "Felix", "Greta", "Hannes", "Ida", "Jonas",
    "Katrin", "Lukas", "Mia", "Noah", "Olivia", "Paul", "Rosa", "Simon", "Tara", "Valentin",
)
LAST = (
    "Berger", "Huber", "Wagner", "Gruber", "Pichler", "Steiner", "Moser", "Mayer", "Hofer", "Leitner",
    "Bauer", "Fuchs", "Eder", "Fischer", "Schmid", "Winkler", "Weber", "Schwarz", "Maier", "Reiter",
)
POSITIONS = (
    ("Producer", "Production"),
    ("1st AD", "Direction"),
    ("Director of Photography", "Camera"),
    ("1st AC", "Camera"),
    ("Gaffer", "Lighting"),
    ("Best Boy", "Lighting"),
    ("Key Grip", "Grip"),
    ("Sound Mixer", "Sound"),
    ("Boom Operator", "Sound"),
    ("Production Manager", "Production"),
    ("Runner", "Production"),
    ("Make-up Artist", "Make-up"),
    ("Wardrobe", "Costume"),
    ("Editor", "Post"),
    ("DIT", "Camera"),
)
TALENT = ("Lead", "Supporting", "Host", "Guest", "Extra")

GROUPS = ("On site", "Offsite", "Talent")


def _person(index: int) -> dict:
    first = FIRST[index % len(FIRST)]
    last = LAST[(index * 7) % len(LAST)]
    return {
        "name": f"{first} {last}",
        "phone": f"+43 660 {1000000 + index * 7919:07d}"[:17],
        "email": f"{first.lower()}.{last.lower()}@example.com",
    }


def contacts(size: int) -> list[dict]:
    """`size` rows across three groups: about 60 % on site, 25 % offsite,
    the rest talent. Every sixth person keeps their details private."""
    talent = max(1, size * 15 // 100)
    offsite = max(1, size * 25 // 100)
    onsite = max(1, size - talent - offsite)
    groups: list[dict] = []
    index = 0
    for name, count in zip(GROUPS, (onsite, offsite, talent)):
        rows = []
        for _ in range(count):
            person = _person(index)
            if name == "Talent":
                position, department = TALENT[index % len(TALENT)], "Talent"
            else:
                position, department = POSITIONS[index % len(POSITIONS)]
            rows.append(
                person
                | {
                    "position": position,
                    "department": department,
                    "hide_details": index % 6 == 5,
                }
            )
            index += 1
        groups.append({"name": name, "rows": rows})
    return groups


def header_data() -> dict:
    return {"title": "Call sheet", "subtitle": "Shooting day 3 of 5 · Tuesday 14 July 2026"}


HEADER_CONTACTS = [
    {"name": "Anna Berger", "role": "Producer", "phone": "+43 660 1234567", "hidden": False},
    {"name": "Ben Huber", "role": "1st AD", "phone": "+43 660 7654321", "hidden": False},
]
