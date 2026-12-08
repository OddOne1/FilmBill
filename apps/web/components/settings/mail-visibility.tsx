"use client";

/**
 * M1 — mail you can see. Three read-only pieces of Settings → Email & SMTP:
 *
 *  - `MailInEffectBox`: what a mail sent right now would use, field by field,
 *    with "saved here" / "server default", and **Use server defaults**;
 *  - `MailStatusPanel`: the mail worker, the last mail, the last failure;
 *  - `RecentMail`: the mail log, with a reason for every mail not sent.
 *
 * All three only display what the API says. Nothing here decides anything
 * about mail; `apps/api/routers/email_settings.py` and `routers/health.py`
 * do.
 */

import * as React from "react";
import { RefreshCw } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { useMailLog, useMailStatus } from "@/hooks/use-email-settings";
import type { MailConfigInEffect, MailLogEntry } from "@/types";

export const MAIL_KIND_LABELS: Record<string, string> = {
  login_code: "Login code",
  reset_code: "Password reset code",
  backup_code: "Backup address code",
  two_factor: "Two-factor code",
  invite: "Invite",
  security_notice: "Security notice",
  test: "Test email",
  document: "Quote email",
  other: "Other",
};

export const MAIL_STATUS_LABELS: Record<string, string> = {
  queued: "Waiting to send",
  sent: "Accepted by the mail server",
  failed: "Failed",
  not_sent: "Not sent",
};

const STATUS_CLASS: Record<string, string> = {
  queued: "text-text-secondary",
  sent: "text-status-success",
  failed: "text-status-error",
  not_sent: "text-status-warning",
};

function when(value: string | null | undefined): string {
  if (!value) return "—";
  return new Date(value).toLocaleString();
}

/** The confirm text for Use server defaults: names every saved field. */
export function serverDefaultsQuestion(effective: MailConfigInEffect): string {
  const saved = effective.fields.filter((f) => f.origin === "saved").map((f) => f.label);
  return (
    `Clear the mail settings saved here (${saved.join(", ")})?\n\n` +
    `Mail will then go through the server's own settings (${effective.server_default}). ` +
    `This is recorded in the activity log.`
  );
}

export function MailInEffectBox({
  effective,
  error,
  onUseServerDefaults,
}: {
  effective: MailConfigInEffect | undefined;
  error?: Error;
  onUseServerDefaults: () => Promise<void>;
}) {
  const [clearing, setClearing] = React.useState(false);
  const [clearError, setClearError] = React.useState("");

  if (error) {
    return (
      <p className="text-xs text-status-error">
        The settings in effect could not be loaded: {error.message}
      </p>
    );
  }
  if (!effective) {
    return <p className="text-xs text-text-tertiary">Loading the settings in effect…</p>;
  }

  const anySaved = effective.fields.some((f) => f.origin === "saved");

  const handleClear = async () => {
    if (!window.confirm(serverDefaultsQuestion(effective))) return;
    setClearError("");
    setClearing(true);
    try {
      await onUseServerDefaults();
    } catch (err: unknown) {
      setClearError(err instanceof Error ? err.message : "The saved settings could not be cleared.");
    } finally {
      setClearing(false);
    }
  };

  return (
    <div className="rounded-md border border-border bg-bg-primary p-3 space-y-2" data-testid="mail-in-effect">
      <h3 className="text-xs font-semibold text-text-primary">In effect right now</h3>
      <dl className="grid grid-cols-[auto_1fr_auto] gap-x-4 gap-y-1 text-xs">
        {effective.fields.map((f) => (
          <React.Fragment key={f.field}>
            <dt className="text-text-tertiary">{f.label}</dt>
            <dd className="text-text-primary break-all">{f.value ?? "—"}</dd>
            <dd className={cn("text-right", f.origin === "saved" ? "text-accent" : "text-text-tertiary")}>
              {f.origin === "saved" ? "saved here" : "server default"}
            </dd>
          </React.Fragment>
        ))}
      </dl>
      {effective.override_note && (
        <p className="text-xs font-medium text-status-warning">{effective.override_note}</p>
      )}
      <div className="flex items-center gap-2 pt-1">
        <Button
          variant="secondary"
          size="sm"
          onClick={handleClear}
          loading={clearing}
          disabled={!anySaved}
          className="h-8 px-3 text-xs"
        >
          Use server defaults
        </Button>
        {/* 17c: a disabled button says why. */}
        {!anySaved && (
          <span className="text-xs text-text-tertiary">
            Nothing is saved here, so the server&apos;s defaults are already in effect.
          </span>
        )}
        {clearError && <span className="text-xs text-status-error">{clearError}</span>}
      </div>
    </div>
  );
}

