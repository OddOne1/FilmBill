"""Document themes, layouts, images and the preview (D1).

The layout's shape is typed here so the web app gets generated types for it
(rule 10), but the RULES — widths that fit, R1, depth, free containers — are
the engine's (`billing/documents`), which answers in sentences. So the types
are deliberately loose where a rule could be broken: a width's value is any
number, a colour any short string, a block's settings an open object whose
contents each block type checks itself.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

WidthUnit = Literal["cols", "mm", "percent", "fill"]
TitleSource = Literal["auto", "manual"]
LayoutKind = Literal["sheet", "letter"]
SampleSize = Literal[5, 10, 25, 40]


# ─── the layout's shape ─────────────────────────────────────────────────────


class BlockWidth(BaseModel):
    unit: WidthUnit = "cols"
    value: Optional[float] = None


class BlockTitle(BaseModel):
    text: str = Field(default="", max_length=500)
    source: TitleSource = "auto"


class BlockStyle(BaseModel):
    """The four colours a block may override (a theme token or a hex), and
    whether it has an outline. Nothing else."""

    outline: bool = True
    outline_color: Optional[str] = Field(default=None, max_length=32)
    background: Optional[str] = Field(default=None, max_length=32)
    header_background: Optional[str] = Field(default=None, max_length=32)
    font_color: Optional[str] = Field(default=None, max_length=32)


class BlockFrame(BaseModel):
    """A child's place inside a free container, in mm."""

    x: float = 0
    y: float = 0
    w: float = 0
    h: float = 0


class LayoutBlock(BaseModel):
    id: str = Field(max_length=64)
    type: str = Field(max_length=32)
    width: BlockWidth = Field(default_factory=BlockWidth)
    title: BlockTitle = Field(default_factory=BlockTitle)
    style: BlockStyle = Field(default_factory=BlockStyle)
    #: Each block type's own options; checked by the engine.
    settings: dict[str, Any] = Field(default_factory=dict)
    #: Inside a free container only.
    frame: Optional[BlockFrame] = None
    #: A flow container's content.
    rows: Optional[list["LayoutRow"]] = Field(default=None, max_length=60)
    #: A free container's content.
    items: Optional[list["LayoutBlock"]] = Field(default=None, max_length=60)


class LayoutRow(BaseModel):
    id: str = Field(max_length=64)
    blocks: list[LayoutBlock] = Field(default_factory=list, max_length=24)


LayoutBlock.model_rebuild()


class PageMargins(BaseModel):
    top: float = 12
    right: float = 12
    bottom: float = 14
    left: float = 12


class LayoutPage(BaseModel):
    size: Literal["A4", "Letter"] = "A4"
    orientation: Literal["portrait", "landscape"] = "portrait"
    margins_mm: PageMargins = Field(default_factory=PageMargins)
    page_numbers: bool = True
    column_gap_mm: float = 4
    row_gap_mm: float = 4


class LayoutContent(BaseModel):
    """The page and the rows: what the editor edits and the engine checks."""

    model_config = ConfigDict(extra="forbid")

    page: LayoutPage = Field(default_factory=LayoutPage)
    rows: list[LayoutRow] = Field(default_factory=list, max_length=120)


# ─── themes ─────────────────────────────────────────────────────────────────


class TextStyle(BaseModel):
    font: Literal["heading", "body"] = "body"
    size_pt: float = 10
    weight: int = 400
    line_height: float = 1.35
    #: A palette token or a hex colour.
    color: str = Field(default="text", max_length=32)
    uppercase: bool = False


class ThemeContent(BaseModel):
    palette: dict[str, str] = Field(default_factory=dict)
    fonts: dict[str, str] = Field(default_factory=dict)
    text_styles: dict[str, TextStyle] = Field(default_factory=dict)


class ThemeCreate(ThemeContent):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)


class ThemeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    palette: Optional[dict[str, str]] = None
    fonts: Optional[dict[str, str]] = None
    text_styles: Optional[dict[str, TextStyle]] = None


class ThemeDuplicate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)


class ThemeResponse(ThemeContent):
    id: uuid.UUID
    name: str
    is_default: bool
    is_active: bool
    schema_version: int
    #: Active layouts using this theme by name.
    used_by: list[str]
    #: Document types this theme is the favourite for.
    favourite_for: list[str]
    created_at: dt.datetime
    updated_at: dt.datetime


