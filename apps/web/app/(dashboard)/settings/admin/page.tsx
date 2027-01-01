"use client";

import * as React from "react";
import useSWR, { mutate } from "swr";
import * as Dialog from "@radix-ui/react-dialog";
import * as Popover from "@radix-ui/react-popover";
import {
  Users,
  X,
  Shield,
  Link2,
  Check,
  Search,
  Clock,
  ShieldAlert,
  UserCheck,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { api, ApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { ResetTwoFactorButton } from "@/components/settings/reset-two-factor-button";
import { Avatar } from "@/components/shared/avatar";
import { RequireTwoFactorSection } from "@/components/settings/require-two-factor-section";
import { ServicesSection } from "@/components/settings/services-section";
import { EmptyState } from "@/components/shared/empty-state";
import { CollapsibleSection } from "@/components/shared/collapsible-section";
import { PlainTh, SortableTh, useSort } from "@/components/shared/sortable";
import { useAuthStore } from "@/stores/auth-store";
import { useSiteSettings } from "@/hooks/use-site-settings";
import { EmailSettingsSection } from "@/components/settings/email-settings-section";
import { BrandingSection } from "@/components/settings/branding-section";
import { PhoneHint } from "@/components/shared/phone-hint";
import { NoResetByEmailNote } from "@/components/settings/mail-visibility";
import { useRouter } from "next/navigation";
import { useUrlParam } from "@/lib/use-url-state";
import { usePermissions } from "@/hooks/use-permissions";
import { CompanySecurityPanel } from "@/components/settings/company-security-panel";
import { useT, useIntlLocale, type TranslateFn } from "@/components/shared/i18n-provider";
import { SlotText, SLOT } from "@/components/shared/slot-text";
import type { MessageKey } from "@/lib/i18n/keys";
import type { UserStatus, AdminUser } from "@/types";

function BulkInviteDialog() {
  const t = useT();
  const [open, setOpen] = React.useState(false);
  const [emails, setEmails] = React.useState("");
  const [loading, setLoading] = React.useState(false);
  const [error, setError] = React.useState("");
  const [success, setSuccess] = React.useState("");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const emailList = emails
      .split(/[\n,]/)
      .map((e) => e.trim())
      .filter(Boolean);
    if (emailList.length === 0) return;
    setLoading(true);
    setError("");
    setSuccess("");
    let sent = 0;
    const skipped: string[] = [];
    const failed: string[] = [];
    try {
      for (const email of emailList) {
        try {
          const name = email.split("@")[0];
          await api.post("/users/invite", { email, name });
          sent++;
        } catch (err: unknown) {
          // The API answers 409 for an address that is already registered. The
          // status, not its sentence: that is translated into the reader's language.
          if (err instanceof ApiError && err.status === 409) {
            skipped.push(email);
          } else {
            failed.push(email);
          }
        }
      }
      const parts: string[] = [];
      if (sent > 0) parts.push(t("adm.bulk.sent", { count: sent }));
      if (skipped.length > 0)
        parts.push(t("adm.bulk.already", { count: skipped.length }));
      if (failed.length > 0) parts.push(t("adm.bulk.failedCount", { count: failed.length }));
      if (sent > 0 || skipped.length > 0) {
        setSuccess(parts.join(", "));
        if (failed.length === 0) {
          setEmails("");
          setTimeout(() => setOpen(false), 1500);
        }
      }
      if (failed.length > 0) {
        setError(t("adm.bulk.failedList", { emails: failed.join(", ") }));
      }
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("adm.bulk.failedSend"));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <Button variant="secondary" size="sm">
          <Users className="h-4 w-4" />
          {t("adm.bulk.button")}
        </Button>
      </Dialog.Trigger>

      <Dialog.Portal>
        <Dialog.Overlay className="fixed inset-0 z-40 bg-black/50 backdrop-blur-sm data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0" />
        <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-full max-w-md -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary p-6 shadow-xl data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95">
          <Dialog.Close className="absolute right-4 top-4 text-text-tertiary hover:text-text-primary transition-colors">
            <X className="h-4 w-4" />
          </Dialog.Close>

          <Dialog.Title className="text-base font-semibold text-text-primary">
            {t("adm.bulk.title")}
          </Dialog.Title>
          <Dialog.Description className="mt-1 text-sm text-text-secondary">
            {t("adm.bulk.desc")}
          </Dialog.Description>

          <form onSubmit={handleSubmit} className="mt-4 space-y-4">
            <div className="flex flex-col gap-1.5">
              <label className="text-sm font-medium text-text-secondary">
                {t("adm.bulk.emails")}
              </label>
              <textarea
                value={emails}
                onChange={(e) => setEmails(e.target.value)}
                placeholder="user1@example.com&#10;user2@example.com"
                rows={5}
                className="flex w-full rounded-md border border-border bg-bg-secondary px-3 py-2 text-sm text-text-primary placeholder:text-text-tertiary transition-colors focus:outline-none focus:border-border-focus focus:ring-1 focus:ring-border-focus resize-none"
              />
            </div>
            {error && <p className="text-xs text-status-error">{error}</p>}
            {success && (
              <p className="text-xs text-status-success">{success}</p>
            )}
            <div className="flex justify-end gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setOpen(false)}
              >
                {t("common.close")}
              </Button>
              <Button type="submit" size="sm" loading={loading}>
                {t("adm.bulk.send")}
              </Button>
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function useTimeZones(current: string): string[] {
  return React.useMemo(() => {
    let zones: string[] = [];
    try {
      zones = (Intl as unknown as { supportedValuesOf?: (k: string) => string[] })
        .supportedValuesOf?.("timeZone") ?? [];
    } catch {
      zones = [];
    }
    if (zones.length === 0) {
      zones = [
        "UTC", "Europe/Vienna", "Europe/London", "Europe/Berlin",
        "America/New_York", "America/Los_Angeles", "Asia/Kolkata", "Asia/Tokyo",
        "Australia/Sydney",
      ];
    }
    // The saved value always appears, even if this browser has never heard
    // of it — otherwise a <select> silently re-points at its first option
    // and the next Save would change a setting nobody touched.
    if (!zones.includes(current)) zones = [current, ...zones];
    if (!zones.includes("UTC")) zones = ["UTC", ...zones];
    return zones;
  }, [current]);
}

function TimezoneSection() {
  const t = useT();
  const { timezone, updateTimezone } = useSiteSettings();
  const [value, setValue] = React.useState(timezone);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState("");
  const [saved, setSaved] = React.useState(false);
  const zones = useTimeZones(timezone);

  React.useEffect(() => {
    setValue(timezone);
  }, [timezone]);

  // The point of showing this: "03:00 in Europe/Vienna" is abstract, and
  // the current local time makes it concrete enough to catch a wrong pick.
  const nowThere = React.useMemo(() => {
    try {
      return new Intl.DateTimeFormat(undefined, {
        timeZone: value, hour: "2-digit", minute: "2-digit", timeZoneName: "short",
      }).format(new Date());
    } catch {
      return null;
    }
  }, [value]);

  const handleSave = async () => {
    setError("");
    setSaving(true);
    try {
      await updateTimezone(value);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("adm.tz.failed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="rounded-lg border border-border bg-bg-secondary p-4 space-y-3">
      <div className="flex items-center gap-2">
        <Clock className="h-4 w-4 text-text-tertiary" />
        <h2 className="text-sm font-semibold text-text-primary">{t("adm.tz.title")}</h2>
      </div>
      <p className="text-xs text-text-secondary">
        {t("adm.tz.desc")}
        {nowThere && (
          <>
            {" "}
            <SlotText text={t("adm.tz.now", { time: SLOT })} slot={<strong>{nowThere}</strong>} />
          </>
        )}
      </p>
      <div className="flex items-center gap-2">
        <label
          htmlFor="platform-timezone"
          className="text-xs font-medium text-text-tertiary whitespace-nowrap"
        >
          {t("adm.tz.label")}
        </label>
        <select
          id="platform-timezone"
          value={value}
          onChange={(e) => {
            setValue(e.target.value);
            setError("");
          }}
          className="h-8 w-64 rounded-md border border-border bg-bg-secondary px-2 text-xs text-text-primary focus:outline-none focus:border-border-focus"
        >
          {zones.map((z) => (
            <option key={z} value={z}>{z}</option>
          ))}
        </select>
        <Button
          variant="secondary"
          size="sm"
          onClick={handleSave}
          loading={saving}
          disabled={value === timezone}
          className="h-8 px-3 text-xs"
        >
          {t("common.save")}
        </Button>
        {saved && <span className="text-xs text-status-success">{t("adm.saved")}</span>}
      </div>
      {error && <p className="text-xs text-status-error">{error}</p>}
    </section>
  );
}


// ─── Delete confirmation dialog (task 1, 2026-07-23) ───────────────────────
// Permanent, irreversible -- gated behind typing the literal text "DELETE".
function userStatusBadge(status: UserStatus, t: TranslateFn) {
  const map: Record<UserStatus, { label: string; className: string }> = {
    active: {
      label: t("adm.status.active"),
      className: "bg-status-success/15 text-status-success",
    },
    deactivated: {
      label: t("adm.status.deactivated"),
      className: "bg-status-error/15 text-status-error",
    },
    pending_invite: {
      label: t("adm.status.pending_invite"),
      className: "bg-status-warning/15 text-status-warning",
    },
    pending_verification: {
      label: t("adm.status.pending_verification"),
      className: "bg-bg-tertiary text-text-secondary",
    },
  };
  const cfg = map[status] ?? map.active;
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium",
        cfg.className,
      )}
    >
      {cfg.label}
    </span>
  );
}

// ─── User group block: independent bordered table per group, collapsible ──

/** Accessors, one per sortable column. Deliberately absent: **Actions**,
 *  which is controls, not a value — it stays a plain header rather than
 *  being given a sort that would not mean what the column shows. */
const USER_SORT = {
  user: (u: AdminUser) => u.name,
  role: (u: AdminUser) => u.role ?? null,
  status: (u: AdminUser) => u.status ?? null,
  joined: (u: AdminUser) => u.created_at,
};

function UserGroupBlock({
  title,
  users,
  storageKey,
  defaultCollapsed,
  renderRow,
}: {
  title: string;
  users: AdminUser[];
  /** Suffix of the localStorage key, so collapse state survives a reload. */
  storageKey: string;
  defaultCollapsed?: boolean;
  renderRow: (u: AdminUser) => React.ReactNode;
}) {
  const t = useT();
  // One sort per block, so sorting Admins leaves Members alone.
  const { sorted, sort } = useSort(users, USER_SORT, { key: "user" });

  if (users.length === 0) return null;

  return (
    <CollapsibleSection
      tone="block"
      title={title}
      count={users.length}
      storageKey={storageKey}
      defaultCollapsed={defaultCollapsed}
    >
      <table className="w-full text-sm min-w-[640px]">
        <thead>
          <tr className="border-b border-t border-border bg-bg-tertiary">
            <SortableTh label={t("adm.col.user")} sortKey="user" sort={sort} />
            <SortableTh label={t("adm.col.role")} sortKey="role" sort={sort} />
            <SortableTh label={t("adm.col.status")} sortKey="status" sort={sort} />
            <SortableTh label={t("adm.col.joined")} sortKey="joined" sort={sort} />
            <PlainTh label={t("adm.col.actions")} align="right" />
          </tr>
        </thead>
        <tbody>{sorted.map(renderRow)}</tbody>
      </table>
    </CollapsibleSection>
  );
}

// ─── Page ─────────────────────────────────────────────────────────────────
// Instance administration: who can sign in, whether 2FA is mandatory, what
// timezone scheduled jobs run in, and where mail goes. Per-company settings
// (number series, roles, tax profile) arrive in P0b on their own pages.

//: FreeFrame §200 — the escape hatches for a stuck account both need somebody else.
//:
//: A superadmin can clear another user's account-setup gate, and reset their
//: 2FA, from the user list below. Neither works on the LAST superadmin if
//: they are the one who is stuck: there is nobody left to press the button,
//: and the only way back is `apps/api/scripts/clear_account_gate.py` over
//: SSH — which this instance's operator may not have to hand, and which does
//: not exist at all for the 2FA case (admin_disable_two_factor deliberately
//: refuses self-use).
//:
//: So this says it once, where the person who can fix it is already standing.
//: Dismissible, and remembered per browser rather than per account, because
//: it is advice rather than state: a second superadmin either exists or does
//: not, and the banner reappears on its own if one is ever removed.
const SINGLE_SUPERADMIN_DISMISSED_KEY = "fb_single_superadmin_dismissed";

function SingleSuperadminBanner({ superadminCount }: { superadminCount: number }) {
  const t = useT();
  const [dismissed, setDismissed] = React.useState(true);

  React.useEffect(() => {
    // Read in an effect, not in the initial state: localStorage does not
    // exist during the server render, and reading it there is a hydration
    // mismatch. Defaulting to dismissed means the banner fades in rather
    // than flashing away.
    try {
      setDismissed(
        window.localStorage.getItem(SINGLE_SUPERADMIN_DISMISSED_KEY) === "1",
      );
    } catch {
      setDismissed(false);
    }
  }, []);

  if (superadminCount !== 1 || dismissed) return null;

  return (
    <div className="flex items-start gap-3 rounded-lg border border-status-warning/40 bg-status-warning/10 p-4">
      <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-status-warning" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-text-primary">
          {t("adm.single.title")}
        </p>
        <p className="mt-1 text-xs leading-relaxed text-text-secondary">
          {t("adm.single.body")}
        </p>
      </div>
      <button
        type="button"
        onClick={() => {
          setDismissed(true);
          try {
            window.localStorage.setItem(SINGLE_SUPERADMIN_DISMISSED_KEY, "1");
          } catch {
            // A browser refusing storage should not keep the banner from
            // closing for this session.
          }
        }}
        className="shrink-0 text-text-tertiary transition-colors hover:text-text-secondary"
        aria-label={t("adm.dismiss")}
      >
        <X className="h-4 w-4" />
      </button>
    </div>
  );
}


function UsersTab() {
  const t = useT();
  const intlLocale = useIntlLocale();
  const { user, isSuperAdmin } = useAuthStore();

  const { data: usersResp, isLoading: loadingUsers } = useSWR<AdminUser[]>(
    "/admin/users",
    () => api.get<AdminUser[]>("/admin/users"),
  );

  const handleDeactivate = async (userId: string) => {
    try {
      await api.patch(`/admin/users/${userId}/deactivate`);
      mutate("/admin/users");
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : t("adm.err.deactivate");
      alert(message);
    }
  };

  const handleReactivate = async (userId: string) => {
    try {
      await api.patch(`/admin/users/${userId}/reactivate`);
      mutate("/admin/users");
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : t("adm.err.reactivate");
      alert(message);
    }
  };

  const [copiedId, setCopiedId] = React.useState<string | null>(null);

  const [copyFailed, setCopyFailed] = React.useState<string | null>(null);

  const handleCopyInviteLink = async (u: AdminUser) => {
    if (!u.invite_token) return;
    const link = `${window.location.origin}/invite/${u.invite_token}`;
    // `navigator.clipboard` exists only in a SECURE CONTEXT. https and
    // http://localhost qualify; plain `http://192.168.1.100:3100` — which is
    // how the LAN test instance is reached (docs/deploy/server-test.md) — does
    // not, so the whole API is `undefined` there. This used to be
    // `navigator.clipboard.writeText(link)` unguarded, which threw a
    // TypeError before `setCopiedId` ran: the button did nothing, said
    // nothing, and the link was not on the clipboard either (rule 17c).
    //
    // On failure the link is shown instead, so it can still be copied by
    // hand — the point of the button is to get the link to the person, not to
    // use a particular browser API.
    try {
      if (!navigator.clipboard) throw new Error("no clipboard in this context");
      await navigator.clipboard.writeText(link);
      setCopyFailed(null);
      setCopiedId(u.id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      setCopiedId(null);
      setCopyFailed(link);
    }
  };

  const handleClearAccountGate = async (u: AdminUser) => {
    // Confirmed first: this waives a security requirement for a named
    // person, and it is one click away from the Deactivate button.
    if (
      !window.confirm(t("adm.gate.confirm", { email: u.email }))
    ) {
      return;
    }
    try {
      await api.patch(`/admin/users/${u.id}/clear-account-gate`);
      mutate("/admin/users");
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : t("adm.err.gate");
      alert(message);
    }
  };

  const handleToggleAdmin = async (
    userId: string,
    isCurrentlyAdmin: boolean,
  ) => {
    try {
      await api.patch(`/admin/users/${userId}/role`, {
        is_admin: !isCurrentlyAdmin,
      });
      mutate("/admin/users");
    } catch (err: unknown) {
      const message =
        err instanceof Error ? err.message : t("adm.err.role");
      alert(message);
    }
  };

  const [search, setSearch] = React.useState("");

  const filteredUsers = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return usersResp ?? [];
    return (usersResp ?? []).filter(
      (u) =>
        u.name.toLowerCase().includes(q) || u.email.toLowerCase().includes(q),
    );
  }, [usersResp, search]);

  // Search filters within each group; it doesn't collapse the admin/member
  // split. Deactivated users (any role) are pulled out into their own group
  // entirely rather than just sorted to the bottom.
  //
  // Ordering is not done here: each block sorts itself from its own column
  // headers.
  const admins = React.useMemo(
    () =>
      filteredUsers
        .filter((u) => u.role === "superadmin" && u.status !== "deactivated"),
    [filteredUsers],
  );
  const members = React.useMemo(
    () =>
      filteredUsers
        .filter((u) => u.role !== "superadmin" && u.status !== "deactivated"),
    [filteredUsers],
  );
  const deactivated = React.useMemo(
    () => filteredUsers.filter((u) => u.status === "deactivated"),
    [filteredUsers],
  );

  if (!isSuperAdmin) {
    return null;
  }

  const renderRow = (u: AdminUser) => (
    <tr
      key={u.id}
      className="border-b border-border last:border-0 hover:bg-bg-tertiary transition-colors"
    >
      <td className="px-4 py-3">
        <div className="flex items-center gap-2.5">
          <Avatar src={u.avatar_url} name={u.name} size="sm" />
          <div className="min-w-0">
            <p className="text-sm font-medium text-text-primary truncate">
              {u.name}
            </p>
            <p className="text-xs text-text-tertiary truncate">{u.email}</p>
            <NoResetByEmailNote backupEmailState={u.backup_email_state} />
          </div>
        </div>
      </td>
      <td className="px-4 py-3">
        {u.role === "superadmin" ? (
          <span className="inline-flex items-center gap-1 rounded-full bg-accent/10 px-2 py-0.5 text-xs font-medium text-accent">
            <Shield className="h-3 w-3" />
            {t("adm.role.admin")}
          </span>
        ) : (
          <span className="text-xs text-text-tertiary">{t("adm.role.user")}</span>
        )}
      </td>
      <td className="px-4 py-3">{userStatusBadge(u.status, t)}</td>
      <td className="px-4 py-3 text-xs text-text-tertiary">
        {u.created_at ? new Date(u.created_at).toLocaleDateString(intlLocale) : "—"}
      </td>
      <td className="px-4 py-3">
        <div className="flex items-center justify-end gap-2">
          {u.status === "pending_invite" && u.invite_token && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleCopyInviteLink(u)}
              className="gap-1"
            >
              {copiedId === u.id ? (
                <>
                  <Check className="h-3.5 w-3.5 text-status-success" />{" "}
                  {t("adm.copied")}
                </>
              ) : (
                <>
                  <Link2 className="h-3.5 w-3.5" /> {t("adm.copyLink")}
                </>
              )}
            </Button>
          )}
          {/* The clipboard is unavailable outside a secure context (plain
              http on a LAN IP), so the link is shown to be copied by hand
              rather than the button failing in silence. */}
          {copyFailed && copyFailed.endsWith(u.invite_token ?? "\u0000") && (
            <span className="max-w-[22rem] break-all text-xs text-text-tertiary">
              {t("adm.clipboard")}{" "}
              <code className="text-text-secondary">{copyFailed}</code>
            </span>
          )}
          {/* FreeFrame §200 — shown only for a user who is ACTUALLY gated, so it is
              not a standing button that waives a requirement nobody has.
              `must_set_password` and `backup_email_state` come from the same
              derived fields the server gates on, so this appears and
              disappears with the real state rather than with a flag. */}
          {(u.must_set_password ||
            (u.backup_email_state ?? "missing") !== "verified") && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleClearAccountGate(u)}
              className="gap-1"
              title={
                u.must_set_password
                  ? t("adm.gate.noPassword")
                  : t("adm.gate.resetAddress", {
                      state: t(`adm.gate.state.${u.backup_email_state}` as MessageKey),
                    })
              }
            >
              <UserCheck className="h-3.5 w-3.5" /> {t("adm.gate.clear")}
            </Button>
          )}
          {u.id !== user?.id && (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleToggleAdmin(u.id, u.role === "superadmin")}
            >
              {u.role === "superadmin" ? t("adm.removeAdmin") : t("adm.makeAdmin")}
            </Button>
          )}
          {u.id !== user?.id && u.two_factor_enabled && (
            <ResetTwoFactorButton user={u} onDone={() => mutate("/admin/users")} />
          )}
          {u.id !== user?.id && u.status === "active" ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleDeactivate(u.id)}
              className="text-status-error hover:text-status-error"
            >
              {t("adm.deactivate")}
            </Button>
          ) : u.id !== user?.id && u.status === "deactivated" ? (
            <Button
              variant="ghost"
              size="sm"
              onClick={() => handleReactivate(u.id)}
            >
              {t("adm.reactivate")}
            </Button>
          ) : u.id === user?.id ? (
            <span className="text-xs text-text-tertiary italic">{t("adm.you")}</span>
          ) : null}
        </div>
      </td>
    </tr>
  );

  return (
    <div className="space-y-6">
      {/* Counted off the UNFILTERED list, not `admins` — that one is
          narrowed by the search box, and a banner that appeared when
          somebody typed a name would be telling the truth about the wrong
          question. */}
      <SingleSuperadminBanner
        superadminCount={
          (usersResp ?? []).filter(
            (u) => u.role === "superadmin" && u.status !== "deactivated",
          ).length
        }
      />

      <section className="space-y-4">
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <h2 className="text-sm font-semibold text-text-primary">
            {t("adm.users.title")}
          </h2>
          <div className="flex items-center gap-2">
            <Input
              icon={<Search className="h-3.5 w-3.5" />}
              placeholder={t("adm.users.search")}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              className="h-8 w-72 max-w-full text-xs"
            />
            <BulkInviteDialog />
          </div>
        </div>

        {loadingUsers ? (
          <div className="space-y-2">
            {Array.from({ length: 5 }).map((_, i) => (
              <div
                key={i}
                className="h-12 animate-pulse rounded-lg bg-bg-tertiary"
              />
            ))}
          </div>
        ) : !usersResp || usersResp.length === 0 ? (
          <div className="rounded-lg border border-border bg-bg-secondary">
            <EmptyState
              icon={Users}
              title={t("adm.users.none")}
              description={t("adm.users.noneDesc")}
            />
          </div>
        ) : admins.length === 0 && members.length === 0 && deactivated.length === 0 ? (
          <div className="rounded-lg border border-border bg-bg-secondary">
            <EmptyState
              icon={Search}
              title={t("adm.users.noMatch")}
              description={t("adm.users.noMatchDesc")}
            />
          </div>
        ) : (
          <div className="space-y-4">
            <UserGroupBlock
              title={t("adm.group.admins")}
              users={admins}
              storageKey="admin-admins"
              renderRow={renderRow}
            />
            <UserGroupBlock
              title={t("adm.group.members")}
              users={members}
              storageKey="admin-members"
              renderRow={renderRow}
            />
            <UserGroupBlock
              title={t("adm.group.deactivated")}
              users={deactivated}
              storageKey="admin-deactivated"
              // Unchanged: this one has always started closed.
              defaultCollapsed
              renderRow={renderRow}
            />
          </div>
        )}
      </section>
    </div>
  );
}

