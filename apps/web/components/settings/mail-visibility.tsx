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
import { useT, useIntlLocale, type TranslateFn } from "@/components/shared/i18n-provider";
import type { MessageKey } from "@/lib/i18n/keys";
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

/** The words for a kind of mail or its status, in the display language. A
 *  value the catalogue does not know is shown as the API sent it. */
export function mailKindLabel(kind: string, t: TranslateFn): string {
  return kind in MAIL_KIND_LABELS ? t(`ml.kind.${kind}` as MessageKey) : kind;
}

export function mailStatusLabel(status: string, t: TranslateFn): string {
  return status in MAIL_STATUS_LABELS ? t(`ml.status.${status}` as MessageKey) : status;
}

function when(value: string | null | undefined, locale?: string): string {
  if (!value) return "—";
  return new Date(value).toLocaleString(locale);
}

/** The confirm text for Use server defaults: names every saved field. */
export function serverDefaultsQuestion(effective: MailConfigInEffect, t: TranslateFn): string {
  const saved = effective.fields.filter((f) => f.origin === "saved").map((f) => f.label);
  return t("ml.question", { fields: saved.join(", "), server: effective.server_default });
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
  const t = useT();
  const [clearing, setClearing] = React.useState(false);
  const [clearError, setClearError] = React.useState("");

  if (error) {
    return (
      <p className="text-xs text-status-error">
        {t("ml.inEffectFailed", { message: error.message })}
      </p>
    );
  }
  if (!effective) {
    return <p className="text-xs text-text-tertiary">{t("ml.inEffectLoading")}</p>;
  }

  const anySaved = effective.fields.some((f) => f.origin === "saved");

  const handleClear = async () => {
    if (!window.confirm(serverDefaultsQuestion(effective, t))) return;
    setClearError("");
    setClearing(true);
    try {
      await onUseServerDefaults();
    } catch (err: unknown) {
      setClearError(err instanceof Error ? err.message : t("ml.clearFailed"));
    } finally {
      setClearing(false);
    }
  };

  return (
    <div className="rounded-md border border-border bg-bg-primary p-3 space-y-2" data-testid="mail-in-effect">
      <h3 className="text-xs font-semibold text-text-primary">{t("ml.inEffect")}</h3>
      <dl className="grid grid-cols-[auto_1fr_auto] gap-x-4 gap-y-1 text-xs">
        {effective.fields.map((f) => (
          <React.Fragment key={f.field}>
            <dt className="text-text-tertiary">{f.label}</dt>
            <dd className="text-text-primary break-all">{f.value ?? "—"}</dd>
            <dd className={cn("text-right", f.origin === "saved" ? "text-accent" : "text-text-tertiary")}>
              {f.origin === "saved" ? t("ml.origin.saved") : t("ml.origin.server")}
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
          {t("ml.useDefaults")}
        </Button>
        {/* 17c: a disabled button says why. */}
        {!anySaved && (
          <span className="text-xs text-text-tertiary">
            {t("ml.nothingSaved")}
          </span>
        )}
        {clearError && <span className="text-xs text-status-error">{clearError}</span>}
      </div>
    </div>
  );
}

export function MailStatusPanel() {
  const t = useT();
  const intlLocale = useIntlLocale();
  const { status, error, refresh } = useMailStatus();

  if (error) {
    return <p className="text-xs text-status-error">{t("ml.statusFailed", { message: error.message })}</p>;
  }
  if (!status) {
    return <p className="text-xs text-text-tertiary">{t("ml.statusLoading")}</p>;
  }
  const { worker, last_mail: last, last_failure: failure } = status;

  return (
    <div className="rounded-md border border-border bg-bg-primary p-3 space-y-1.5 text-xs" data-testid="mail-status">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold text-text-primary">{t("ml.statusTitle")}</h3>
        <button
          type="button"
          onClick={() => refresh()}
          className="inline-flex items-center gap-1 text-text-tertiary hover:text-text-secondary"
        >
          <RefreshCw className="h-3 w-3" /> {t("ml.checkAgain")}
        </button>
      </div>
      <p>
        <span className="text-text-tertiary">{t("ml.worker")} </span>
        {worker.alive ? (
          <span className="text-status-success">{t("ml.running", { workers: worker.workers?.join(", ") ?? "" })}</span>
        ) : (
          <span className="text-status-error">
            {t("ml.notRunning", { detail: worker.detail ?? "" })}
          </span>
        )}
        {status.worker_last_seen_at && (
          <span className="text-text-tertiary"> · {t("ml.lastSeen", { when: when(status.worker_last_seen_at, intlLocale) })}</span>
        )}
      </p>
      <p>
        <span className="text-text-tertiary">{t("ml.lastMail")} </span>
        {last
          ? `${when(last.created_at, intlLocale)} · ${mailKindLabel(last.kind, t)} · ${
              mailStatusLabel(last.status, t)
            }${last.transport ? ` · ${last.transport}` : ""}`
          : t("ml.none")}
      </p>
      {failure && (
        <p className="text-status-error">
          <span className="text-text-tertiary">{t("ml.lastFailure")} </span>
          {when(failure.updated_at, intlLocale)} · {mailKindLabel(failure.kind, t)} · {failure.detail}
        </p>
      )}
      <p>
        <span className="text-text-tertiary">{t("ml.serverInEffect")} </span>
        {status.effective_smtp_host ?? status.transport ?? "—"}
      </p>
    </div>
  );
}

function RecentMailRow({ row }: { row: MailLogEntry }) {
  const t = useT();
  const intlLocale = useIntlLocale();
  return (
    <tr className="border-b border-border last:border-0 align-top">
      <td className="px-2 py-1.5 whitespace-nowrap text-text-tertiary">{when(row.created_at, intlLocale)}</td>
      <td className="px-2 py-1.5">{mailKindLabel(row.kind, t)}</td>
      <td className="px-2 py-1.5 break-all">{row.to_address ?? "—"}</td>
      <td className={cn("px-2 py-1.5", STATUS_CLASS[row.status])}>
        {mailStatusLabel(row.status, t)}
        {row.attempts > 1 && <span className="text-text-tertiary"> · {t("ml.attempts", { count: row.attempts })}</span>}
      </td>
      <td className="px-2 py-1.5 break-all text-text-tertiary">{row.transport ?? "—"}</td>
      <td className="px-2 py-1.5 break-words text-text-secondary">
        {row.status === "not_sent" ? t("ml.notSent", { detail: row.detail ?? t("ml.noReason") }) : row.detail ?? ""}
      </td>
    </tr>
  );
}

export function RecentMail() {
  const t = useT();
  const [status, setStatus] = React.useState("");
  const [kind, setKind] = React.useState("");
  const { page, error, isLoading, refresh } = useMailLog({ status, kind });

  const selectClass =
    "h-7 rounded-md border border-border bg-bg-secondary px-2 text-xs text-text-primary focus:outline-none focus:border-border-focus";

  return (
    <div className="space-y-2" data-testid="recent-mail">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-xs font-semibold text-text-primary mr-auto">{t("ml.recent")}</h3>
        <select aria-label={t("adm.col.status")} className={selectClass} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{t("ml.everyStatus")}</option>
          {Object.keys(MAIL_STATUS_LABELS).map((value) => (
            <option key={value} value={value}>
              {mailStatusLabel(value, t)}
            </option>
          ))}
        </select>
        <select aria-label={t("ml.col.kind")} className={selectClass} value={kind} onChange={(e) => setKind(e.target.value)}>
          <option value="">{t("ml.everyKind")}</option>
          {Object.keys(MAIL_KIND_LABELS).map((value) => (
            <option key={value} value={value}>
              {mailKindLabel(value, t)}
            </option>
          ))}
        </select>
        <Button variant="ghost" size="sm" onClick={() => refresh()} className="h-7 px-2 text-xs gap-1">
          <RefreshCw className="h-3 w-3" /> {t("ml.refresh")}
        </Button>
      </div>
      <p className="text-xs text-text-tertiary">
        {t("ml.accepted")}
      </p>
      {error ? (
        <p className="text-xs text-status-error">{t("ml.loadFailed", { message: error.message })}</p>
      ) : isLoading && !page ? (
        <p className="text-xs text-text-tertiary">{t("common.loading")}</p>
      ) : !page || page.items.length === 0 ? (
        <p className="text-xs text-text-tertiary">{t("ml.none")}</p>
      ) : (
        <div className="overflow-x-auto rounded-md border border-border">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-border text-left text-text-tertiary">
                <th className="px-2 py-1.5 font-medium">{t("ml.col.time")}</th>
                <th className="px-2 py-1.5 font-medium">{t("ml.col.kind")}</th>
                <th className="px-2 py-1.5 font-medium">{t("ml.col.to")}</th>
                <th className="px-2 py-1.5 font-medium">{t("adm.col.status")}</th>
                <th className="px-2 py-1.5 font-medium">{t("ml.col.server")}</th>
                <th className="px-2 py-1.5 font-medium">{t("ml.col.detail")}</th>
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
  const t = useT();
  if ((backupEmailState ?? "missing") === "verified") return null;
  return (
    <p className="text-xs text-status-warning" data-testid="no-reset-by-email">
      {t("ml.noReset")}
    </p>
  );
}