class ThemeFavourite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: Literal["quote", "invoice", "credit_note", "call_sheet", "purchase_order", "delivery_note", "equipment_list", "order_confirmation", "dunning_letter", "overtime_sheet", "letter"]


class ThemeList(BaseModel):
    themes: list[ThemeResponse]


# ─── layouts ────────────────────────────────────────────────────────────────


class LayoutCreate(LayoutContent):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    kind: LayoutKind = "sheet"
    theme_id: Optional[uuid.UUID] = None


class LayoutUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    theme_id: Optional[uuid.UUID] = None
    page: Optional[LayoutPage] = None
    rows: Optional[list[LayoutRow]] = Field(default=None, max_length=120)
    #: The version the editor loaded; a save over a newer one is refused.
    expected_version: Optional[int] = None


class LayoutDuplicate(ThemeDuplicate):
    pass


class LayoutSummary(BaseModel):
    id: uuid.UUID
    name: str
    kind: LayoutKind
    theme_id: Optional[uuid.UUID]
    theme_name: Optional[str]
    version: int
    is_active: bool
    block_count: int
    updated_at: dt.datetime


class LayoutResponse(LayoutSummary):
    page: LayoutPage
    rows: list[LayoutRow]
    schema_version: int
    created_at: dt.datetime


class LayoutList(BaseModel):
    layouts: list[LayoutSummary]


class LayoutProblem(BaseModel):
    block_id: Optional[str]
    message: str


class LayoutCheck(BaseModel):
    """What the editor asks before it applies a drag or a keyboard move."""

    ok: bool
    problems: list[LayoutProblem]
    #: The page's row width, so the editor can draw a block's width to scale.
    content_width_mm: float
    widths_mm: dict[str, float]
    flowing: dict[str, bool]
    levels: dict[str, int]


# ─── images ─────────────────────────────────────────────────────────────────


class AssetResponse(BaseModel):
    id: uuid.UUID
    content_type: str
    bytes: int
    width: int
    height: int
    alt_text: Optional[str]
    original_name: Optional[str]
    #: A token-scoped URL for the editor's thumbnail (the object proxy).
    url: Optional[str]
    is_active: bool
    used_by: list[str]
    created_at: dt.datetime


class AssetList(BaseModel):
    assets: list[AssetResponse]


class CompanyLogoResponse(BaseModel):
    #: A token-scoped URL of the logo the letterhead prints when a layout
    #: names no picture of its own. Null when there is none it can print.
    url: Optional[str]


# ─── preview and the catalog ────────────────────────────────────────────────


class PreviewRequest(LayoutContent):
    """An UNSAVED layout: the editor previews what is on screen."""

    model_config = ConfigDict(extra="forbid")

    theme_id: Optional[uuid.UUID] = None
    theme: Optional[ThemeContent] = None
    sample_size: SampleSize = 10


class PreviewResponse(BaseModel):
    html: str
    warnings: list[str]


class BlockTypeInfo(BaseModel):
    type: str
    label: str
    description: str
    #: "fixed", "flowing", or "depends" (a container: from its content).
    behaviour: Literal["fixed", "flowing", "depends"]
    default_block: LayoutBlock


class FontInfo(BaseModel):
    id: str
    label: str
    category: str


class NamedToken(BaseModel):
    name: str
    label: str


class DesignCatalog(BaseModel):
    blocks: list[BlockTypeInfo]
    fonts: list[FontInfo]
    palette_tokens: list[NamedToken]
    text_styles: list[NamedToken]
    default_theme: ThemeContent
    default_page: LayoutPage
    sample_sizes: list[int]
    max_depth: int


# ─── letter layouts (DD2): quotes, invoices, credit notes ───────────────────

LetterDocType = Literal["quote", "invoice", "credit_note", "purchase_order", "delivery_note", "equipment_list", "order_confirmation", "dunning_letter", "overtime_sheet", "letter"]
LetterLanguage = Literal["de", "en"]


class LetterPlace(BaseModel):
    """Column, row, width and height on the 12-column grid of 5 mm rows."""

    model_config = ConfigDict(extra="forbid")

    x: int = Field(ge=0, le=11)
    y: int = Field(ge=0, le=199)
    w: int = Field(ge=1, le=12)
    h: int = Field(ge=1, le=60)


