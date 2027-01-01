"""The call sheet's pure pieces (C1).

Part of `billing/documents`, and pure like it: no database, no web
framework, no network (the import-boundary test covers it). The services
read the strip, the crew, the places and the overrides and hand plain values
in; this package decides:

* `labels` — the words a sheet prints by itself, English and German;
* `times` — whose call and wrap a person has on a day (`None` prints TBD);
* `emergency` — the emergency numbers a sheet starts with, AT/DE/CH/EU only;
* `standard` — the "Standard call sheet" layout;
* `diff` — what changed between two releases, in sentences.
"""

from .diff import diff_blocks, diff_snapshots
from .emergency import emergency_numbers
from .labels import (
    LANGUAGES,
    fmt_date,
    fmt_date_range,
    fmt_time,
    label,
    language_of,
    time_or_tbd,
)
from .standard import add_day_sections, day_section, key_time_rows, standard_layout
from .times import day_call, day_wrap, resolve_call, resolve_wrap

__all__ = [
    "diff_blocks",
    "diff_snapshots",
    "emergency_numbers",
    "LANGUAGES",
    "add_day_sections",
    "fmt_date",
    "fmt_date_range",
    "fmt_time",
    "label",
    "language_of",
    "time_or_tbd",
    "day_section",
    "key_time_rows",
    "standard_layout",
    "day_call",
    "day_wrap",
    "resolve_call",
    "resolve_wrap",
]
