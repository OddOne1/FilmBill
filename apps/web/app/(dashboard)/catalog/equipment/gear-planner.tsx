"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { addDays, dayLabel, todayIso, type IsoDate } from "@/lib/calendar-dates";
import { useUrlParam } from "@/lib/use-url-state";
import { PlannerGrid } from "@/components/shared/planner-grid";
import type { DeviceAvailability, GearAvailability, GearDay } from "@/types";
import { DeviceThumb } from "./gear-chrome";

/**
 * Catalog → Equipment → Planner (B2c-2; CAT-1 moved it from Gear): devices
 * as rows, days as columns, on the shared planner grid.
 *
 * UI-3 part 7 (D205): a **traffic light, no numbers in the cell** —
 * green = still some free, amber = everything owned is in use (0 free),
 * red = overbooked. A scheduled booking presses like a booked one: the API's
 * `available` already takes both off. Hover says it in a sentence ("Camera A
 * · 4 Dec: you own 3, 2 booked, 1 scheduled, 0 available"); a click opens
 * the bookings that day with a link to each strip. Every number is
 * `GET /gear/availability`'s; nothing is counted here.
 */

const SPANS = [7, 14, 31];

export type GearLight = "green" | "amber" | "red";

/** The traffic light of one device on one day, from the API's numbers. */
export function gearLight(day: Pick<GearDay, "overbooked" | "available">): GearLight {
  if (day.overbooked) return "red";
  if (day.available <= 0) return "amber";
  return "green";
}

export const LIGHT_CLASS: Record<GearLight, string> = {
  green: "bg-status-success/70",
  amber: "bg-status-warning/80",
  red: "bg-status-error/80",
};

export const LIGHT_WORD: Record<GearLight, string> = {
  green: "still available",
  amber: "everything owned is in use",
  red: "overbooked",
};

/** "Camera A · 4 Dec: you own 3, 2 booked, 1 scheduled, 0 available". */
export function gearDaySentence(name: string, day: GearDay): string {
  const tail = day.overbooked ? `short by ${day.shortage}` : `${day.available} available`;
  return `${name} · ${dayLabel(day.date)}: you own ${day.owned}, ${day.booked} booked, ${day.scheduled} scheduled, ${tail}`;
}

export function LightLegend({ className }: { className?: string }) {
  return (
    <span data-testid="gear-light-legend" className={cn("flex flex-wrap gap-3 text-[11px] text-text-tertiary", className)}>
      {(["green", "amber", "red"] as const).map((light) => (
        <span key={light} className="inline-flex items-center gap-1">
          <span className={cn("h-2.5 w-2.5 rounded-full", LIGHT_CLASS[light])} />
          {LIGHT_WORD[light]}
        </span>
      ))}
    </span>
  );
}