LetterItemColumn = Literal["description", "amount", "days", "price", "discount", "vat"]


class LetterBlockSettings(BaseModel):
    """What can be set on a letter block; a value left out is the standard
    page's look. `size_pt` and `align` are the Title's, `separate` is the
    Totals', the `logo_` ones the letterhead's (how the picture fills the logo
    box, what is cut off each side in percent, and another picture than the
    company's logo), `column_order` and `hidden_columns` the items table's (the name is
    always first and the sum always last), and a block ignores the ones that
    are not its own."""

    model_config = ConfigDict(extra="forbid")

    size_pt: Optional[int] = Field(default=None, ge=8, le=36)
    align: Optional[Literal["left", "center", "right"]] = None
    separate: Optional[bool] = None
    logo_fit: Optional[Literal["contain", "stretch"]] = None
    logo_crop_left: Optional[int] = Field(default=None, ge=0, le=90)
    logo_crop_top: Optional[int] = Field(default=None, ge=0, le=90)
    logo_crop_right: Optional[int] = Field(default=None, ge=0, le=90)
    logo_crop_bottom: Optional[int] = Field(default=None, ge=0, le=90)
    logo_asset_id: Optional[uuid.UUID] = None
    column_order: Optional[list[LetterItemColumn]] = Field(default=None, max_length=6)
    hidden_columns: Optional[list[LetterItemColumn]] = Field(default=None, max_length=6)

    @model_validator(mode="after")
    def _some_of_the_logo_is_left(self):
        """Opposite sides together leave at least a tenth of the picture."""
        for one, other in (("left", "right"), ("top", "bottom")):
            cut = (getattr(self, f"logo_crop_{one}") or 0) + (getattr(self, f"logo_crop_{other}") or 0)
            if cut > 90:
                raise ValueError("Your logo is cut off too far. Keep at least a tenth of the picture.")
        return self


class LetterBlockContent(BaseModel):
    settings: Optional[LetterBlockSettings] = None
    id: str = Field(max_length=64)
    type: str = Field(max_length=32)
    #: Left out: the block follows the one before it at full width.
    place: Optional[LetterPlace] = None


class LetterPage(BaseModel):
    preset: str = Field(default="din5008_b", max_length=32)


class LetterLayoutCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    theme_id: Optional[uuid.UUID] = None
    page: Optional[LetterPage] = None
    #: Left out: a copy of the standard page.
    blocks: Optional[list[LetterBlockContent]] = Field(default=None, max_length=40)


class LetterLayoutUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    theme_id: Optional[uuid.UUID] = None
    page: Optional[LetterPage] = None
    blocks: Optional[list[LetterBlockContent]] = Field(default=None, max_length=40)
    expected_version: Optional[int] = None


class LetterUse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: LetterDocType
    #: Left out: every language that has no layout of its own.
    language: Optional[LetterLanguage] = None


class LetterAssignment(BaseModel):
    doc_type: LetterDocType
    language: Optional[LetterLanguage]
    layout_id: uuid.UUID


class LetterAssignmentList(BaseModel):
    assignments: list[LetterAssignment]


class LetterLayoutResponse(BaseModel):
    id: uuid.UUID
    name: str
    theme_id: Optional[uuid.UUID]
    theme_name: Optional[str]
    version: int
    is_active: bool
    page: LetterPage
    blocks: list[LetterBlockContent]
    used_for: list[LetterAssignment]
    updated_at: dt.datetime


class LetterLayoutList(BaseModel):
    layouts: list[LetterLayoutResponse]


class LetterBlockInfo(BaseModel):
    type: str
    label: str
    zone: Literal["head", "body", "footer"]
    #: Whether the designer may place it on the grid.
    movable: bool


class LetterGrid(BaseModel):
    columns: int
    row_mm: int


class LetterDocTypeInfo(BaseModel):
    doc_type: LetterDocType
    #: The block types a layout for this document cannot do without.
    required: list[str]
    #: Item columns this document prints even when the layout hides them.
    locked_columns: list[LetterItemColumn]
    #: Item columns this document has nothing to put in, so the designer does not offer them.
    absent_columns: list[LetterItemColumn]
    standard_blocks: list[LetterBlockContent]
    #: Block types that would print nothing on this document, so the designer does not offer them.
    absent_blocks: list[str] = []


