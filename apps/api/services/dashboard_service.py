"""The dashboard: which widgets exist, who may use them, and one person's layout.

**The registry is the single list of widgets.** A widget is a *type* with the
permission it needs, the sizes it can take and the settings it offers. The
screen draws a widget by type and looks its title up in the person's display
language; nothing here is text a person reads except the refusals below.

**A saved layout never grants access.** `read_layout` drops what the person's
role may not use (and types this version no longer knows), and `save_layout`
refuses to store them. Every widget also reads its data through an endpoint
that checks the permission itself, so a hand-edited layout shows nothing.

**Defaults are code, not rows.** Until a person customizes, `default_layout`
is shown; improving it reaches everybody who never changed theirs.

The layout is a person's own screen arrangement, so nothing here writes an
audit event (it is not a state change of a business document).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy.orm import Session

from ..models.company import CompanyRole
from ..models.dashboard import UserDashboard
from ..models.project import Project
from . import dashboard_calendar as calendar_presets
from .permissions import scoped

#: Three widths on a three-column grid: a third, two thirds, the whole row.
SIZES: tuple[str, ...] = ("S", "M", "L")
MAX_WIDGETS = 24
SCHEMA_VERSION = 1
_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")


class DashboardError(ValueError):
    """A layout that cannot be saved. The message is shown to the person."""


#: A project setting's value when the widget is not limited to one project.
ALL_PROJECTS = "all"


@dataclass(frozen=True)
class Setting:
    """One option of a widget: a choice from a short list (`choice`), or
    one project of the company, or `all` of them (`project`). Never free
    text."""

    key: str
    choices: tuple[Any, ...] = ()
    default: Any = None
    kind: str = "choice"
    #: A choice that needs a permission: `{value: permission}`. A person
    #: without it is not offered the choice and cannot save it (the calendar's
    #: People and Equipment, COMP1). Choices not listed are open to everybody.
    needs: tuple[tuple[Any, str], ...] = ()

    def choices_for(self, membership) -> tuple[Any, ...]:
        locked = dict(self.needs)
        return tuple(c for c in self.choices if c not in locked or membership.can(locked[c]))


@dataclass(frozen=True)
class Widget:
    type: str
    #: The permission that makes this widget useful; a person without it never
    #: sees the widget in the catalogue or on the page.
    permission: str
    default_size: str = "M"
    settings: tuple[Setting, ...] = ()


_ROWS = Setting("rows", (3, 5, 10), 5)
_PROJECT = Setting("project", default=ALL_PROJECTS, kind="project")
_ON_OFF = ("on", "off")

#: Every widget there is. New widgets are added here, with their endpoint.
REGISTRY: dict[str, Widget] = {
    widget.type: widget
    for widget in (
        Widget("notifications", "company.view", default_size="S", settings=(_ROWS,)),
        Widget("my_schedule", "company.view", default_size="S", settings=(_ROWS,)),
        Widget("todos", "company.view", default_size="S", settings=(Setting("rows", (3, 5, 10, 20), 5), _PROJECT)),
        Widget("my_tasks", "tasks.view", default_size="S", settings=(Setting("rows", (3, 5, 10), 5), _PROJECT)),
        Widget("budget_overview", "budgets.view", default_size="S", settings=(Setting("rows", (3, 5, 10), 5), _PROJECT)),
        Widget(
            "calendar",
            "company.view",
            default_size="S",
            settings=(
                Setting(
                    "calendar",
                    tuple(calendar_presets.PRESETS),
                    calendar_presets.DEFAULT_PRESET,
                    needs=tuple(calendar_presets.PRESET_PERMISSION.items()),
                ),
                _PROJECT,
                Setting("days", _ON_OFF, "on"),
                Setting("due", _ON_OFF, "on"),
                Setting("names", ("names", "titles"), "names"),
            ),
        ),
    )
}

#: What each role starts with, in order. Types a person may not use are
#: dropped, so one list can serve a role whose permissions differ by company
#: settings. Roles missing here start with `_FALLBACK`.
_DEFAULTS: dict[CompanyRole, tuple[str, ...]] = {
    CompanyRole.owner: ("todos", "my_tasks", "calendar", "budget_overview", "my_schedule", "notifications"),
    CompanyRole.admin: ("todos", "my_tasks", "calendar", "budget_overview", "my_schedule", "notifications"),
    CompanyRole.producer: ("todos", "my_tasks", "calendar", "budget_overview", "my_schedule", "notifications"),
    CompanyRole.accountant: ("todos", "calendar", "budget_overview", "notifications"),
    CompanyRole.staff: ("my_tasks", "calendar", "my_schedule", "notifications"),
    CompanyRole.tax_advisor: ("notifications",),
}
_FALLBACK: tuple[str, ...] = ("notifications",)


def available(membership) -> list[Widget]:
    """The widgets this person may put on their dashboard."""
    return [w for w in REGISTRY.values() if membership.can(w.permission)]


def _settings_with_defaults(widget: Widget, given: Optional[dict], membership=None) -> dict:
    given = given or {}
    out = {}
    for setting in widget.settings:
        value = given.get(setting.key, setting.default)
        if setting.kind == "project":
            out[setting.key] = value if _is_project_value(value) else setting.default
        else:
            allowed = setting.choices_for(membership) if membership is not None else setting.choices
            out[setting.key] = value if value in allowed else setting.default
    return out


def _is_project_value(value: Any) -> bool:
    """`all`, or something shaped like a project id. Whether the project
    exists and may be seen is decided where it matters: on save, and by the
    widget's own endpoint."""
    if value == ALL_PROJECTS:
        return True
    if not isinstance(value, str):
        return False
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _project_visible(db: Session, membership, value: str) -> bool:
    if value == ALL_PROJECTS:
        return True
    if not membership.can("projects.view"):
        return False
    return scoped(db.query(Project.id), membership).filter(Project.id == uuid.UUID(value)).first() is not None


