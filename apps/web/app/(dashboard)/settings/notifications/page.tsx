"use client";

import * as React from "react";
import { Bell, ListChecks, Loader2, MessageSquare } from "lucide-react";
import { api } from "@/lib/api";
import { useAuthStore } from "@/stores/auth-store";
import { useT } from "@/components/shared/i18n-provider";

/**
 * P0a offers the email-frequency control and nothing else.
 *
 * FreeFrame's six per-category switches were about comments, uploads and
 * asset status; FilmBill has none of those events. Keeping the switches with
 * billing-sounding labels would recreate the exact bug the preference gate
 * exists to prevent — a control that gates nothing is worse than no control,
 * because it is a false statement to the user. Each category arrives here and
 * in apps/api/services/notification_prefs.py in the same change as the event
 * it describes (SCOPE §5.5, §9, §14).
 */

interface NotifPrefs {
  email_frequency: string;
  [key: string]: string;
}

const defaults: NotifPrefs = {
  email_frequency: "instant",
};

export default function NotificationsPage() {
  const t = useT();
  const { user } = useAuthStore();
  const [prefs, setPrefs] = React.useState<NotifPrefs>(defaults);
  const [saving, setSaving] = React.useState(false);

  // Load from user preferences
  React.useEffect(() => {
    if (!user?.preferences) return;
    const notif = (user.preferences.notifications ?? {}) as Record<
      string,
      unknown
    >;
    const merged: NotifPrefs = { ...defaults };
    Object.entries(notif).forEach(([key, value]) => {
      if (typeof value === "string") {
        merged[key] = value;
      }
    });
    setPrefs(merged);
  }, [user?.preferences]);

  async function updatePref(key: string, value: string) {
    const updated = { ...prefs, [key]: value };
    setPrefs(updated);
    setSaving(true);
    try {
      await api.patch("/auth/me/preferences", { notifications: updated });
    } catch {}
    setSaving(false);
  }

  return (
    <div className="p-6 max-w-3xl space-y-8">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent-muted">
          <Bell className="h-5 w-5 text-accent" />
        </div>
        <div className="flex-1">
          <h1 className="text-lg font-semibold text-text-primary">
            {t("notifications.title")}
          </h1>
          <p className="text-sm text-text-secondary">
            {t("notifs.subtitle")}
          </p>
        </div>
        {saving && (
          <Loader2 className="h-4 w-4 animate-spin text-text-tertiary" />
        )}
      </div>

      {/* Email Frequency */}
      <section className="space-y-4">
        <div className="flex items-start gap-3 p-4 rounded-lg border border-border bg-bg-secondary">
          <Bell className="h-5 w-5 text-text-secondary mt-0.5" />
          <div className="flex-1">
            <h3 className="text-sm font-medium text-text-primary">
              {t("notifs.emailFreq")}
            </h3>
            <p className="text-xs text-text-tertiary mt-1">
              {t("notifs.emailFreqText")}
            </p>
            <select
              value={prefs.email_frequency}
              onChange={(e) => updatePref("email_frequency", e.target.value)}
              className="mt-3 w-40 rounded-md border border-border bg-bg-tertiary px-3 py-1.5 text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-accent"
            >
              <option value="instant">{t("notifs.instant")}</option>
              <option value="15min">{t("notifs.min15")}</option>
              <option value="hourly">{t("notifs.hourly")}</option>
              <option value="daily">{t("notifs.daily")}</option>
              <option value="never">{t("notifs.never")}</option>
            </select>
          </div>
        </div>
      </section>

      {/* Mentions and replies (N1): the first per-category control. Each
          category is added here and in services/notification_prefs.py
          together, so no control gates nothing. */}
      <section className="space-y-4">
        <div className="flex items-start gap-3 p-4 rounded-lg border border-border bg-bg-secondary">
          <MessageSquare className="h-5 w-5 text-text-secondary mt-0.5" />
          <div className="flex-1">
            <h3 className="text-sm font-medium text-text-primary">
              {t("notifs.mentions")}
            </h3>
            <p className="text-xs text-text-tertiary mt-1">
              {t("notifs.mentionsText")}
            </p>
            <select
              aria-label={t("notifs.mentions")}
              value={prefs.mentions ?? "all_on"}
              onChange={(e) => updatePref("mentions", e.target.value)}
              className="mt-3 w-full max-w-xs rounded-md border border-border bg-bg-tertiary px-3 py-1.5 text-base md:text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-accent"
            >
              <option value="all_on">{t("notifs.catAll")}</option>
              <option value="in_app">{t("notifs.catInApp")}</option>
              <option value="all_off">{t("notifs.catOff")}</option>
            </select>
          </div>
        </div>
      </section>

      {/* Tasks (N2): a task given to you, your task ticked by a colleague,
          and the daily task reminder. */}
      <section className="space-y-4">
        <div className="flex items-start gap-3 p-4 rounded-lg border border-border bg-bg-secondary">
          <ListChecks className="h-5 w-5 text-text-secondary mt-0.5" />
          <div className="flex-1">
            <h3 className="text-sm font-medium text-text-primary">
              {t("notifs.tasks")}
            </h3>
            <p className="text-xs text-text-tertiary mt-1">
              {t("notifs.tasksText")}
            </p>
            <select
              aria-label={t("notifs.tasks")}
              value={prefs.tasks ?? "all_on"}
              onChange={(e) => updatePref("tasks", e.target.value)}
              className="mt-3 w-full max-w-xs rounded-md border border-border bg-bg-tertiary px-3 py-1.5 text-base md:text-sm text-text-primary focus:outline-none focus:ring-2 focus:ring-accent"
            >
              <option value="all_on">{t("notifs.catAll")}</option>
              <option value="in_app">{t("notifs.catInApp")}</option>
              <option value="all_off">{t("notifs.catOff")}</option>
            </select>
          </div>
        </div>
      </section>

      <section className="space-y-3">
        <h2 className="text-sm font-semibold text-text-primary">
          {t("notifs.aboutTitle")}
        </h2>
        <div className="p-4 rounded-lg border border-border bg-bg-secondary">
          <p className="text-sm text-text-secondary">
            {t("notifs.aboutText")}
          </p>
          <p className="text-xs text-text-tertiary mt-2">
            {t("notifs.aboutMore")}
          </p>
        </div>
      </section>

      <div className="p-4 rounded-lg bg-bg-tertiary border border-border">
        <p className="text-xs text-text-secondary">
          {t("notifs.always")}
        </p>
      </div>
    </div>
  );
}
