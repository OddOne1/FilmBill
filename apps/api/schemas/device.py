"""Gear: devices and the serial numbers of their units (B2b part 2).

`purchase_price` is a `Money` string — and is `null` with `price_visible:
false` for a caller without `budgets.view`. The flag is the positive marker
a screen (and a test) can check, rather than inferring from an absent value
whether the price is unknown or withheld.
"""

import uuid
from datetime import date, datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field

from ..core.money import Money, Quantity

UnitStatus = Literal["active", "needs_check", "in_repair", "lost", "retired", "sold"]
#: The three ways a unit leaves; each needs a reason in words.
RemovedStatus = Literal["lost", "retired", "sold"]
#: The statuses a unit in hand moves between without leaving.
InHandStatus = Literal["active", "needs_check", "in_repair"]


class DeviceCounts(BaseModel):
    """The two numbers and how they relate. Never an error, never corrected.

    `recorded` is every serial number on file, removed ones included.
    `in_hand` is active + needs check + in repair; `removed` is lost +
    retired + sold. `not_yet_recorded` is how many of the owned quantity
    have no serial in hand yet; `beyond_quantity` is how many serials in
    hand there are above the quantity owned — allowed, and said in words.
    """

    owned: int
    recorded: int
    active: int
    needs_check: int
    in_repair: int
    in_hand: int
    lost: int
    retired: int
    sold: int
    removed: int
    not_yet_recorded: int
    beyond_quantity: int


class DeviceUnitResponse(BaseModel):
    id: uuid.UUID
    device_id: uuid.UUID
    serial_number: str
    status: UnitStatus
    acquired_on: Optional[date] = None
    #: What was paid for this unit and to whom — the same gate as the
    #: device's price (`budgets.view`). All four are `null` without it, and
    #: `purchase_visible` says which of the two that is.
    purchase_visible: bool
    purchase_price: Optional[Money] = None
    seller_party_id: Optional[uuid.UUID] = None
    seller_party_name: Optional[str] = None
    seller_name: Optional[str] = None
    purchase_reference: Optional[str] = None
    removed_on: Optional[date] = None
    removed_reason: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DeviceResponse(BaseModel):
    id: uuid.UUID
    name: str
    category: Optional[str] = None
    quantity_owned: int
    #: Net, company currency. `null` unless `price_visible`.
    purchase_price: Optional[Money] = None
    #: Whether this caller may see purchase prices (`budgets.view`).
    price_visible: bool
    purchase_date: Optional[date] = None
    catalog_item_id: Optional[uuid.UUID] = None
    catalog_item_name: Optional[str] = None
    notes: Optional[str] = None
    is_active: bool
    #: Metric, for packing (B2b-2 part 5): kilograms to three decimals,
    #: centimetres to one. Strings on the wire, like every decimal.
    weight_kg: Optional[Quantity] = None
    length_cm: Optional[Quantity] = None
    width_cm: Optional[Quantity] = None
    height_cm: Optional[Quantity] = None
    #: The cover picture and its thumbnail, as token URLs of the object
    #: proxy scoped to this device's folder; `null` without a picture.
    image_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    counts: DeviceCounts
    created_at: datetime
    updated_at: datetime


class CatalogItemRef(BaseModel):
    id: uuid.UUID
    name: str


class DeviceRentalPrices(BaseModel):
    """The device's prices — which ARE its catalog item's rates (B2b-2).

    `linked: false` means the device has no catalog item yet; the page
    offers "Set up rental price", or "Use the existing 'X'" when
    `existing_item` names an unlinked equipment item of the same name.

    **Rates are cost and price information**: `price_per_day` and
    `cost_per_day` are served only with `budgets.view`, and
    `rates_visible` says which of the two a `null` is.

    `can_edit` needs `devices.edit` AND `catalog.edit`, because writing
    them changes the price list; `edit_blocked_reason` is the sentence the
    page shows when it is false (rule 17c).
    """

    linked: bool
    item_id: Optional[uuid.UUID] = None
    item_name: Optional[str] = None
    item_is_active: Optional[bool] = None
    rates_visible: bool
    price_per_day: Optional[Money] = None
    cost_per_day: Optional[Money] = None
    rental_factor_group_id: Optional[uuid.UUID] = None
    rental_factor_group_name: Optional[str] = None
    can_edit: bool
    edit_blocked_reason: Optional[str] = None
    existing_item: Optional[CatalogItemRef] = None


class DeviceDetail(DeviceResponse):
    units: list[DeviceUnitResponse] = []
    rental: DeviceRentalPrices


class DeviceRentalWrite(BaseModel):
    """Only what changes; `null` removes the rate (or the factor table)."""

    model_config = ConfigDict(extra="forbid")

    price_per_day: Optional[Money] = None
    cost_per_day: Optional[Money] = None
    rental_factor_group_id: Optional[uuid.UUID] = None


