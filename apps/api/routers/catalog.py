"""The price list: items, categories, units, rental factor tables, import.

**No DELETE route, anywhere**, and a test asserts the absence on the OpenAPI
document rather than on a handler (same shape as P1a-2's and parties'). An
item that has ever been on a quote is part of that quote's explanation;
retiring is `POST .../deactivate`. The two exceptions are not catalog rows:
an item's RATES and a factor table's ROWS are replaced wholesale by their
sub-resource, because "this item no longer has a cost rate" cannot be said
any other way, and a finalized document carries its own snapshot of the
price it used (rule 4).

**Every handler takes its context from `require("catalog.view")` or
`require("catalog.edit")`**, so the company context cannot be obtained
without the check, and another company's row is a 404 (rule 6).

**The import is two calls and one plan.** `POST /catalog/items/import/preview`
returns the table and a digest; `POST /catalog/items/import` takes the file
again plus that digest and refuses if the plan it computes differs. Both go
through `services/catalog_service` → `billing/catalog/plan_from_file`, which
is the only thing that decides what a row does. See that service's docstring
for why the digest is there.

**What this router validates and what it does not.** A category, unit, tax
class or factor group named by an item must exist, belong to this company and
be active — the refusals name the value. It does NOT require an item's kind
to match its category's: a category is the company's own filing (SCOPE §4.2)
and nothing in the engine reads it, so "Kamera" may hold a camera and the
assistant who operates it. That is a decision, not an omission, and it is the
same in the CSV import — one rule, not two.
"""

import uuid
from datetime import date
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from ..billing.catalog import (
    FactorError,
    ImportFormatError,
    ImportPlan,
    REBILLED_COST_KIND,
    billable_days,
    explain_factor,
)
from ..database import get_db
from ..middleware.company import Membership, require
from ..models.catalog import (
    Item,
    ItemCategory,
    RentalFactorGroup,
    Unit,
)
from ..models.tax import TaxClass
from ..schemas.catalog import (
    FactorLookupResponse,
    ImportApplyResponse,
    ImportPreviewResponse,
    ImportRowResponse,
    ItemCategoryCreate,
    ItemCategoryDeleted,
    ItemCategoryResponse,
    ItemCategoryWrite,
    ItemCreate,
    ItemForDevice,
    ItemOwnership,
    ItemPeople,
    ItemPerson,
    ItemPage,
    ItemRateResponse,
    ItemRateWrite,
    ItemResponse,
    ItemWrite,
    OwnedSummary,
    OwnershipRetire,
    OwnershipUpdate,
    OwnershipWrite,
    RentalFactorGroupResponse,
    RentalFactorGroupWrite,
    RentalFactorResponse,
    RentalFactorWrite,
    UnitCreate,
    UnitResponse,
    UnitWrite,
)
from ..models.crew import PartyCrewRole
from ..models.device import Device
from ..models.party import Party
from ..services import (
    audit,
    catalog_service,
    crew_roles_service,
    device_service,
    gear_booking_service,
    item_images,
    item_names,
    party_service,
)
from ..services.catalog_service import (
    CATEGORY_AUDITED,
    CATEGORY_CREATED,
    CATEGORY_DEACTIVATED,
    CATEGORY_REACTIVATED,
    CATEGORY_UPDATED,
    FACTOR_GROUP_AUDITED,
    FACTOR_GROUP_CREATED,
    FACTOR_GROUP_FACTORS_CHANGED,
    FACTOR_GROUP_UPDATED,
    ITEM_AUDITED,
    ITEM_CREATED,
    ITEM_DEACTIVATED,
    ITEM_RATES_CHANGED,
    ITEM_REACTIVATED,
    ITEM_UPDATED,
    UNIT_AUDITED,
    UNIT_CREATED,
    UNIT_UPDATED,
    CatalogError,
)
from ..services.permissions import scoped

router = APIRouter(tags=["catalog"])

#: The largest import file this endpoint reads, in bytes. A catalog is a few
#: thousand rows; 4 MB is roughly a hundred thousand of them. The limit is
#: here rather than left to the proxy so the refusal is a sentence about a
#: catalogue and not a 413 from nginx.
MAX_IMPORT_BYTES = 4 * 1024 * 1024


def _refuse(error: Exception, code: int = status.HTTP_409_CONFLICT):
    raise HTTPException(status_code=code, detail=str(error)) from None


def _unprocessable(message: str):
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=message
    ) from None


def _actor(request: Request, membership: Membership) -> audit.Actor:
    return audit.actor_from(request, membership=membership)


# ─── Lookups. Another company's row is a 404, never a 403 (rule 6). ─────────


def _item_or_404(db: Session, membership: Membership, item_id: uuid.UUID) -> Item:
    row = scoped(db.query(Item), membership).filter(Item.id == item_id).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )
    return row


def _category_or_404(
    db: Session, membership: Membership, category_id: uuid.UUID
) -> ItemCategory:
    row = (
        scoped(db.query(ItemCategory), membership)
        .filter(ItemCategory.id == category_id)
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Category not found"
        )
    return row


def _unit_or_404(db: Session, membership: Membership, unit_id: uuid.UUID) -> Unit:
    row = scoped(db.query(Unit), membership).filter(Unit.id == unit_id).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Unit not found"
        )
    return row


def _factor_group_or_404(
    db: Session, membership: Membership, group_id: uuid.UUID
) -> RentalFactorGroup:
    row = (
        scoped(db.query(RentalFactorGroup), membership)
        .filter(RentalFactorGroup.id == group_id)
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Factor group not found"
        )
    return row


# ─── Responses ──────────────────────────────────────────────────────────────


def _category_response(
    db: Session,
    membership: Membership,
    category: ItemCategory,
    *,
    counts: Optional[dict] = None,
) -> ItemCategoryResponse:
    response = ItemCategoryResponse.model_validate(category)
    response.path = catalog_service.category_path(db, category)
    response.depth = len(catalog_service.ancestors(db, category)) + 1
    if counts is None:
        response.item_count = (
            scoped(db.query(func.count(Item.id)), membership)
            .filter(Item.category_id == category.id)
            .scalar()
            or 0
        )
    else:
        response.item_count = counts.get(category.id, 0)
    return response