// ─── The page: tabs instead of one long list ────────────────────────────────

type AdminTab = "users" | "security" | "email" | "branding" | "system";

const ADMIN_TABS: { value: AdminTab; label: MessageKey; installation: boolean }[] = [
  { value: "users", label: "adm.tab.users", installation: true },
  { value: "security", label: "adm.tab.security", installation: false },
  { value: "email", label: "adm.tab.email", installation: true },
  { value: "branding", label: "settings.nav.branding", installation: true },
  { value: "system", label: "adm.tab.system", installation: true },
];

/**
 * Settings → Admin.
 *
 * Reachable by an installation administrator (everything) and by a company
 * member who may edit company settings (the Security tab only: the company's
 * two-factor rules moved here from Settings → Company). Everybody's own
 * two-factor and password stay in Settings → Profile.
 */
export default function AdminPage() {
  const t = useT();
  const { user, isSuperAdmin } = useAuthStore();
  const { can, loaded } = usePermissions();
  const router = useRouter();
  const canCompanySecurity = loaded && can("company.settings.edit");

  const tabs = ADMIN_TABS.filter((tab) =>
    tab.installation ? isSuperAdmin : isSuperAdmin || canCompanySecurity,
  );
  const [wanted, setTab] = useUrlParam<AdminTab>("tab", "users", {
    allowed: ["users", "security", "email", "branding", "system"],
  });
  // A tab the person may not use falls back to the first one they may.
  const tab = tabs.some((x) => x.value === wanted) ? wanted : tabs[0]?.value;

  React.useEffect(() => {
    if (user && loaded && !isSuperAdmin && !canCompanySecurity) {
      router.replace("/");
    }
  }, [user, loaded, isSuperAdmin, canCompanySecurity, router]);

  if (!tab) return null;

  return (
    <div className="space-y-5 p-6">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent-muted">
          <Shield className="h-5 w-5 text-accent" />
        </div>
        <div>
          <h1 className="text-xl font-semibold text-text-primary">{t("settings.nav.admin")}</h1>
          <p className="text-sm text-text-secondary">
            {isSuperAdmin
              ? t("adm.sub.super")
              : t("adm.sub.company")}
          </p>
        </div>
      </div>

      <div
        role="tablist"
        aria-label={t("settings.nav.admin")}
        className="flex gap-1 border-b border-border"
      >
        {tabs.map(({ value, label }) => (
          <button
            key={value}
            role="tab"
            type="button"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
            className={cn(
              "border-b-2 px-3 py-2 text-sm",
              tab === value
                ? "border-accent font-medium text-text-primary"
                : "border-transparent text-text-secondary hover:text-text-primary",
            )}
          >
            {t(label)}
          </button>
        ))}
      </div>

      {tab === "users" && isSuperAdmin && <UsersTab />}
      {tab === "security" && (
        <div className="space-y-8">
          {isSuperAdmin && <RequireTwoFactorSection />}
          <CompanySecurityPanel />
        </div>
      )}
      {tab === "email" && isSuperAdmin && <EmailSettingsSection />}
      {tab === "branding" && isSuperAdmin && (
        <>
          <PhoneHint />
          <BrandingSection />
        </>
      )}
      {tab === "system" && isSuperAdmin && (
        <div className="space-y-6">
          <TimezoneSection />
          <ServicesSection />
        </div>
      )}
    </div>
  );
}