export function MailStatusPanel() {
  const { status, error, refresh } = useMailStatus();

  if (error) {
    return <p className="text-xs text-status-error">The mail status could not be loaded: {error.message}</p>;
  }
  if (!status) {
    return <p className="text-xs text-text-tertiary">Checking the mail worker…</p>;
  }
  const { worker, last_mail: last, last_failure: failure } = status;

  return (
    <div className="rounded-md border border-border bg-bg-primary p-3 space-y-1.5 text-xs" data-testid="mail-status">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-text-primary">Mail status</h3>
        <button
          type="button"
          onClick={() => refresh()}
          className="inline-flex items-center gap-1 text-text-tertiary hover:text-text-secondary"
        >
          <RefreshCw className="h-3 w-3" /> Check again
        </button>
      </div>
      <p>
        <span className="text-text-tertiary">Mail worker: </span>
        {worker.alive ? (
          <span className="text-status-success">running ({worker.workers?.join(", ")})</span>
        ) : (
          <span className="text-status-error">
            not running. {worker.detail ?? ""} Login codes and invites wait until it is back.
          </span>
        )}
        {status.worker_last_seen_at && (
          <span className="text-text-tertiary"> · last finished a mail {when(status.worker_last_seen_at)}</span>
        )}
      </p>
      <p>
        <span className="text-text-tertiary">Last mail: </span>
        {last
          ? `${when(last.created_at)} · ${MAIL_KIND_LABELS[last.kind] ?? last.kind} · ${
              MAIL_STATUS_LABELS[last.status] ?? last.status
            }${last.transport ? ` · ${last.transport}` : ""}`
          : "No mail yet."}
      </p>
      {failure && (
        <p className="text-status-error">
          <span className="text-text-tertiary">Last failure: </span>
          {when(failure.updated_at)} · {MAIL_KIND_LABELS[failure.kind] ?? failure.kind} · {failure.detail}
        </p>
      )}
      <p>
        <span className="text-text-tertiary">Mail server in effect: </span>
        {status.effective_smtp_host ?? status.transport ?? "—"}
      </p>
    </div>
  );
}

function RecentMailRow({ row }: { row: MailLogEntry }) {
  return (
    <tr className="border-b border-border last:border-0 align-top">
      <td className="px-2 py-1.5 whitespace-nowrap text-text-tertiary">{when(row.created_at)}</td>
      <td className="px-2 py-1.5">{MAIL_KIND_LABELS[row.kind] ?? row.kind}</td>
      <td className="px-2 py-1.5 break-all">{row.to_address ?? "—"}</td>
      <td className={cn("px-2 py-1.5", STATUS_CLASS[row.status])}>
        {MAIL_STATUS_LABELS[row.status] ?? row.status}
        {row.attempts > 1 && <span className="text-text-tertiary"> · {row.attempts} attempts</span>}
      </td>
      <td className="px-2 py-1.5 break-all text-text-tertiary">{row.transport ?? "—"}</td>
      <td className="px-2 py-1.5 break-words text-text-secondary">
        {row.status === "not_sent" ? `Not sent: ${row.detail ?? "no reason recorded"}.` : row.detail ?? ""}
      </td>
    </tr>
  );
}

export function RecentMail() {
  const [status, setStatus] = React.useState("");
  const [kind, setKind] = React.useState("");
  const { page, error, isLoading, refresh } = useMailLog({ status, kind });

  const selectClass =
    "h-7 rounded-md border border-border bg-bg-secondary px-2 text-xs text-text-primary focus:outline-none focus:border-border-focus";

  return (
    <div className="space-y-2" data-testid="recent-mail">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-xs font-semibold text-text-primary mr-auto">Recent mail</h3>
        <select aria-label="Status" className={selectClass} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">Every status</option>
          {Object.entries(MAIL_STATUS_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <select aria-label="Kind" className={selectClass} value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">Every kind</option>
          {Object.entries(MAIL_KIND_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <Button variant="ghost" size="sm" onClick={() => refresh()} className="h-7 px-2 text-xs gap-1">
          <RefreshCw className="h-3 w-3" /> Refresh
        </Button>
      </div>
      <p className="text-xs text-text-tertiary">
        &ldquo;Accepted&rdquo; means the mail server took the message. Whether it reached the inbox is
        only visible in the mail provider&apos;s own tools (Microsoft 365: message trace).
      </p>
      {error ? (
        <p className="text-xs text-status-error">Recent mail could not be loaded: {error.message}</p>
      ) : isLoading && !page ? (
        <p className="text-xs text-text-tertiary">Loading…</p>
      ) : !page || page.items.length === 0 ? (
        <p className="text-xs text-text-tertiary">No mail yet.</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-text-tertiary">
                <th className="px-2 py-1.5 font-medium">Time</th>
                <th className="px-2 py-1.5 font-medium">Kind</th>
                <th className="px-2 py-1.5 font-medium">To</th>
                <th className="px-2 py-1.5 font-medium">Status</th>
                <th className="px-2 py-1.5 font-medium">Mail server</th>
                <th className="px-2 py-1.5 font-medium">Detail</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((row) => (
                <RecentMailRow key={row.id} row={row} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** Admin → Users: an account a reset code can never reach (M1). The same
 *  fact the mail log records when a reset is asked for; the public reset
 *  answer never says it. */
export function NoResetByEmailNote({ backupEmailState }: { backupEmailState?: string | null }) {
  if ((backupEmailState ?? "missing") === "verified") return null;
  return (
    <p className="text-xs text-status-warning" data-testid="no-reset-by-email">
      Password reset by email is not possible for this account (no verified backup address).
    </p>
  );
}
