"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { dayLabel } from "@/lib/calendar-dates";
import { useIntlLocale, useT } from "@/components/shared/i18n-provider";
import { cn } from "@/lib/utils";
import {
  BookingTimeline,
  useTimelineRange,
  type TimelineBooking,
  type TimelineCapacity,
} from "@/components/shared/booking-timeline";
import type { DeviceAvailability, DeviceBookings, DeviceDetail } from "@/types";

/**
 * The Bookings tab (B2c-2): where this device is booked, in date order (the
 * first day), by project and strip, with the status and a marker when the
 * booking is overbooked. Read-only here — bookings are made and changed on
 * the project's calendar or its Gear tab. The order is the API's.
 *
 * Crew & Roles rework, slice 2: it is the item's own calendar. The planner's
 * timeline sits on top (one line per booking, the colour of each day's type,
 * hatched while scheduled) and, for an item owned in more than one piece, a
 * "free" line per day from the availability endpoint; the dated list stays
 * below for exact dates.
 */
export function BookingsTab({ device }: { device: DeviceDetail }) {
  const t = useT();
  const locale = useIntlLocale();
  const [data, setData] = React.useState<DeviceBookings | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [capacity, setCapacity] = React.useState<TimelineCapacity | null>(null);
  const bars = React.useMemo<TimelineBooking[] | null>(
    () =>
      data
        ? data.bookings.map((booking) => ({
            key: booking.id,
            label: booking.project_name,
            sublabel: [booking.strip_name, booking.quantity > 1 ? `× ${booking.quantity}` : null]
              .filter(Boolean)
              .join(" · "),
            href: `/projects/${booking.project_id}`,
            status: booking.status,
            dates: booking.dates,
            dayTypes: booking.day_types ?? [],
            quantity: booking.quantity,
            warning: booking.warning?.message ?? null,
          }))
        : null,
    [data],
  );
  const range = useTimelineRange(bars);

  React.useEffect(() => {
    api
      .get<DeviceBookings>(`/devices/${device.id}/bookings`)
      .then((next) => {
        setData(next);
        setError(null);
      })
      .catch((err) =>
        setError(
          err instanceof ApiError
            ? err.detail
            : t("bkg.loadFailed"),
        ),
      );
  }, [device.id, t]);

  // The "free" line: only for an item owned in more than one piece, because
  // for one piece the bars already say it.
  React.useEffect(() => {
    let gone = false;
    api
      .get<DeviceAvailability>(`/devices/${device.id}/availability?from=${range.from}&to=${range.to}`)
      .then((loaded) => {
        if (gone) return;
        setCapacity(
          loaded.owned > 1
            ? { owned: loaded.owned, available: Object.fromEntries(loaded.days.map((day) => [day.date, day.available])) }
            : null,
        );
      })
      .catch(() => {
        if (!gone) setCapacity(null);
      });
    return () => {
      gone = true;
    };
  }, [device.id, range.from, range.to]);

  if (error) {
    return (
      <p role="alert" className="mt-5 text-sm text-danger">
        {error}
      </p>
    );
  }
  if (!data) {
    return <p className="mt-5 text-sm text-text-secondary">{t("bkg.loading")}</p>;
  }
  if (data.bookings.length === 0) {
    return (
      <p data-testid="device-bookings-empty" className="mt-5 text-sm text-text-secondary">
        {t("bkg.empty", { name: device.name })}
      </p>
    );
  }
  return (
    <>
    <BookingTimeline bookings={bars ?? []} range={range} capacity={capacity} />
    <h3 className="mt-6 text-sm font-medium text-text-secondary">{t("btl.listTitle")}</h3>
    <table data-testid="device-bookings" className="mt-2 w-full border-collapse text-sm">
      <thead>
        <tr className="border-b border-border text-left text-xs uppercase tracking-wide text-text-tertiary">
          <th className="py-2 pr-3 font-medium">{t("bkg.dates")}</th>
          <th className="py-2 pr-3 font-medium">{t("bkg.project")}</th>
          <th className="py-2 pr-3 font-medium">{t("bkg.strip")}</th>
          <th className="py-2 pr-3 font-medium">{t("bkg.qty")}</th>
          <th className="py-2 pr-3 font-medium">{t("bkg.status")}</th>
        </tr>
      </thead>
      <tbody>
        {data.bookings.map((booking) => (
          <tr key={booking.id} data-testid="device-booking-row" className="border-b border-border/60">
            <td className="py-2 pr-3 text-text-secondary">
              {booking.dates.length === 0
                ? t("bkg.noDays")
                : booking.dates.length === 1
                  ? dayLabel(booking.dates[0], true, locale)
                  : t("bkg.range", {
                      from: dayLabel(booking.dates[0], false, locale),
                      to: dayLabel(booking.dates[booking.dates.length - 1], true, locale),
                      count: booking.dates.length,
                    })}
            </td>
            <td className="py-2 pr-3">
              <Link href={`/projects/${booking.project_id}`} className="text-text-primary hover:underline">
                {booking.project_name}
              </Link>
            </td>
            <td className="py-2 pr-3 text-text-secondary">
              {booking.strip_name}
              {booking.added_via_device_name && (
                <span className="text-text-tertiary">{t("bkg.with", { name: booking.added_via_device_name })}</span>
              )}
            </td>
            <td className="py-2 pr-3">{booking.quantity}</td>
            <td className="py-2 pr-3">
              <span
                data-testid="device-booking-status"
                className={cn(
                  "rounded px-1.5 py-0.5 text-2xs",
                  booking.status === "booked"
                    ? "bg-status-success/15 text-status-success"
                    : "bg-status-warning/15 text-status-warning",
                )}
              >
                {booking.status === "booked" ? t("bkg.booked") : booking.status === "scheduled" ? t("bkg.scheduled") : booking.status}
              </span>
              {booking.warning && (
                <span title={booking.warning.message} className="ml-1 inline-flex items-center gap-0.5 text-2xs text-status-error">
                  <AlertTriangle className="h-3 w-3" aria-hidden="true" /> {t("bkg.over")}
                </span>
              )}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
    </>
  );
}
