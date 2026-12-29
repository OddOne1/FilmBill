"use client";

import * as React from "react";
import { api, ApiError } from "@/lib/api";
import { useT } from "@/components/shared/i18n-provider";
import { deviceCountsSentence } from "@/lib/device-counts";
import type { MessageKey } from "@/lib/i18n/keys";
import { formatMoney } from "@/lib/money";
import { usePermissions } from "@/hooks/use-permissions";
import type { DeviceDetail, Item } from "@/types";
import { UnitsTab } from "./units-tab";
import { DependenciesTab } from "./dependencies-tab";
import { AlternativesTab } from "./alternatives-tab";
import { BookingsTab } from "./bookings-tab";
import {
  ambiguousAmountText,
  amountForApi,
  amountIsAmbiguous,
  DeviceThumb,
  GearReadOnlyNotice,
  useGearAccess,
} from "../../equipment/gear-chrome";

/**
 * What the company owns of an equipment item — the B2b device record, which
 * CAT-1 made the OWNERSHIP part of one catalog item. These were the tabs of
 * the old gear page (`/gear/{id}`, which now redirects to the item), moved
 * without changing what they do: Ownership (was Details), Units,
 * Dependencies, Alternatives, Bookings. The name, the category and the
 * rental rates are the item's own and are edited on its Details and Rates
 * tabs; there is no rental-price box here any more.
 *
 * **The quantity owned is changed in exactly three ways**, all visible:
 * typed by hand in the form; "also reduce the quantity owned by 1" when a
 * unit is removed (retired, lost or sold — always with what happened, in
 * words); "also raise it by 1" when a removed unit comes back. The last two
 * are ticked by default and can be unticked. Adding serial numbers never
 * touches it — the API guarantees that, and this screen says so.
 *
 * **What a unit cost and who sold it** (its own price when it differs from
 * the device's, the seller, the invoice number) is shown and edited only by
 * somebody who may see purchase prices — the API withholds it otherwise.
 *
 * `tab` given: the item page drives which part is shown (its own tab row).
 * Not given: this renders its own row, as the old page did.
 */
export type OwnedGearTab = "ownership" | "units" | "dependencies" | "alternatives" | "bookings";