class DevicePage(BaseModel):
    devices: list[DeviceResponse]
    total: int
    #: Categories already used by devices, then the names of the catalog's
    #: active equipment categories, as suggestions.
    categories: list[str] = []


class DeviceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    category: Optional[str] = Field(default=None, max_length=255)
    quantity_owned: int = Field(default=0, ge=0, le=100_000)
    purchase_price: Optional[Money] = None
    purchase_date: Optional[date] = None
    weight_kg: Optional[Quantity] = None
    length_cm: Optional[Quantity] = None
    width_cm: Optional[Quantity] = None
    height_cm: Optional[Quantity] = None
    notes: Optional[str] = None


class DeviceUpdate(BaseModel):
    """Only what changes. `quantity_owned` may always be set by hand."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    category: Optional[str] = Field(default=None, max_length=255)
    quantity_owned: Optional[int] = Field(default=None, ge=0, le=100_000)
    purchase_price: Optional[Money] = None
    purchase_date: Optional[date] = None
    weight_kg: Optional[Quantity] = None
    length_cm: Optional[Quantity] = None
    width_cm: Optional[Quantity] = None
    height_cm: Optional[Quantity] = None
    notes: Optional[str] = None


class DeviceUnitsAdd(BaseModel):
    """One serial number, or a pasted list. Never changes the quantity."""

    model_config = ConfigDict(extra="forbid")

    serial_numbers: list[str] = Field(min_length=1, max_length=1000)
    acquired_on: Optional[date] = None
    notes: Optional[str] = None
    #: Applied to every serial in the list: they were usually bought
    #: together. All optional — a unit bought on a production may have no
    #: seller on file yet.
    purchase_price: Optional[Money] = None
    seller_party_id: Optional[uuid.UUID] = None
    seller_name: Optional[str] = Field(default=None, max_length=255)
    purchase_reference: Optional[str] = Field(default=None, max_length=255)


class SkippedSerial(BaseModel):
    serial_number: str
    #: `already_recorded` (on this device) or `repeated` (twice in the list).
    reason: str
    detail: str


class DeviceUnitsAddResponse(BaseModel):
    device: DeviceDetail
    created: list[DeviceUnitResponse]
    skipped: list[SkippedSerial] = []


class DeviceUnitUpdate(BaseModel):
    """Corrections, the purchase details, and moving between the statuses
    of a unit in hand. Removing is `/remove`, coming back is `/reactivate`."""

    model_config = ConfigDict(extra="forbid")

    serial_number: Optional[str] = Field(default=None, min_length=1, max_length=128)
    acquired_on: Optional[date] = None
    notes: Optional[str] = None
    status: Optional[InHandStatus] = None
    purchase_price: Optional[Money] = None
    seller_party_id: Optional[uuid.UUID] = None
    seller_name: Optional[str] = Field(default=None, max_length=255)
    purchase_reference: Optional[str] = Field(default=None, max_length=255)


class DeviceUnitRemove(BaseModel):
    """Retired, lost or sold — and exactly what happened, in words."""

    model_config = ConfigDict(extra="forbid")

    status: RemovedStatus
    reason: str = Field(min_length=1, max_length=2000)
    removed_on: Optional[date] = None
    #: "Also reduce the quantity owned by 1?" — ticked by default: a unit
    #: that is gone cannot be booked.
    reduce_quantity: bool = True


class DeviceUnitReactivate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: "Also raise the quantity owned by 1?" — ticked by default.
    raise_quantity: bool = True


class DeviceUnitChangeResponse(BaseModel):
    device: DeviceDetail
    unit: DeviceUnitResponse
    #: What the quantity was and is, when this call changed it.
    quantity_before: int
    quantity_after: int


class DeviceImportRowResponse(BaseModel):
    line_number: int
    #: `create`, `attach`, `duplicate`, `error`; after an apply also
    #: `created`, `attached`, `skipped`. CAT-1: `attach` records ownership on
    #: an equipment item of the same name that nobody owns yet.
    action: str
    name: Optional[str] = None
    category: Optional[str] = None
    quantity: Optional[int] = None
    #: Shown only with `budgets.view`, like every purchase price.
    price: Optional[Money] = None
    serials: list[str] = []
    notes: Optional[str] = None
    message: Optional[str] = None
    can_include: bool = False
    duplicate_of_device_id: Optional[uuid.UUID] = None
    attach_to_item_id: Optional[uuid.UUID] = None
    device_id: Optional[uuid.UUID] = None


class DeviceImportPreviewResponse(BaseModel):
    rows: list[DeviceImportRowResponse]
    created: int
    #: CAT-1: lines that record ownership on an existing equipment item.
    attached: int = 0
    duplicates: int
    errors: int
    digest: str
    delimiter: str
    ignored_columns: list[str] = []


class DeviceImportApplyResponse(BaseModel):
    rows: list[DeviceImportRowResponse]
    created: int
    attached: int = 0
    skipped: int
    errors: int
    units_created: int
    digest: str


# ─── Dependencies (B2b-2 part 3) ────────────────────────────────────────────

BookingMode = Literal["always", "ask"]
Pricing = Literal["included", "charged"]


class DeviceRef(BaseModel):
    """Another device, as a link row or a picker shows it."""

    id: uuid.UUID
    name: str
    category: Optional[str] = None
    is_active: bool
    #: The small picture (B2b-2 part 5), `null` without one.
    thumbnail_url: Optional[str] = None
    #: CAT-1: the equipment item this is the ownership of — where a link to
    #: the device goes (`/catalog/{item id}`).
    catalog_item_id: Optional[uuid.UUID] = None


class DeviceDependencyResponse(BaseModel):
    id: uuid.UUID
    #: The device that needs the other one ("Alexa 35").
    parent: DeviceRef
    #: The device it needs ("Battery V-Mount 150 Wh").
    associated: DeviceRef
    quantity_per_parent: int
    booking_mode: BookingMode
    pricing: Pricing
    show_on_documents: bool
    note: Optional[str] = None
    #: Set when the link was added through the setup hint: the link it
    #: copied, and the device that link belongs to ("added via ...").
    origin_association_id: Optional[uuid.UUID] = None
    origin_device_name: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DeviceDependencies(BaseModel):
    """`needs`: this device's own dependencies. `used_by`: the devices that
    need this one (the reverse lookup)."""

    needs: list[DeviceDependencyResponse]
    used_by: list[DeviceDependencyResponse]


class DependencyHintRow(BaseModel):
    origin_association_id: uuid.UUID
    device: DeviceRef
    #: Per ONE of the device being added ("1 per battery").
    quantity_per_associated: int
    #: Pre-multiplied per PARENT ("2 per camera").
    suggested_quantity: int
    booking_mode: BookingMode
    pricing: Pricing
    #: Why this row cannot be added (a loop, already linked, archived).
    blocked_reason: Optional[str] = None


class DependencyHint(BaseModel):
    associated: DeviceRef
    rows: list[DependencyHintRow]


class DependencyHintChoice(BaseModel):
    model_config = ConfigDict(extra="forbid")

    origin_association_id: uuid.UUID
    #: Edited quantity per parent; empty takes the pre-multiplied one.
    quantity_per_parent: Optional[int] = Field(default=None, ge=1, le=10_000)


class DependencyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    associated_device_id: uuid.UUID
    quantity_per_parent: int = Field(default=1, ge=1, le=10_000)
    booking_mode: BookingMode = "always"
    pricing: Pricing = "included"
    show_on_documents: bool = False
    note: Optional[str] = Field(default=None, max_length=2000)
    #: The ticked rows of the setup hint, added in the same transaction.
    from_hint: list[DependencyHintChoice] = Field(default_factory=list, max_length=200)


class DependencyUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity_per_parent: Optional[int] = Field(default=None, ge=1, le=10_000)
    booking_mode: Optional[BookingMode] = None
    pricing: Optional[Pricing] = None
    show_on_documents: Optional[bool] = None
    note: Optional[str] = Field(default=None, max_length=2000)


# ─── Alternatives (B2b-2 part 4) ────────────────────────────────────────────


class DeviceAlternativeResponse(BaseModel):
    id: uuid.UUID
    #: The device whose list this row is on.
    device: DeviceRef
    #: The device offered in its place.
    alternative: DeviceRef
    position: int
    note: Optional[str] = None
    price_hint: Optional[str] = None
    created_at: datetime
    updated_at: datetime


class DeviceAlternatives(BaseModel):
    """`alternatives`: this device's ordered list. `offered_by`: the devices
    that list this one (the reverse lookup; not the same thing — links are
    one-directional)."""

    alternatives: list[DeviceAlternativeResponse]
    offered_by: list[DeviceAlternativeResponse]
    #: Set by an add with `also_reverse`: whether the reverse was written
    #: (`false` when it already existed).
    reverse_added: Optional[bool] = None


class AlternativeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    alternative_device_id: uuid.UUID
    note: Optional[str] = Field(default=None, max_length=2000)
    price_hint: Optional[str] = Field(default=None, max_length=255)
    #: "Also add the reverse" — unticked by default.
    also_reverse: bool = False


class AlternativeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: Optional[str] = Field(default=None, max_length=2000)
    price_hint: Optional[str] = Field(default=None, max_length=255)


class AlternativeMove(BaseModel):
    model_config = ConfigDict(extra="forbid")

    direction: Literal["up", "down"]
