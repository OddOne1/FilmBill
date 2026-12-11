"""Request and response shapes for the dashboard (layouts and the widget catalogue)."""

from typing import Literal, Union

from pydantic import BaseModel, Field

WidgetSize = Literal["S", "M", "L"]
SettingValue = Union[int, str]


class DashboardWidget(BaseModel):
    #: Per-layout id, so the same type can appear twice.
    id: str = Field(max_length=32)
    #: The widget type; the screen looks its title up by this.
    type: str = Field(max_length=64)
    size: WidgetSize
    settings: dict[str, SettingValue] = {}


class DashboardSave(BaseModel):
    widgets: list[DashboardWidget] = Field(max_length=64)


class CatalogueSetting(BaseModel):
    key: str
    choices: list[SettingValue]
    default: SettingValue


class CatalogueEntry(BaseModel):
    type: str
    sizes: list[WidgetSize]
    default_size: WidgetSize
    settings: list[CatalogueSetting] = []


class DashboardResponse(BaseModel):
    widgets: list[DashboardWidget]
    #: True while nothing is saved: the role's default is shown.
    is_default: bool
    #: What this person may add; widgets they may not use are absent.
    catalogue: list[CatalogueEntry]