export function OwnedGear({
  deviceId,
  itemId,
  tab: controlled,
  onItem,
}: {
  deviceId: string;
  itemId: string;
  tab?: OwnedGearTab;
  /** The item after "I no longer own this" or an ownership save. */
  onItem?: (next: Item) => void;
}) {
  const t = useT();
  const { can, active } = usePermissions();
  const currency = active?.default_currency ?? "EUR";
  const { loaded, canView, canEdit } = useGearAccess();
  const [device, setDevice] = React.useState<DeviceDetail | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [notice, setNotice] = React.useState<string | null>(null);
  const [own, setOwn] = React.useState<OwnedGearTab>("ownership");
  const tab = controlled ?? own;
  // B2c-2: where it is booked — the bookings need projects.view as well.
  const canSeeBookings = can("projects.view");

  const load = React.useCallback(async () => {
    try {
      setDevice(await api.get<DeviceDetail>(`/devices/${deviceId}`));
      setError(null);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : t("og.loadFailed"),
      );
    }
  }, [deviceId, t]);

  React.useEffect(() => {
    if (!loaded || !canView) return;
    void load();
  }, [loaded, canView, load]);

  const show = (next: DeviceDetail, message: string) => {
    setDevice(next);
    setNotice(message);
  };

  const itemChanged = async (next: Item, message: string) => {
    onItem?.(next);
    setNotice(message);
    await load();
  };

  return (
    <div data-testid="owned-gear">
      {error && (
        <p
          role="alert"
          data-testid="device-error"
          className="mt-4 text-sm text-danger"
        >
          {error}
        </p>
      )}

      {!device ? (
        !error && (
          <p className="mt-4 text-sm text-text-secondary">
            {t("og.loading")}
          </p>
        )
      ) : (
        <>
          <div className="mt-4 flex items-start gap-3">
            <DeviceThumb
              url={device.thumbnail_url}
              name={device.name}
              size={40}
            />
            <p
              data-testid="device-counts"
              className="text-sm text-text-secondary"
            >
              {device.is_active
                ? deviceCountsSentence(device.counts, t)
                : t("og.gone")}
            </p>
          </div>

          {!canEdit && <GearReadOnlyNotice />}
          {notice && (
            <p
              role="status"
              data-testid="device-notice"
              className="mt-4 text-sm text-success"
            >
              {notice}
            </p>
          )}

          {controlled === undefined && (
            <nav
              aria-label={t("og.navAria")}
              role="tablist"
              className="mt-5 flex gap-1 border-b border-border"
            >
              {TABS.filter((entry) => entry.key !== "bookings" || canSeeBookings).map((entry) => (
                <button
                  key={entry.key}
                  type="button"
                  role="tab"
                  data-testid={`device-tab-${entry.key}`}
                  aria-selected={tab === entry.key}
                  onClick={() => setOwn(entry.key)}
                  className={
                    tab === entry.key
                      ? "border-b-2 border-accent px-3 py-2 text-sm font-medium text-text-primary"
                      : "border-b-2 border-transparent px-3 py-2 text-sm text-text-secondary hover:text-text-primary"
                  }
                >
                  {t(`cit.tab.${entry.key}` as MessageKey)}
                </button>
              ))}
            </nav>
          )}

          {tab === "ownership" && (
            <>
              {canEdit && device.is_active ? (
                <OwnershipForm
                  device={device}
                  itemId={itemId}
                  onSaved={(next) => void itemChanged(next, t("og.saved"))}
                />
              ) : (
                <dl className="mt-5 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
                  <dt className="text-text-tertiary">{t("og.qty")}</dt>
                  <dd className="text-text-primary">{device.quantity_owned}</dd>
                  {device.price_visible && (
                    <>
                      <dt className="text-text-tertiary">{t("og.price")}</dt>
                      <dd className="text-text-primary">
                        {formatMoney(device.purchase_price, currency)}
                      </dd>
                    </>
                  )}
                  <dt className="text-text-tertiary">{t("og.weight")}</dt>
                  <dd
                    data-testid="device-weight-read"
                    className="text-text-primary"
                  >
                    {device.weight_kg ?? "—"}
                  </dd>
                  <dt className="text-text-tertiary">{t("og.size")}</dt>
                  <dd
                    data-testid="device-size-read"
                    className="text-text-primary"
                  >
                    {sizeText(device)}
                  </dd>
                  <dt className="text-text-tertiary">{t("og.notes")}</dt>
                  <dd className="text-text-primary">{device.notes ?? "—"}</dd>
                </dl>
              )}

              <p
                data-testid="ownership-picture-moved"
                className="mt-6 text-xs text-text-tertiary"
              >
                {t("og.pictureMoved")}
              </p>

              {canEdit && (
                <RetireOwnership
                  device={device}
                  itemId={itemId}
                  onDone={(next, message) => void itemChanged(next, message)}
                />
              )}
            </>
          )}

          {tab === "units" && (
            <UnitsTab
              device={device}
              canEdit={canEdit}
              canPickSeller={can("parties.view")}
              currency={currency}
              onDevice={show}
            />
          )}

          {tab === "dependencies" && (
            <DependenciesTab device={device} canEdit={canEdit} />
          )}
          {tab === "alternatives" && (
            <AlternativesTab device={device} canEdit={canEdit} />
          )}
          {tab === "bookings" && canSeeBookings && <BookingsTab device={device} />}
        </>
      )}
    </div>
  );
}

/** "I no longer own this": a note, and the API's refusal said in its own
 *  words while future bookings hold it. Never a delete. */
