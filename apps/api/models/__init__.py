from .user import User
from .activity import ActivityLog, Notification, NotificationType
from .site_settings import SiteSettings
from .email_settings import EmailSettings
from .mail_log import MailLog
from .calendar_sync import (
    CalendarConnection,
    CalendarEventLink,
    CalendarFeedToken,
    CalendarProjectOverride,
    CalendarSyncPrefs,
    ExternalBusy,
)
from .dashboard import DashboardSnooze, UserDashboard
# Imported here and not only where they are used: alembic/env.py does
# `import models` and reads `Base.metadata`, so a model that is not re-exported
# from this file is invisible to `alembic check` — which is the job that would
# otherwise not notice a table with no migration behind it (CLAUDE.md 17d).
from .company import (
    Company,
    CompanyBankAccount,
    CompanyMembership,
    CompanyRole,
    CompanyScoped,
)
from .number_series import NumberAllocation, NumberSeries
from .audit import AuditEvent
from .tax import TaxClass, TaxCode, TaxRule
from .catalog import (
    Item,
    ItemCategory,
    ItemRate,
    RentalFactor,
    RentalFactorGroup,
    Unit,
)
from .project import (
    Budget,
    BudgetActual,
    BudgetAdjustment,
    BudgetCommitment,
    BudgetGlobal,
    BudgetLine,
    BudgetSection,
    Project,
    ProjectBlock,
    ProjectDay,
    ProjectFinanceAccess,
    ProjectStop,
)
from .crew import CrewAssignment, CrewAssignmentDay, CrewUnavailability, PartyCrewRole
from .device import Device, DeviceAlternative, DeviceAssociation, DeviceUnit
from .gear import GearBooking, GearBookingDay
from .location import HotelStay, Location, LocationAttachment, ProjectLocation, RestaurantBooking
from .document_design import DocumentAsset, DocumentLayout, DocumentLayoutAssignment, DocumentTheme, DocumentThemeFavourite
from .call_sheet import CallSheet, CallSheetEvent, CallSheetRevision
from .call_sheet_approval import CallSheetApproval, CallSheetDelivery
from .company_entry import CompanyEntry, CompanyEntryGear, CompanyEntryPerson
from .year_plan import YearPlan, YearPlanCell, YearPlanEntry
from .crew_link import CrewLink, CrewLinkEvent
from .dunning import DunningNotice, DunningSettings
from .recurring import RecurringInvoice
from .deliverable import Deliverable, DeliverableRound
from .note import NoteAttachment, NoteMention, ProjectNote
from .receipt import Receipt
from .vault import VaultFile, VaultFileVersion, VaultFolder, VaultFolderAccess
from .task import ProjectTask, TaskDigestLog
from .time_entry import TimeEntry
from .overtime_sheet import OvertimeSheet, OvertimeSheetLine
from .purchase_order import PurchaseOrder, PurchaseOrderDispatch, PurchaseOrderLine
from .delivery_note import DeliveryNote
from .letter import Letter
from .order_confirmation import OrderConfirmation
from .document import (
    BillingPlan,
    BillingPlanItem,
    Document,
    DocumentAdjustment,
    DocumentDispatch,
    DocumentGroup,
    DocumentLine,
    DocumentText,
    DocumentVersion,
)
from .party import (
    Party,
    PartyAddress,
    PartyBankAccount,
    PartyContactPoint,
    PartyTaxId,
    PartyVatCheck,
)

__all__ = [
    "YearPlan",
    "YearPlanCell",
    "YearPlanEntry",
    "CrewAssignment",
    "CrewAssignmentDay",
    "CrewUnavailability",
    "PartyCrewRole",
    "Device",
    "DeviceAlternative",
    "DeviceAssociation",
    "DeviceUnit",
    "GearBooking",
    "GearBookingDay",
    "HotelStay",
    "RestaurantBooking",
    "Location",
    "LocationAttachment",
    "ProjectLocation",
    "User",
    "ActivityLog",
    "Notification",
    "NotificationType",
    "SiteSettings",
    "EmailSettings",
    "MailLog",
    "Company",
    "CompanyBankAccount",
    "CompanyMembership",
    "CompanyRole",
    "CompanyScoped",
    "NumberSeries",
    "NumberAllocation",
    "AuditEvent",
    "TaxCode",
    "TaxClass",
    "TaxRule",
    "Party",
    "PartyAddress",
    "PartyBankAccount",
    "PartyContactPoint",
    "PartyTaxId",
    "PartyVatCheck",
    "Project",
    "ProjectBlock",
    "ProjectDay",
    "Budget",
    "BudgetSection",
    "BudgetLine",
    "BudgetGlobal",
    "BudgetAdjustment",
    "BudgetCommitment",
    "BudgetActual",
    "ProjectFinanceAccess",
    "Item",
    "ItemCategory",
    "ItemRate",
    "RentalFactor",
    "RentalFactorGroup",
    "Unit",
    "DocumentTheme",
    "DocumentLayout",
    "DocumentLayoutAssignment",
    "DocumentAsset",
    "CallSheet",
    "CallSheetRevision",
    "BillingPlan",
    "BillingPlanItem",
    "Document",
    "DocumentAdjustment",
    "DocumentDispatch",
    "DocumentGroup",
    "DocumentLine",
    "DocumentText",
    "DocumentVersion",
    "CallSheetEvent",
    "CallSheetApproval",
    "CallSheetDelivery",
    "DunningNotice",
    "DunningSettings",
    "RecurringInvoice",
    "Deliverable",
    "DeliverableRound",
    "PurchaseOrder",
    "DeliveryNote",
    "Letter",
    "OrderConfirmation",
    "PurchaseOrderLine",
    "PurchaseOrderDispatch",
]