def _entry(widget: Widget, *, id: str, size: Optional[str] = None, settings: Optional[dict] = None, membership=None) -> dict:
    return {
        "id": id,
        "type": widget.type,
        "size": size if size in SIZES else widget.default_size,
        "settings": _settings_with_defaults(widget, settings, membership),
    }


def default_layout(membership) -> dict:
    allowed = {w.type: w for w in available(membership)}
    types = _DEFAULTS.get(membership.role, _FALLBACK)
    return {
        "widgets": [_entry(allowed[t], id=f"w{i + 1}", membership=membership) for i, t in enumerate(t for t in types if t in allowed)]
    }


def clean(membership, layout: Optional[dict]) -> dict:
    """A stored layout as this person may see it today: unknown or forbidden
    types and repeated ids dropped, bad sizes and settings put back to the
    widget's own. The stored row is not touched."""
    allowed = {w.type: w for w in available(membership)}
    seen: set[str] = set()
    out = []
    for raw in (layout or {}).get("widgets", []):
        if not isinstance(raw, dict):
            continue
        widget = allowed.get(raw.get("type"))
        widget_id = raw.get("id")
        if widget is None or not isinstance(widget_id, str) or widget_id in seen:
            continue
        seen.add(widget_id)
        out.append(_entry(widget, id=widget_id, size=raw.get("size"), settings=raw.get("settings"), membership=membership))
    return {"widgets": out[:MAX_WIDGETS]}


def _row(db: Session, membership) -> Optional[UserDashboard]:
    return (
        scoped(db.query(UserDashboard), membership)
        .filter(UserDashboard.user_id == membership.user.id)
        .first()
    )


def read_layout(db: Session, membership) -> tuple[dict, bool]:
    """The layout to show, and whether it is the default (nothing saved)."""
    row = _row(db, membership)
    if row is None:
        return default_layout(membership), True
    return clean(membership, row.layout), False


def save_layout(db: Session, membership, widgets: list[dict]) -> dict:
    """Validate and store. Raises `DashboardError` with a sentence for the
    person; nothing is stored then. Unknown setting keys are ignored."""
    if len(widgets) > MAX_WIDGETS:
        raise DashboardError(f"Your dashboard holds at most {MAX_WIDGETS} widgets. Remove one to add another.")
    allowed = {w.type: w for w in available(membership)}
    seen: set[str] = set()
    out = []
    for raw in widgets:
        widget_id = raw.get("id")
        if not isinstance(widget_id, str) or not _ID.match(widget_id) or widget_id in seen:
            raise DashboardError("Each widget on your dashboard needs its own short id. Reload the page and try again.")
        seen.add(widget_id)
        widget = allowed.get(raw.get("type"))
        if widget is None:
            raise DashboardError("One widget is not available to you. Remove it and save again.")
        if raw.get("size") not in SIZES:
            raise DashboardError("One widget has a size it cannot take. Choose small, medium or large.")
        given = raw.get("settings") or {}
        for setting in widget.settings:
            if setting.key not in given:
                continue
            value = given[setting.key]
            if setting.kind == "project":
                if not _is_project_value(value):
                    raise DashboardError("One widget has an option it cannot take. Choose one from its list.")
                if not _project_visible(db, membership, value):
                    raise DashboardError("One widget points at a project you cannot see. Choose another project, or all projects.")
            elif value not in setting.choices_for(membership):
                raise DashboardError("One widget has an option it cannot take. Choose one from its list.")
        out.append(_entry(widget, id=widget_id, size=raw["size"], settings=given, membership=membership))
    layout = {"widgets": out}
    row = _row(db, membership)
    if row is None:
        row = UserDashboard(
            id=uuid.uuid4(),
            company_id=membership.company_id,
            user_id=membership.user.id,
            layout=layout,
            schema_version=SCHEMA_VERSION,
        )
        db.add(row)
    else:
        row.layout = layout
        row.schema_version = SCHEMA_VERSION
    return layout


def reset_layout(db: Session, membership) -> None:
    row = _row(db, membership)
    if row is not None:
        db.delete(row)