function RetireOwnership({
  device,
  itemId,
  onDone,
}: {
  device: DeviceDetail;
  itemId: string;
  onDone: (next: Item, message: string) => void;
}) {
  const t = useT();
  const [open, setOpen] = React.useState(false);
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  const send = async (path: string, body: object, message: string) => {
    setBusy(true);
    setError(null);
    try {
      onDone(await api.post<Item>(path, body), message);
      setOpen(false);
      setNote("");
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t("og.retry"));
    } finally {
      setBusy(false);
    }
  };

  if (!device.is_active) {
    return (
      <section data-testid="ownership-retired" className="mt-6 rounded-md border border-border p-3 text-sm">
        <p className="text-text-secondary">
          {t("og.retiredText")}
        </p>
        <button
          type="button"
          data-testid="ownership-own-again"
          disabled={busy}
          onClick={() =>
            void send(
              `/catalog/items/${itemId}/ownership`,
              { quantity_owned: device.quantity_owned },
              t("og.ownAgainMsg"),
            )
          }
          className="mt-2 rounded-md border border-border px-3 py-1.5 text-sm text-text-primary"
        >
          {t("og.ownAgain")}
        </button>
        {error && (
          <p role="alert" className="mt-2 text-sm text-danger">
            {error}
          </p>
        )}
      </section>
    );
  }

  return (
    <section className="mt-6">
      {!open ? (
        <button
          type="button"
          data-testid="ownership-retire-open"
          onClick={() => setOpen(true)}
          className="rounded-md border border-border px-3 py-1.5 text-sm text-text-primary"
        >
          {t("og.noLonger")}
        </button>
      ) : (
        <div data-testid="ownership-retire-panel" className="rounded-md border border-border p-3 text-sm">
          <p className="text-text-secondary">
            {t("og.retireText")}
          </p>
          <label className="mt-2 block text-xs text-text-secondary">
            {t("og.whatHappened")}
            <input
              data-testid="ownership-retire-note"
              value={note}
              onChange={(event) => setNote(event.target.value)}
              placeholder={t("og.notePh")}
              className="mt-1 h-8 w-full rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary"
            />
          </label>
          <div className="mt-2 flex gap-2">
            <button
              type="button"
              data-testid="ownership-retire-confirm"
              disabled={busy}
              onClick={() =>
                void send(
                  `/catalog/items/${itemId}/ownership/retire`,
                  { note: note.trim() || null },
                  t("og.noLongerMsg"),
                )
              }
              className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
            >
              {t("og.noLonger")}
            </button>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="rounded-md border border-border px-3 py-1.5 text-sm text-text-secondary"
            >
              {t("og.cancel")}
            </button>
          </div>
        </div>
      )}
      {error && (
        <p role="alert" data-testid="ownership-retire-error" className="mt-2 text-sm text-danger">
          {error}
        </p>
      )}
    </section>
  );
}

const MEASURE_FIELDS = [
  ["weight", "weight_kg"],
  ["length", "length_cm"],
  ["width", "width_cm"],
  ["height", "height_cm"],
] as const;

/** "12.345" from the API → "12,345" in the field, as prices are shown. */
function decimalForInput(value: string | null | undefined): string {
  return value ? value.replace(".", ",") : "";
}

/** A typed "12,5" → "12.5" for the API; empty → null. No arithmetic: the API
 *  checks the value and answers with a sentence. */
function decimalForApi(text: string): string | null {
  const trimmed = text.replace(/\s/g, "");
  return trimmed ? trimmed.replace(",", ".") : null;
}

function sizeText(device: DeviceDetail): string {
  const parts = [device.length_cm, device.width_cm, device.height_cm];
  return parts.some(Boolean)
    ? parts.map((part) => part ?? "?").join(" × ")
    : "—";
}

const TABS: { key: OwnedGearTab; label: string }[] = [
  { key: "ownership", label: "Ownership" },
  { key: "units", label: "Units" },
  { key: "dependencies", label: "Dependencies" },
  { key: "alternatives", label: "Alternatives" },
  { key: "bookings", label: "Bookings" },
];

// ─── The form ────────────────────────────────────────────────────────────────