# ─── Ownership (CAT-1) ──────────────────────────────────────────────────────
#
# An equipment item may have one ownership record — the B2b device row,
# 1:1 with its item. Reading it needs `devices.view` (staff included), its
# purchase price `budgets.view`, writing it `devices.edit`. A caller without
# `devices.view` reads the item without the ownership and without owned
# counts; a missing write permission answers 404 like everywhere else.

OWNERSHIP_VIEW = "devices.view"
OWNERSHIP_EDIT = "devices.edit"
PURCHASE_PRICE_VIEW = "budgets.view"


def _ownerships(db: Session, membership: Membership, items: list[Item]) -> dict[uuid.UUID, Device]:
    """`item id → its ownership record` for the items given, in one query;
    empty for a caller without `devices.view`."""
    if not membership.can(OWNERSHIP_VIEW) or not items:
        return {}
    rows = (
        scoped(db.query(Device), membership)
        .filter(Device.catalog_item_id.in_([item.id for item in items]))
        .all()
    )
    return {row.catalog_item_id: row for row in rows}


def _available_today(db: Session, membership: Membership, devices: list[Device]) -> dict[uuid.UUID, int]:
    active = [device for device in devices if device.is_active]
    numbers = gear_booking_service.availability(db, membership.company_id, active, [date.today()])
    return {device.id: numbers[device.id].min_available for device in active}


def _summary(device: Device, available: dict, counts: dict) -> OwnedSummary:
    from ..schemas.device import DeviceCounts
    from .devices import thumbnail_url

    return OwnedSummary(
        device_id=device.id,
        is_active=device.is_active,
        quantity_owned=device.quantity_owned,
        available_today=available.get(device.id, 0),
        thumbnail_url=thumbnail_url(device),
        counts=DeviceCounts(**counts[device.id].as_dict()),
    )


def _ownership(db: Session, membership: Membership, device: Device, available: dict) -> ItemOwnership:
    from .devices import image_url, thumbnail_url

    counts = device_service.counts_for(db, [device])[device.id]
    visible = membership.can(PURCHASE_PRICE_VIEW)
    return ItemOwnership(
        device_id=device.id,
        is_active=device.is_active,
        quantity_owned=device.quantity_owned,
        price_visible=visible,
        purchase_price=device.purchase_price if visible else None,
        purchase_date=device.purchase_date,
        weight_kg=device.weight_kg,
        length_cm=device.length_cm,
        width_cm=device.width_cm,
        height_cm=device.height_cm,
        image_url=image_url(device.picture_key),
        thumbnail_url=thumbnail_url(device),
        notes=device.notes,
        retired_on=device.retired_on,
        retired_note=device.retired_note,
        available_today=available.get(device.id, 0),
        units_recorded=counts.recorded,
        units_in_hand=counts.in_hand,
        units_not_yet_recorded=counts.not_yet_recorded,
        units_beyond_quantity=counts.beyond_quantity,
        created_at=device.created_at,
    )


def _with_ownership(
    db: Session, membership: Membership, items: list[Item], responses: list[ItemResponse], *, detail: bool
) -> list[ItemResponse]:
    owned = _ownerships(db, membership, items)
    available = _available_today(db, membership, list(owned.values()))
    counts = device_service.counts_for(db, list(owned.values()))
    people = _people_counts(db, membership, items)
    for item, response in zip(items, responses):
        response.ownership_visible = membership.can(OWNERSHIP_VIEW)
        if item.id in people:
            response.people_count = people[item.id]
        device = owned.get(item.id)
        if device is not None:
            response.owned_summary = _summary(device, available, counts)
            if detail:
                response.ownership = _ownership(db, membership, device, available)
    return responses


# ─── People on a crew role (CAT-1) ──────────────────────────────────────────
#
# A labor item is a crew role ("Producer"); the people who hold it are the
# crew contacts with that role, active. Who may see them is who may see the
# crew list (`parties.view`, D111); their rates are cost data
# (`budgets.view`, D130). Without the crew permission the People tab and its
# route answer 404, and list rows carry no count.

PEOPLE_VIEW = "parties.view"


def _holders(company_id: uuid.UUID):
    """The active roles of active crew contacts: the one filter both the
    count and the list use, so the two can never disagree."""
    return (
        PartyCrewRole.company_id == company_id,
        PartyCrewRole.is_active.is_(True),
        Party.company_id == company_id,
        Party.is_crew.is_(True),
        Party.is_active.is_(True),
    )


def _people_counts(db: Session, membership: Membership, items: list[Item]) -> dict[uuid.UUID, int]:
    labor = [item.id for item in items if item.kind == "labor"]
    if not labor or not membership.can(PEOPLE_VIEW):
        return {}
    counts = {item_id: 0 for item_id in labor}
    for item_id, number in (
        db.query(PartyCrewRole.item_id, func.count(PartyCrewRole.id))
        .join(Party, Party.id == PartyCrewRole.party_id)
        .filter(PartyCrewRole.item_id.in_(labor), *_holders(membership.company_id))
        .group_by(PartyCrewRole.item_id)
        .all()
    ):
        counts[item_id] = number
    return counts


def _ownership_editor(membership: Membership) -> None:
    """Writing ownership needs `devices.edit`; missing, it is a 404."""
    if not membership.can(OWNERSHIP_EDIT):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


def _writes_purchase_price(membership: Membership, fields: dict) -> None:
    if membership.can(PURCHASE_PRICE_VIEW):
        return
    if fields.get("purchase_price") not in (None, ""):
        _unprocessable(
            "You cannot enter a purchase price: prices are only for people who "
            "can see budgets. Leave that field empty."
        )


def _device_error(error: Exception):
    if isinstance(error, device_service.DeviceConflict):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error)) from None
    raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(error)) from None


def _item_response(
    db: Session, membership: Membership, item: Item
) -> ItemResponse:
    """One item as a detail: with its ownership when the caller may see it."""
    return _with_ownership(db, membership, [item], [_plain_item_response(db, membership, item)], detail=True)[0]