export function GearPlanner({
  categories,
  initialCategory = "",
  search = "",
}: {
  categories: string[];
  /** CAT-1: the Equipment list's filters carry over into the planner. */
  initialCategory?: string;
  search?: string;
}) {
  const [from, setFrom] = React.useState<IsoDate>(() => todayIso());
  const [span, setSpan] = React.useState(7);
  const [categoryParam, setCategory] = useUrlParam<string>("gear_category", "");
  const category = categoryParam || initialCategory;
  const [data, setData] = React.useState<GearAvailability | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [open, setOpen] = React.useState<{ device: DeviceAvailability; day: GearDay; x: number; y: number } | null>(null);
  const to = addDays(from, span - 1);

  React.useEffect(() => {
    const params = new URLSearchParams({ from, to });
    if (category) params.set("category", category);
    if (search.trim()) params.set("q", search.trim());
    const handle = setTimeout(() => {
      api
        .get<GearAvailability>(`/gear/availability?${params.toString()}`)
        .then((loaded) => {
          setData(loaded);
          setError(null);
        })
        .catch((err) =>
          setError(err instanceof ApiError ? err.detail : "The planner could not be loaded. Try again."),
        );
    }, 150);
    return () => clearTimeout(handle);
  }, [from, to, category, search]);

  return (
    <div data-testid="gear-planner" className="mt-5">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <button type="button" aria-label="Earlier" onClick={() => setFrom(addDays(from, -span))} className="rounded border border-border p-1">
          <ChevronLeft className="h-3.5 w-3.5" />
        </button>
        <input
          type="date"
          aria-label="From"
          data-testid="gear-planner-from"
          value={from}
          onChange={(event) => event.target.value && setFrom(event.target.value)}
          className="h-8 rounded-md border border-border bg-bg-secondary px-2"
        />
        <button type="button" aria-label="Later" onClick={() => setFrom(addDays(from, span))} className="rounded border border-border p-1">
          <ChevronRight className="h-3.5 w-3.5" />
        </button>
        <select aria-label="Days shown" value={span} onChange={(event) => setSpan(Number(event.target.value))} className="h-8 rounded-md border border-border bg-bg-secondary px-1">
          {SPANS.map((n) => (
            <option key={n} value={n}>
              {n} days
            </option>
          ))}
        </select>
        <select
          aria-label="Category"
          data-testid="gear-planner-category"
          value={category}
          onChange={(event) => setCategory(event.target.value)}
          className="h-8 rounded-md border border-border bg-bg-secondary px-1"
        >
          <option value="">All categories</option>
          {categories.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
        <LightLegend className="ml-auto" />
      </div>

      {error && (
        <p role="alert" className="mt-3 text-sm text-status-error">
          {error}
        </p>
      )}
      {data && data.devices.length === 0 && (
        <p data-testid="gear-planner-empty" className="mt-4 text-sm text-text-secondary">
          No devices in this category. Choose another category, or add gear first.
        </p>
      )}
      {data && data.devices.length > 0 && (
        <PlannerGrid
          dates={(data.devices[0]?.days ?? []).map((day) => day.date)}
          rows={data.devices}
          rowKey={(device) => device.device_id}
          rowLabel="Device"
          rowTestId="gear-planner-row"
          rowHeader={(device) => (
            <span className="inline-flex items-center gap-1.5">
              <DeviceThumb url={device.thumbnail_url} name={device.name} size={20} />
              <Link href={device.catalog_item_id ? `/catalog/${device.catalog_item_id}` : `/gear/${device.device_id}`} className="text-text-primary hover:underline">
                {device.name}
              </Link>
            </span>
          )}
          cell={(device, index) => {
            const day = device.days[index];
            const light = gearLight(day);
            const sentence = gearDaySentence(device.name, day);
            return (
              <button
                type="button"
                data-testid="gear-planner-cell"
                data-light={light}
                title={sentence}
                aria-label={sentence}
                onClick={(event) => {
                  const rect = event.currentTarget.getBoundingClientRect();
                  setOpen({ device, day, x: rect.left, y: rect.bottom });
                }}
                className={cn("block h-5 w-6 rounded-sm", LIGHT_CLASS[light])}
              />
            );
          }}
        />
      )}
      {open && <GearDayPopup device={open.device} day={open.day} x={open.x} y={open.y} onClose={() => setOpen(null)} />}
    </div>
  );
}

function GearDayPopup({
  device,
  day,
  x,
  y,
  onClose,
}: {
  device: DeviceAvailability;
  day: GearDay;
  x: number;
  y: number;
  onClose: () => void;
}) {
  const panel = React.useRef<HTMLDivElement>(null);
  React.useEffect(() => {
    panel.current?.focus();
    const onKey = (event: KeyboardEvent) => event.key === "Escape" && onClose();
    const onDown = (event: MouseEvent) => {
      if (panel.current && !panel.current.contains(event.target as Node)) onClose();
    };
    window.addEventListener("keydown", onKey);
    window.addEventListener("mousedown", onDown);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("mousedown", onDown);
    };
  }, [onClose]);
  const left = typeof window === "undefined" ? x : Math.min(x, window.innerWidth - 336);
  return (
    <div
      ref={panel}
      tabIndex={-1}
      role="dialog"
      aria-label={`${device.name}, ${dayLabel(day.date, true)}`}
      data-testid="gear-day-popup"
      style={{ left: Math.max(8, left), top: y + 4 }}
      className="fixed z-50 w-80 rounded-md border border-border bg-bg-primary p-3 text-xs shadow-lg outline-none"
    >
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium text-text-primary">{gearDaySentence(device.name, day)}</p>
        <button type="button" aria-label="Close" onClick={onClose} className="text-text-tertiary hover:text-text-primary">
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      {day.holders.length === 0 ? (
        <p className="mt-2 text-text-secondary">Nothing holds it on this day.</p>
      ) : (
        <ul className="mt-2 divide-y divide-border">
          {day.holders.map((holder) => (
            <li key={holder.booking_id} data-testid="gear-popup-entry" className="py-1.5">
              <span className="block text-text-primary">
                {holder.project_name} · {holder.strip_name}
              </span>
              <span className="block text-text-secondary">
                {holder.quantity} × · {holder.status}
              </span>
              <Link
                data-testid="gear-popup-strip-link"
                href={`/projects/${holder.project_id}?tab=calendar&strip=${holder.block_id}`}
                className="text-accent hover:underline"
              >
                Open the strip →
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