class LetterCatalog(BaseModel):
    grid: LetterGrid
    blocks: list[LetterBlockInfo]
    doc_types: list[LetterDocTypeInfo]
    #: The item columns that can be hidden or reordered, in standard order.
    item_columns: list[LetterItemColumn]
    languages: list[LetterLanguage]
    presets: list[str]


class LetterPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: LetterDocType = "quote"
    language: LetterLanguage = "de"
    theme_id: Optional[uuid.UUID] = None
    page: Optional[LetterPage] = None
    #: How the head is previewed; on a document it is chosen there.
    head_style: Literal["letter", "compact"] = "letter"
    #: Left out: the standard page.
    blocks: Optional[list[LetterBlockContent]] = Field(default=None, max_length=40)


# ─── email layouts (DD4) ─────────────────────────────────────────────────────

MailBlockType = Literal["logo", "message", "summary", "button", "text", "signature", "image", "divider", "footer"]


MailDocType = Literal[
    "quote", "invoice", "credit_note", "reminder", "call_sheet", "crew", "purchase_order", "order_confirmation",
    "delivery_note", "equipment_list", "letter",
]


class MailBlockSettings(BaseModel):
    """What can be set on an email block; a block ignores what is not its own.
    `label_*` and `url` are the button's, `text_*` the free text's, `width` and
    `asset_id` the logo's and the picture's, `show_bank` the company details'."""

    model_config = ConfigDict(extra="forbid")

    align: Optional[Literal["left", "center", "right"]] = None
    width: Optional[int] = Field(default=None, ge=60, le=536)
    asset_id: Optional[uuid.UUID] = None
    label_de: Optional[str] = Field(default=None, max_length=80)
    label_en: Optional[str] = Field(default=None, max_length=80)
    url: Optional[str] = Field(default=None, max_length=500)
    colour: Optional[Literal["accent", "primary"]] = None
    text_de: Optional[str] = Field(default=None, max_length=2000)
    text_en: Optional[str] = Field(default=None, max_length=2000)
    show_bank: Optional[bool] = None


class MailBlockContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(max_length=64)
    type: MailBlockType
    settings: Optional[MailBlockSettings] = None


class MailBlockInfo(BaseModel):
    type: MailBlockType
    label: str
    #: A saved layout needs it.
    required: bool
    #: At most one in a layout.
    single: bool


class MailCatalog(BaseModel):
    blocks: list[MailBlockInfo]
    default_blocks: list[MailBlockContent]
    logo_width: tuple[int, int]
    default_logo_width: int
    image_width: tuple[int, int]


class MailLayoutCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    theme_id: Optional[uuid.UUID] = None
    #: Left out: logo, message, document summary and company details.
    blocks: Optional[list[MailBlockContent]] = Field(default=None, max_length=20)


class MailLayoutUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    theme_id: Optional[uuid.UUID] = None
    blocks: Optional[list[MailBlockContent]] = Field(default=None, max_length=20)
    expected_version: Optional[int] = None


class MailUse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: MailDocType
    #: Left out: every language that has no layout of its own.
    language: Optional[LetterLanguage] = None


class MailAssignment(BaseModel):
    doc_type: MailDocType
    language: Optional[LetterLanguage]
    layout_id: uuid.UUID


class MailAssignmentList(BaseModel):
    assignments: list[MailAssignment]


class MailLayoutResponse(BaseModel):
    id: uuid.UUID
    name: str
    theme_id: Optional[uuid.UUID]
    theme_name: Optional[str]
    version: int
    is_active: bool
    blocks: list[MailBlockContent]
    used_for: list[MailAssignment]
    updated_at: dt.datetime


class MailLayoutList(BaseModel):
    layouts: list[MailLayoutResponse]


class MailPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    doc_type: MailDocType = "quote"
    language: LetterLanguage = "de"
    theme_id: Optional[uuid.UUID] = None
    #: Left out: the blocks a new layout starts with.
    blocks: Optional[list[MailBlockContent]] = Field(default=None, max_length=20)


class MailPreviewResponse(BaseModel):
    subject: str
    #: The mail as it is sent, except that its pictures are written into it.
    html: str
    #: The plain-text part, for mail programs that show no HTML.
    text: str
    warnings: list[str]