def _plain_item_response(
    db: Session, membership: Membership, item: Item
) -> ItemResponse:
    from .devices import image_url, thumb_url

    response = ItemResponse.model_validate(item)
    response.image_url = image_url(item.image_key)
    response.thumbnail_url = thumb_url(item.image_key)
    if item.category_id is not None:
        category = (
            scoped(db.query(ItemCategory), membership)
            .filter(ItemCategory.id == item.category_id)
            .first()
        )
        if category is not None:
            response.category_path = catalog_service.category_path(db, category)
    if item.unit_id is not None:
        unit = (
            scoped(db.query(Unit), membership).filter(Unit.id == item.unit_id).first()
        )
        if unit is not None:
            response.unit_key = unit.key
    if item.rental_factor_group_id is not None:
        group = (
            scoped(db.query(RentalFactorGroup), membership)
            .filter(RentalFactorGroup.id == item.rental_factor_group_id)
            .first()
        )
        if group is not None:
            response.rental_factor_group_name = group.name
    response.rates = [
        ItemRateResponse.model_validate(rate)
        for rate in sorted(item.rates, key=lambda row: (row.rate_type, row.period_unit))
    ]
    return response


def _factor_group_response(group: RentalFactorGroup) -> RentalFactorGroupResponse:
    response = RentalFactorGroupResponse.model_validate(group)
    response.factors = [
        RentalFactorResponse.model_validate(row)
        for row in sorted(group.factors, key=lambda entry: entry.days)
    ]
    return response


def _plan_rows(plan: ImportPlan) -> list[ImportRowResponse]:
    rows: list[ImportRowResponse] = []
    for row in plan.rows:
        values = row.values
        rows.append(
            ImportRowResponse(
                line_number=row.line_number,
                action=row.action,
                message=row.message,
                # From the ROW, not from `values`: an error row has no
                # `values` and still has to be identifiable in the preview
                # table. See `ImportRow.sku`.
                sku=row.sku,
                name=row.name,
                name_en=values.name_en if values else None,
                name_de=values.name_de if values else None,
                kind=values.kind if values else None,
                category=values.category if values else None,
                unit=values.unit if values else None,
                bill_rate_day=values.bill_rate_day if values else None,
                cost_rate_day=values.cost_rate_day if values else None,
                tax_class=values.tax_class if values else None,
                active=values.active if values else None,
                item_id=uuid.UUID(row.item_id) if row.item_id else None,
            )
        )
    return rows


# ─── Units ──────────────────────────────────────────────────────────────────