function OwnershipForm({
  device,
  itemId,
  onSaved,
}: {
  device: DeviceDetail;
  itemId: string;
  onSaved: (next: Item) => void;
}) {
  const t = useT();
  const initial = React.useMemo(
    () => ({
      quantity: String(device.quantity_owned),
      price: device.purchase_price
        ? device.purchase_price.replace(".", ",")
        : "",
      purchaseDate: device.purchase_date ?? "",
      weight: decimalForInput(device.weight_kg),
      length: decimalForInput(device.length_cm),
      width: decimalForInput(device.width_cm),
      height: decimalForInput(device.height_cm),
      notes: device.notes ?? "",
    }),
    [device],
  );
  const [draft, setDraft] = React.useState(initial);
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  React.useEffect(() => setDraft(initial), [initial]);

  const quantityValid = /^\d+$/.test(draft.quantity.trim());
  const why = !quantityValid
    ? t("og.f.whole")
    : device.price_visible && amountIsAmbiguous(draft.price)
      ? ambiguousAmountText(t)
      : null;

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    if (why) return;
    const changes: Record<string, unknown> = {};
    if (draft.quantity.trim() !== initial.quantity)
      changes.quantity_owned = Number.parseInt(draft.quantity.trim(), 10);
    if (device.price_visible && draft.price !== initial.price)
      changes.purchase_price = amountForApi(draft.price);
    if (draft.purchaseDate !== initial.purchaseDate)
      changes.purchase_date = draft.purchaseDate || null;
    for (const [key, field] of MEASURE_FIELDS) {
      if (draft[key] !== initial[key])
        changes[field] = decimalForApi(draft[key]);
    }
    if (draft.notes !== initial.notes) changes.notes = draft.notes || null;
    if (Object.keys(changes).length === 0) return;
    setBusy(true);
    setError(null);
    try {
      onSaved(
        await api.patch<Item>(`/catalog/items/${itemId}/ownership`, changes),
      );
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : t("og.f.saveFailed"),
      );
    } finally {
      setBusy(false);
    }
  };

  const field =
    "mt-1 h-8 w-full rounded-md border border-border bg-bg-secondary px-2 text-sm text-text-primary";
  const dirty = JSON.stringify(draft) !== JSON.stringify(initial);

  return (
    <form
      onSubmit={(event) => void save(event)}
      data-testid="device-form"
      className="mt-5"
    >
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="text-xs text-text-secondary">
          {t("og.qty")}
          <input
            data-testid="device-quantity"
            inputMode="numeric"
            value={draft.quantity}
            onChange={(e) => setDraft({ ...draft, quantity: e.target.value })}
            className={field}
          />
        </label>
        {device.price_visible && (
          <label className="text-xs text-text-secondary">
            {t("og.f.priceNet")}
            <input
              data-testid="device-price"
              inputMode="decimal"
              value={draft.price}
              onChange={(e) => setDraft({ ...draft, price: e.target.value })}
              className={field}
            />
          </label>
        )}
        <label className="text-xs text-text-secondary">
          {t("og.f.date")}
          <input
            type="date"
            data-testid="device-date"
            value={draft.purchaseDate}
            onChange={(e) =>
              setDraft({ ...draft, purchaseDate: e.target.value })
            }
            className={field}
          />
        </label>
        <label className="text-xs text-text-secondary">
          {t("og.weight")}
          <input
            data-testid="device-weight" data-plain
            inputMode="decimal"
            value={draft.weight}
            onChange={(e) => setDraft({ ...draft, weight: e.target.value })}
            className={field}
          />
        </label>
        <fieldset className="text-xs text-text-secondary sm:col-span-2">
          <legend>{t("og.f.sizeLegend")}</legend>
          <div className="mt-1 flex items-center gap-1">
            <input
              aria-label={t("og.f.length")}
              data-testid="device-length" data-plain
              inputMode="decimal"
              value={draft.length}
              onChange={(e) => setDraft({ ...draft, length: e.target.value })}
              className={`${field} mt-0`}
            />
            <span>×</span>
            <input
              aria-label={t("og.f.width")}
              data-testid="device-width" data-plain
              inputMode="decimal"
              value={draft.width}
              onChange={(e) => setDraft({ ...draft, width: e.target.value })}
              className={`${field} mt-0`}
            />
            <span>×</span>
            <input
              aria-label={t("og.f.height")}
              data-testid="device-height" data-plain
              inputMode="decimal"
              value={draft.height}
              onChange={(e) => setDraft({ ...draft, height: e.target.value })}
              className={`${field} mt-0`}
            />
          </div>
        </fieldset>
        <label className="text-xs text-text-secondary sm:col-span-3">
          {t("og.notes")}
          <input
            data-testid="device-notes"
            value={draft.notes}
            onChange={(e) => setDraft({ ...draft, notes: e.target.value })}
            className={field}
          />
        </label>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <button
          type="submit"
          data-testid="device-save"
          disabled={busy || !dirty || why !== null}
          className="rounded-md bg-accent px-3 py-1.5 text-sm font-medium text-white disabled:opacity-50"
        >
          {t("og.f.save")}
        </button>
        {why ? (
          <span
            data-testid="device-save-why"
            className="text-xs text-text-tertiary"
          >
            {why}
          </span>
        ) : !dirty ? (
          <span className="text-xs text-text-tertiary">
            {t("og.f.nothing")}
          </span>
        ) : null}
      </div>
      {error && (
        <p role="alert" className="mt-3 text-sm text-danger">
          {error}
        </p>
      )}
    </form>
  );
}