@router.get("/catalog/units", response_model=list[UnitResponse])
def list_units(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    query = scoped(db.query(Unit), membership)
    if not include_inactive:
        query = query.filter(Unit.is_active.is_(True))
    rows = query.order_by(Unit.position, Unit.key).all()
    return [UnitResponse.model_validate(row) for row in rows]


@router.post(
    "/catalog/units", response_model=UnitResponse, status_code=status.HTTP_201_CREATED
)
def create_unit(
    body: UnitCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """A unit of the company's own. The nine seeded ones are already there."""
    key = body.key.strip().lower()
    clash = scoped(db.query(Unit), membership).filter(Unit.key == key).first()
    if clash is not None:
        _refuse(
            ValueError(
                f"there is already a unit with the key {key!r} "
                f"({item_names.unit_label(clash)}). Edit that one, or pick another key."
            )
        )
    problem = item_names.check_names(
        body.label_en, body.label_de, setting=membership.company.item_name_languages, subject="the unit"
    )
    if problem:
        _unprocessable(problem)
    unit = Unit(
        company_id=membership.company_id,
        key=key,
        label_en=item_names.clean(body.label_en),
        label_de=item_names.clean(body.label_de),
        period_unit=body.period_unit,
        is_system=False,
        position=body.position if body.position is not None else 100,
        is_active=True if body.is_active is None else body.is_active,
    )
    db.add(unit)
    db.flush()
    audit.record(
        db,
        _actor(request, membership),
        unit,
        UNIT_CREATED,
        after=audit.snapshot(unit, UNIT_AUDITED),
    )
    db.commit()
    db.refresh(unit)
    return UnitResponse.model_validate(unit)


@router.patch("/catalog/units/{unit_id}", response_model=UnitResponse)
def update_unit(
    unit_id: uuid.UUID,
    body: UnitWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Relabel a unit, reorder it, or switch it off.

    A system unit's `key` and `period_unit` are fixed — the engine's period
    vocabulary is built on them — but its LABELS are not: a company that
    says "Drehtag" rather than "Tag" may say so.
    """
    unit = _unit_or_404(db, membership, unit_id)
    problem = item_names.check_names(
        body.label_en,
        body.label_de,
        setting=membership.company.item_name_languages,
        had_german=bool(item_names.clean(unit.label_de)),
        subject="the unit",
    )
    if problem:
        _unprocessable(problem)
    before = audit.snapshot(unit, UNIT_AUDITED)
    unit.label_en = item_names.clean(body.label_en)
    unit.label_de = item_names.clean(body.label_de)
    if body.position is not None:
        unit.position = body.position
    if body.is_active is not None:
        if not body.is_active:
            in_use = (
                scoped(db.query(func.count(Item.id)), membership)
                .filter(Item.unit_id == unit.id, Item.is_active.is_(True))
                .scalar()
                or 0
            )
            if in_use:
                _refuse(
                    ValueError(
                        f"{item_names.unit_label(unit)} is the unit of {in_use} active "
                        f"item(s). Move them to another unit first — an item "
                        f"whose unit is switched off has no period to price."
                    )
                )
        unit.is_active = body.is_active
    audit.record(
        db,
        _actor(request, membership),
        unit,
        UNIT_UPDATED,
        before,
        audit.snapshot(unit, UNIT_AUDITED),
        fields=UNIT_AUDITED,
    )
    db.commit()
    db.refresh(unit)
    return UnitResponse.model_validate(unit)


# ─── Categories ─────────────────────────────────────────────────────────────


@router.get("/catalog/categories", response_model=list[ItemCategoryResponse])
def list_categories(
    include_inactive: bool = False,
    kind: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """The whole tree, flat, each row carrying its path and its depth.

    Flat and not nested: the screen renders a tree from `parent_id` either
    way, and a flat list is one response shape instead of a recursive one
    that the generated types have to be taught about.
    """
    query = scoped(db.query(ItemCategory), membership)
    if not include_inactive:
        query = query.filter(ItemCategory.is_active.is_(True))
    if kind:
        query = query.filter(ItemCategory.kind == kind)
    # Parent, then everything below it, then the next parent — see
    # `catalog_service.depth_first`. Sorting in SQL cannot do that, and a
    # flat sort by position is what interleaved "Recorder" and "Cameras".
    rows = catalog_service.depth_first(query.all())

    # One grouped count rather than one per row: a tree of forty categories
    # would otherwise be forty queries behind a screen nobody thinks of as
    # expensive.
    counts = dict(
        scoped(db.query(Item.category_id, func.count(Item.id)), membership)
        .group_by(Item.category_id)
        .all()
    )
    return [
        _category_response(db, membership, row, counts=counts) for row in rows
    ]


@router.post(
    "/catalog/categories",
    response_model=ItemCategoryResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_category(
    body: ItemCategoryCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    parent = None
    if body.parent_id is not None:
        parent = _category_or_404(db, membership, body.parent_id)
    try:
        catalog_service.check_parent(db, category=None, parent=parent)
    except CatalogError as error:
        _refuse(error)

    category = ItemCategory(
        company_id=membership.company_id,
        name=body.name.strip(),
        kind=body.kind,
        parent_id=parent.id if parent else None,
        position=body.position if body.position is not None else 100,
        is_active=True if body.is_active is None else body.is_active,
    )
    db.add(category)
    db.flush()
    audit.record(
        db,
        _actor(request, membership),
        category,
        CATEGORY_CREATED,
        after=audit.snapshot(category, CATEGORY_AUDITED),
    )
    db.commit()
    db.refresh(category)
    return _category_response(db, membership, category)


@router.patch(
    "/catalog/categories/{category_id}", response_model=ItemCategoryResponse
)
def update_category(
    category_id: uuid.UUID,
    body: ItemCategoryWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Rename a category or move it. `kind` is fixed at create.

    Moving it is where the two tree rules are enforced: no cycle, and
    `MAX_CATEGORY_DEPTH` levels counting whatever is already underneath.
    """
    category = _category_or_404(db, membership, category_id)
    before = audit.snapshot(category, CATEGORY_AUDITED)

    parent = None
    if body.parent_id is not None:
        parent = _category_or_404(db, membership, body.parent_id)
    try:
        catalog_service.check_parent(db, category=category, parent=parent)
    except CatalogError as error:
        _refuse(error)

    category.name = body.name.strip()
    category.parent_id = parent.id if parent else None
    if body.position is not None:
        category.position = body.position
    if body.is_active is not None:
        category.is_active = body.is_active
    audit.record(
        db,
        _actor(request, membership),
        category,
        CATEGORY_UPDATED,
        before,
        audit.snapshot(category, CATEGORY_AUDITED),
        fields=CATEGORY_AUDITED,
    )
    db.commit()
    db.refresh(category)
    return _category_response(db, membership, category)


@router.post(
    "/catalog/categories/{category_id}/deactivate",
    response_model=ItemCategoryResponse,
)
def deactivate_category(
    category_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Retire a category. Never deletes; refused while it has live children."""
    category = _category_or_404(db, membership, category_id)
    live_children = (
        scoped(db.query(func.count(ItemCategory.id)), membership)
        .filter(
            ItemCategory.parent_id == category.id,
            ItemCategory.is_active.is_(True),
        )
        .scalar()
        or 0
    )
    if live_children:
        _refuse(
            ValueError(
                f"{category.name!r} still has {live_children} active "
                f"sub-categor{'y' if live_children == 1 else 'ies'}. Retire "
                f"those first — a sub-category under a retired parent would "
                f"disappear from the tree while its items kept pointing at "
                f"it."
            )
        )
    before = audit.snapshot(category, CATEGORY_AUDITED)
    category.is_active = False
    audit.record(
        db,
        _actor(request, membership),
        category,
        CATEGORY_DEACTIVATED,
        before,
        audit.snapshot(category, CATEGORY_AUDITED),
        fields=CATEGORY_AUDITED,
    )
    db.commit()
    db.refresh(category)
    return _category_response(db, membership, category)


@router.post(
    "/catalog/categories/{category_id}/reactivate",
    response_model=ItemCategoryResponse,
)
def reactivate_category(
    category_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    category = _category_or_404(db, membership, category_id)
    before = audit.snapshot(category, CATEGORY_AUDITED)
    category.is_active = True
    audit.record(
        db,
        _actor(request, membership),
        category,
        CATEGORY_REACTIVATED,
        before,
        audit.snapshot(category, CATEGORY_AUDITED),
        fields=CATEGORY_AUDITED,
    )
    db.commit()
    db.refresh(category)
    return _category_response(db, membership, category)


@router.delete(
    "/catalog/categories/{category_id}", response_model=ItemCategoryDeleted
)
def delete_category(
    category_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Delete a category that has been switched off.

    Its items and sub-categories move to its parent, or to none when it has
    no parent, and every owner and admin is told which items need a new
    category. The only DELETE in the catalog: an item that has been on a
    quote is retired, never deleted.
    """
    category = _category_or_404(db, membership, category_id)
    try:
        result = catalog_service.delete_category(
            db, _actor(request, membership), category=category
        )
    except CatalogError as error:
        _refuse(error)
    db.commit()
    return ItemCategoryDeleted(**result)


# ─── Rental factor tables ───────────────────────────────────────────────────


@router.get(
    "/catalog/rental-factor-groups", response_model=list[RentalFactorGroupResponse]
)
def list_factor_groups(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    query = scoped(db.query(RentalFactorGroup), membership)
    if not include_inactive:
        query = query.filter(RentalFactorGroup.is_active.is_(True))
    return [
        _factor_group_response(row)
        for row in query.order_by(RentalFactorGroup.name).all()
    ]


@router.post(
    "/catalog/rental-factor-groups",
    response_model=RentalFactorGroupResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_factor_group(
    body: RentalFactorGroupWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    group = RentalFactorGroup(
        company_id=membership.company_id,
        name=body.name.strip(),
        notes=body.notes,
        is_active=True if body.is_active is None else body.is_active,
    )
    db.add(group)
    db.flush()
    audit.record(
        db,
        _actor(request, membership),
        group,
        FACTOR_GROUP_CREATED,
        after=audit.snapshot(group, FACTOR_GROUP_AUDITED),
    )
    db.commit()
    db.refresh(group)
    return _factor_group_response(group)


@router.patch(
    "/catalog/rental-factor-groups/{group_id}",
    response_model=RentalFactorGroupResponse,
)
def update_factor_group(
    group_id: uuid.UUID,
    body: RentalFactorGroupWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    group = _factor_group_or_404(db, membership, group_id)
    before = audit.snapshot(group, FACTOR_GROUP_AUDITED)
    group.name = body.name.strip()
    group.notes = body.notes
    if body.is_active is not None:
        group.is_active = body.is_active
    audit.record(
        db,
        _actor(request, membership),
        group,
        FACTOR_GROUP_UPDATED,
        before,
        audit.snapshot(group, FACTOR_GROUP_AUDITED),
        fields=FACTOR_GROUP_AUDITED,
    )
    db.commit()
    db.refresh(group)
    return _factor_group_response(group)


@router.put(
    "/catalog/rental-factor-groups/{group_id}/factors",
    response_model=RentalFactorGroupResponse,
)
def replace_factors(
    group_id: uuid.UUID,
    body: list[RentalFactorWrite],
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Replace the whole table. A `PUT`, because that is what it is.

    Per-row CRUD on a factor table would let somebody save a table that is
    momentarily wrong — 5 days at 2.8 while 7 days still says 2.0 — and the
    thing being edited is the table, not the rows.
    """
    group = _factor_group_or_404(db, membership, group_id)
    try:
        before, after = catalog_service.replace_factors(
            db, group=group, factors=[entry.model_dump() for entry in body]
        )
    except CatalogError as error:
        _unprocessable(str(error))
    if before != after:
        audit.record(
            db,
            _actor(request, membership),
            group,
            FACTOR_GROUP_FACTORS_CHANGED,
            before,
            after,
        )
    db.commit()
    db.refresh(group)
    return _factor_group_response(group)


@router.get(
    "/catalog/rental-factor-groups/{group_id}/factor",
    response_model=FactorLookupResponse,
)
def look_up_factor(
    group_id: uuid.UUID,
    days: int = Query(ge=1, le=3650, description="Rental days to price."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """What this table charges for `days` days, and which row it used.

    The row and the rule are in the response because the lookup rule is
    `[Guessing]` (SCOPE D71): "6 days → 2.8, from the 5-day entry" is a rule
    somebody can disagree with, and "2.8" is not.
    """
    group = _factor_group_or_404(db, membership, group_id)
    table = [(row.days, row.factor) for row in group.factors]
    try:
        factor, matched, rule = explain_factor(table, days)
    except FactorError as error:
        _unprocessable(str(error))
    return FactorLookupResponse(
        days=days,
        factor=factor,
        matched_days=matched,
        rule=rule,
        billable_days=billable_days(table, days),
    )


# ─── The CSV import ─────────────────────────────────────────────────────────
#
# Registered BEFORE `/catalog/items/{item_id}`: FastAPI matches routes in
# registration order, and `/catalog/items/import` would otherwise be read as
# an item id and refused as a malformed UUID.


async def _read_upload(file: UploadFile) -> bytes:
    payload = await file.read()
    if len(payload) > MAX_IMPORT_BYTES:
        _unprocessable(
            f"that file is {len(payload) // 1024} KB and the limit is "
            f"{MAX_IMPORT_BYTES // 1024} KB. A catalog import is a few "
            f"thousand rows; a file this size is usually the wrong file."
        )
    if not payload.strip():
        _unprocessable("that file is empty.")
    return payload


@router.post(
    "/catalog/items/import/preview", response_model=ImportPreviewResponse
)
async def preview_item_import(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """What the file would do. Writes nothing.

    `catalog.edit` and not `catalog.view`: a preview writes nothing, but it
    reports which SKUs exist and what they currently cost, and the person
    about to press Apply is the person who needs it.
    """
    payload = await _read_upload(file)
    try:
        plan = catalog_service.preview_import(db, membership, payload)
    except ImportFormatError as error:
        _unprocessable(str(error))
    return ImportPreviewResponse(
        rows=_plan_rows(plan),
        created=len(plan.creates),
        updated=len(plan.updates),
        errors=len(plan.errors),
        digest=plan.digest,
        delimiter=plan.delimiter,
        ignored_columns=list(plan.ignored_columns),
        notices=list(plan.notices),
    )


@router.post("/catalog/items/import", response_model=ImportApplyResponse)
async def apply_item_import(
    request: Request,
    file: UploadFile = File(...),
    digest: Optional[str] = Form(
        default=None,
        description=(
            "The digest from the preview. When given and the file no longer "
            "plans the same thing, nothing is written."
        ),
    ),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Apply the file. Creates and updates; never deletes, never deactivates
    an item the file does not mention.

    Error rows are skipped rather than failing the import: a five-row file
    with one bad row lands the four good ones, and the response says which
    was which. The alternative — all or nothing — means one typo in row 40
    of a 200-row price list wastes the other 199.
    """
    payload = await _read_upload(file)
    try:
        plan = catalog_service.apply_import(
            db,
            membership,
            payload,
            actor=_actor(request, membership),
            expected_digest=digest,
            currency=_currency_of(db, membership),
        )
    except ImportFormatError as error:
        db.rollback()
        _unprocessable(str(error))
    except CatalogError as error:
        db.rollback()
        _refuse(error)
    db.commit()
    return ImportApplyResponse(
        rows=_plan_rows(plan),
        created=len(plan.creates),
        updated=len(plan.updates),
        errors=len(plan.errors),
        applied=len(plan.creates) + len(plan.updates),
        digest=plan.digest,
        delimiter=plan.delimiter,
        ignored_columns=list(plan.ignored_columns),
    )


# ─── Items ──────────────────────────────────────────────────────────────────


def _currency_of(db: Session, membership: Membership) -> str:
    """The company's default currency, for a rate that does not name one."""
    return getattr(membership.company, "default_currency", None) or "EUR"


def _resolve_item_references(
    db: Session,
    membership: Membership,
    body: ItemWrite,
) -> tuple[Optional[ItemCategory], Optional[Unit], Optional[RentalFactorGroup]]:
    """Check everything the item points at. Refusals name the value.

    Active rows only: pointing a new item at a retired category or a switched
    -off unit produces an item that cannot be priced and a screen that does
    not say why.
    """
    category = None
    if body.category_id is not None:
        category = _category_or_404(db, membership, body.category_id)
        if not category.is_active:
            _unprocessable(
                f"the category {category.name!r} is retired. Reactivate it, "
                f"or file this item somewhere live."
            )

    unit = None
    if body.unit_id is not None:
        unit = _unit_or_404(db, membership, body.unit_id)
        if not unit.is_active:
            _unprocessable(
                f"the unit {item_names.unit_label(unit)!r} is switched off. An item whose "
                f"unit is off has no period to be priced per."
            )

    group = None
    if body.rental_factor_group_id is not None:
        group = _factor_group_or_404(db, membership, body.rental_factor_group_id)
        if not group.is_active:
            _unprocessable(
                f"the factor table {group.name!r} is retired. Pick another, "
                f"or reactivate it."
            )

    if body.default_tax_class:
        known = (
            scoped(db.query(TaxClass), membership)
            .filter(
                TaxClass.key == body.default_tax_class,
                TaxClass.is_active.is_(True),
            )
            .first()
        )
        if known is None:
            _unprocessable(
                f"{body.default_tax_class!r} is not one of this company's "
                f"active tax classes. Settings → Tax lists them; an item "
                f"whose class does not resolve cannot be priced on a "
                f"document."
            )

    if body.rebilled_cost and body.kind != REBILLED_COST_KIND:
        _unprocessable(
            f"`rebilled_cost` only means something on a "
            f"{REBILLED_COST_KIND!r} item (SCOPE §4.1) — it marks a cost "
            f"passed through rather than a service sold. This item is "
            f"{body.kind!r}."
        )

    return category, unit, group


@router.get("/catalog/items", response_model=ItemPage)
def list_items(
    search: Optional[str] = Query(default=None, max_length=255),
    kind: Optional[list[str]] = Query(
        default=None,
        description="One kind, or several (`kind=travel&kind=fee`, the Other items tab).",
    ),
    category_id: Optional[uuid.UUID] = Query(default=None),
    rental_factor_group_id: Optional[uuid.UUID] = Query(default=None),
    owned: Optional[bool] = Query(
        default=None,
        description="CAT-1, the Equipment tab: only items you own (true) or not (false). Needs devices.view.",
    ),
    sort: str = Query(default="kind", pattern="^(kind|name|category|owned)$"),
    include_inactive: bool = False,
    german_missing: bool = Query(
        default=False,
        description="UI-2: only items without a German name (saved before German was switched on).",
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """Search by SKU or either name; filter by kind, category or factor table.

    One `search` over three columns rather than three filters: somebody
    looking for a camera types "Alexa" and does not know whether it was
    filed under the German or the English name.
    """
    query = scoped(db.query(Item), membership)
    if not include_inactive:
        query = query.filter(Item.is_active.is_(True))
    if kind:
        query = query.filter(Item.kind.in_(kind))
    if category_id is not None:
        query = query.filter(Item.category_id == category_id)
    if rental_factor_group_id is not None:
        query = query.filter(Item.rental_factor_group_id == rental_factor_group_id)
    if search and search.strip():
        needle = f"%{search.strip().lower()}%"
        query = query.filter(
            or_(
                func.lower(Item.sku).like(needle),
                func.lower(Item.name_de).like(needle),
                func.lower(Item.name_en).like(needle),
            )
        )
    if german_missing:
        # UI-2: items saved before the company switched German on.
        query = query.filter(or_(Item.name_de.is_(None), func.btrim(Item.name_de) == ""))

    if owned is not None:
        if not membership.can(OWNERSHIP_VIEW):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        mine = db.query(Device.catalog_item_id).filter(
            Device.company_id == membership.company_id, Device.is_active.is_(True)
        )
        query = query.filter(Item.id.in_(mine) if owned else Item.id.notin_(mine))

    total = query.count()
    # Sorted by what the list SHOWS (UI-2): the interface's display name.
    shown = func.lower(item_names.display_name_sql(Item.name_en, Item.name_de))
    if sort == "name":
        order = (shown, Item.id)
    elif sort == "category":
        query = query.outerjoin(ItemCategory, ItemCategory.id == Item.category_id)
        order = (func.lower(ItemCategory.name).nulls_last(), shown, Item.id)
    elif sort == "owned":
        if not membership.can(OWNERSHIP_VIEW):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
        query = query.outerjoin(
            Device, (Device.catalog_item_id == Item.id) & Device.is_active.is_(True)
        )
        order = (Device.quantity_owned.desc().nulls_last(), shown, Item.id)
    else:
        order = (Item.kind, shown, Item.id)
    rows = query.order_by(*order).limit(limit).offset(offset).all()
    return ItemPage(
        items=_with_ownership(
            db, membership, rows, [_plain_item_response(db, membership, row) for row in rows], detail=False
        ),
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/catalog/items", response_model=ItemResponse, status_code=status.HTTP_201_CREATED
)
def create_item(
    body: ItemCreate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    problem = item_names.check_names(
        body.name_en, body.name_de, setting=membership.company.item_name_languages
    )
    if problem:
        _unprocessable(problem)
    category, unit, group = _resolve_item_references(db, membership, body)
    if body.owned:
        _ownership_editor(membership)
        if body.kind != "equipment_rental":
            _unprocessable(
                "Only equipment can be owned. Untick \"I own this\", or make this an equipment item."
            )
        _writes_purchase_price(membership, (body.ownership or OwnershipWrite()).model_dump())
    if body.sku:
        clash = scoped(db.query(Item), membership).filter(Item.sku == body.sku).first()
        if clash is not None:
            _refuse(
                ValueError(
                    f"the SKU {body.sku!r} already belongs to "
                    f"{item_names.item_name(clash)!r}. An SKU identifies one item."
                )
            )

    item = Item(
        company_id=membership.company_id,
        sku=body.sku,
        name_en=item_names.clean(body.name_en),
        name_de=item_names.clean(body.name_de),
        kind=body.kind,
        category_id=category.id if category else None,
        description_internal=body.description_internal,
        description_customer=body.description_customer,
        unit_id=unit.id if unit else None,
        default_tax_class=body.default_tax_class,
        rental_factor_group_id=group.id if group else None,
        revenue_account=body.revenue_account,
        expense_account=body.expense_account,
        rebilled_cost=body.rebilled_cost,
        notes=body.notes,
        is_active=True if body.is_active is None else body.is_active,
    )
    db.add(item)
    db.flush()
    if body.rates is not None:
        try:
            catalog_service.replace_rates(
                db,
                item=item,
                rates=[rate.model_dump() for rate in body.rates],
                currency=_currency_of(db, membership),
            )
        except CatalogError as error:
            db.rollback()
            _unprocessable(str(error))
    audit.record(
        db,
        _actor(request, membership),
        item,
        ITEM_CREATED,
        after=audit.snapshot(item, ITEM_AUDITED),
    )
    if body.owned:
        try:
            device_service.create_ownership(
                db, item, actor=_actor(request, membership), **(body.ownership or OwnershipWrite()).model_dump()
            )
        except device_service.DeviceError as error:
            db.rollback()
            _device_error(error)
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.get("/catalog/items/export.csv")
def export_items(
    include_inactive: bool = False,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """The catalog as the import's own CSV (CAT-1, Catalog → Settings →
    Import / Export): `sku;name_en;name_de;kind;category;unit;bill_rate_day;
    cost_rate_day;tax_class;active`, `;`, UTF-8 with a BOM, amounts with a
    decimal comma. The category is the item's own (leaf) name, the unit its
    key — what the import matches on. An item without an SKU is exported
    with an empty one; the import needs one to bring it back."""
    import csv
    import io

    from fastapi.responses import Response

    query = scoped(db.query(Item), membership)
    if not include_inactive:
        query = query.filter(Item.is_active.is_(True))
    rows = query.order_by(Item.kind, func.lower(Item.name_en), Item.id).all()
    categories = dict(
        scoped(db.query(ItemCategory.id, ItemCategory.name), membership).all()
    )
    units = dict(scoped(db.query(Unit.id, Unit.key), membership).all())

    def amount(item: Item, rate_type: str) -> str:
        value = catalog_service.rate_of(item, rate_type=rate_type, period_unit="day")
        return format(value, "f").replace(".", ",") if value is not None else ""

    buffer = io.StringIO()
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(
        ["sku", "name_en", "name_de", "kind", "category", "unit", "bill_rate_day", "cost_rate_day", "tax_class", "active"]
    )
    for item in rows:
        writer.writerow(
            [
                item.sku or "",
                item.name_en,
                item.name_de or "",
                item.kind,
                categories.get(item.category_id, ""),
                units.get(item.unit_id, ""),
                amount(item, "bill"),
                amount(item, "cost"),
                item.default_tax_class or "",
                "ja" if item.is_active else "nein",
            ]
        )
    return Response(
        content="\ufeff".encode("utf-8") + buffer.getvalue().encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="catalog.csv"'},
    )


@router.get("/catalog/items/by-device/{device_id}", response_model=ItemForDevice)
def item_for_device(
    device_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """The item a device is the ownership of — where an old
    `/gear/{device id}` link goes (CAT-1). Needs `devices.view` too."""
    if not membership.can(OWNERSHIP_VIEW):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    device = scoped(db.query(Device), membership).filter(Device.id == device_id).first()
    if device is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    return ItemForDevice(item_id=device.catalog_item_id)


@router.post(
    "/catalog/items/{item_id}/ownership",
    response_model=ItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def own_item(
    item_id: uuid.UUID,
    body: OwnershipWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """"I own this": the ownership part of an equipment item, one
    `item.ownership_created` event. A second call is refused with a
    sentence; an item owned before and retired is owned again."""
    _ownership_editor(membership)
    item = _item_or_404(db, membership, item_id)
    _writes_purchase_price(membership, body.model_dump())
    try:
        device_service.create_ownership(db, item, actor=_actor(request, membership), **body.model_dump())
    except device_service.DeviceError as error:
        db.rollback()
        _device_error(error)
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.patch("/catalog/items/{item_id}/ownership", response_model=ItemResponse)
def update_ownership(
    item_id: uuid.UUID,
    body: OwnershipUpdate,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """Quantity, purchase price and date, weight, size, notes. The quantity
    is its own event (`device.quantity_set`), as on the old gear page."""
    _ownership_editor(membership)
    item = _item_or_404(db, membership, item_id)
    device = device_service.ownership_of(db, item)
    if device is None or not device.is_active:
        _unprocessable(f"You do not own {item_names.item_name(item)}. Click I own this first.")
    changes = body.model_dump(exclude_unset=True)
    _writes_purchase_price(membership, changes)
    try:
        device_service.update_device(db, device, actor=_actor(request, membership), changes=changes)
    except device_service.DeviceError as error:
        db.rollback()
        _device_error(error)
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.post("/catalog/items/{item_id}/ownership/retire", response_model=ItemResponse)
def retire_ownership(
    item_id: uuid.UUID,
    body: OwnershipRetire,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """"I no longer own this": the ownership goes inactive with a note; the
    item stays and can still be priced. Refused while future scheduled or
    booked bookings exist, listing them. There is no DELETE."""
    _ownership_editor(membership)
    item = _item_or_404(db, membership, item_id)
    try:
        device_service.retire_ownership(db, item, actor=_actor(request, membership), note=body.note)
    except device_service.DeviceError as error:
        db.rollback()
        _device_error(error)
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.get("/catalog/items/{item_id}/people", response_model=ItemPeople)
def item_people(
    item_id: uuid.UUID,
    confirmed: Optional[bool] = Query(default=None, description="Only confirmed (true) or self-reported (false) roles."),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    """Every crew contact who holds this role, by name: Team chip, confirmed
    or self-reported, own day rate else the typical one and which applies.
    Read-only. 404 without `parties.view` (D111) and for a non-labor item."""
    if not membership.can(PEOPLE_VIEW):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    item = _item_or_404(db, membership, item_id)
    if item.kind != "labor":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    query = (
        db.query(PartyCrewRole, Party)
        .join(Party, Party.id == PartyCrewRole.party_id)
        .filter(PartyCrewRole.item_id == item.id, *_holders(membership.company_id))
    )
    if confirmed is not None:
        query = query.filter(PartyCrewRole.confirmed.is_(confirmed))
    rows = query.order_by(*party_service.sort_key_columns()).all()
    typical = crew_roles_service.typical_rates(db, membership.company_id, [item.id])[item.id]
    visible = membership.can(crew_roles_service.RATE_PERMISSION)
    people = []
    for role, party in rows:
        rate = crew_roles_service.effective(role.own_day_rate, typical)
        people.append(
            ItemPerson(
                party_id=party.id,
                name=party.name,
                is_team_member=party.user_id is not None,
                confirmed=role.confirmed,
                rate_source=rate.source,
                own_day_rate=rate.own if visible else None,
                typical_day_rate=rate.typical if visible else None,
                effective_day_rate=rate.effective if visible else None,
            )
        )
    return ItemPeople(item_id=item.id, rates_visible=visible, people=people)


# ─── The picture (UI-2) ─────────────────────────────────────────────────────


@router.post("/catalog/items/{item_id}/image", response_model=ItemResponse)
async def upload_item_image(
    item_id: uuid.UUID,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Upload or replace the item's picture, any kind of item, owned or not.

    JPEG, PNG or WebP by CONTENT (the file name and the browser's type are
    not trusted), at most 5 MB, resized and given a thumbnail; stored
    through the API like the logo and served through the object proxy. The
    old objects are kept and the old key is in the audit event.
    """
    item = _item_or_404(db, membership, item_id)
    payload = await file.read(item_images.MAX_IMAGE_BYTES + 1)
    try:
        key = item_images.store(membership.company_id, item.id, payload)
    except item_images.ImageRefused as error:
        _unprocessable(str(error))
    catalog_service.set_item_image(db, item, actor=_actor(request, membership), key=key)
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.post("/catalog/items/{item_id}/image/remove", response_model=ItemResponse)
def remove_item_image(
    item_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """The item shows its initials again. The stored objects are kept (the
    old key is in the audit event), as a replaced logo's are."""
    item = _item_or_404(db, membership, item_id)
    catalog_service.set_item_image(db, item, actor=_actor(request, membership), key=None)
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.get("/catalog/items/{item_id}", response_model=ItemResponse)
def read_item(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.view")),
):
    return _item_response(db, membership, _item_or_404(db, membership, item_id))


@router.patch("/catalog/items/{item_id}", response_model=ItemResponse)
def update_item(
    item_id: uuid.UUID,
    body: ItemWrite,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    item = _item_or_404(db, membership, item_id)
    problem = item_names.check_names(
        body.name_en,
        body.name_de,
        setting=membership.company.item_name_languages,
        # An item saved before German was switched on stays valid without
        # one (it is listed under "German name missing"); once it has a
        # German name, it cannot lose it while German is on.
        had_german=bool(item_names.clean(item.name_de)),
    )
    if problem:
        _unprocessable(problem)
    category, unit, group = _resolve_item_references(db, membership, body)
    if body.kind != item.kind and item.kind == "equipment_rental" and device_service.ownership_of(db, item):
        _unprocessable(
            f"{item_names.item_name(item)} is gear you own or owned, so it stays equipment. Keep the kind "
            f"Equipment rental, or create a separate item of the other kind."
        )
    if body.sku:
        clash = (
            scoped(db.query(Item), membership)
            .filter(Item.sku == body.sku, Item.id != item.id)
            .first()
        )
        if clash is not None:
            _refuse(
                ValueError(
                    f"the SKU {body.sku!r} already belongs to "
                    f"{item_names.item_name(clash)!r}. An SKU identifies one item."
                )
            )

    before = audit.snapshot(item, ITEM_AUDITED)
    item.sku = body.sku
    item.name_en = item_names.clean(body.name_en)
    item.name_de = item_names.clean(body.name_de)
    item.kind = body.kind
    item.category_id = category.id if category else None
    item.description_internal = body.description_internal
    item.description_customer = body.description_customer
    item.unit_id = unit.id if unit else None
    item.default_tax_class = body.default_tax_class
    item.rental_factor_group_id = group.id if group else None
    item.revenue_account = body.revenue_account
    item.expense_account = body.expense_account
    item.rebilled_cost = body.rebilled_cost
    item.notes = body.notes
    if body.is_active is not None:
        item.is_active = body.is_active

    rate_before = rate_after = None
    if body.rates is not None:
        try:
            rate_before, rate_after = catalog_service.replace_rates(
                db,
                item=item,
                rates=[rate.model_dump() for rate in body.rates],
                currency=_currency_of(db, membership),
            )
        except CatalogError as error:
            db.rollback()
            _unprocessable(str(error))

    audit.record(
        db,
        _actor(request, membership),
        item,
        ITEM_UPDATED,
        before,
        audit.snapshot(item, ITEM_AUDITED),
        fields=ITEM_AUDITED,
    )
    if rate_after is not None and rate_before != rate_after:
        audit.record(
            db,
            _actor(request, membership),
            item,
            ITEM_RATES_CHANGED,
            rate_before,
            rate_after,
        )
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.put(
    "/catalog/items/{item_id}/rates", response_model=list[ItemRateResponse]
)
def replace_item_rates(
    item_id: uuid.UUID,
    body: list[ItemRateWrite],
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Replace an item's whole rate set. The one sub-resource items have.

    A `PUT` with the full set for the same reason the factor table is one:
    the thing being edited is "what this item costs", and a half-saved
    version of that is a price nobody agreed to.
    """
    item = _item_or_404(db, membership, item_id)
    try:
        before, after = catalog_service.replace_rates(
            db,
            item=item,
            rates=[rate.model_dump() for rate in body],
            currency=_currency_of(db, membership),
        )
    except CatalogError as error:
        db.rollback()
        _unprocessable(str(error))
    if before != after:
        audit.record(
            db,
            _actor(request, membership),
            item,
            ITEM_RATES_CHANGED,
            before,
            after,
        )
    db.commit()
    db.refresh(item)
    return [
        ItemRateResponse.model_validate(rate)
        for rate in sorted(item.rates, key=lambda row: (row.rate_type, row.period_unit))
    ]


@router.post("/catalog/items/{item_id}/deactivate", response_model=ItemResponse)
def deactivate_item(
    item_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    """Retire an item. Never deletes — it may be on a document already."""
    item = _item_or_404(db, membership, item_id)
    before = audit.snapshot(item, ITEM_AUDITED)
    item.is_active = False
    audit.record(
        db,
        _actor(request, membership),
        item,
        ITEM_DEACTIVATED,
        before,
        audit.snapshot(item, ITEM_AUDITED),
        fields=ITEM_AUDITED,
    )
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)


@router.post("/catalog/items/{item_id}/reactivate", response_model=ItemResponse)
def reactivate_item(
    item_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    membership: Membership = Depends(require("catalog.edit")),
):
    item = _item_or_404(db, membership, item_id)
    before = audit.snapshot(item, ITEM_AUDITED)
    item.is_active = True
    audit.record(
        db,
        _actor(request, membership),
        item,
        ITEM_REACTIVATED,
        before,
        audit.snapshot(item, ITEM_AUDITED),
        fields=ITEM_AUDITED,
    )
    db.commit()
    db.refresh(item)
    return _item_response(db, membership, item)
