"use client";

import * as React from "react";
import { ShieldCheck } from "lucide-react";
import { useSiteSettings } from "@/hooks/use-site-settings";
import { Button } from "@/components/ui/button";
import { useT } from "@/components/shared/i18n-provider";
import { SlotText, SLOT } from "@/components/shared/slot-text";

/**
 * The instance-wide "require 2FA" switch, for admin settings.
 *
 * Its own file rather than another section inside admin/page.tsx, for a
 * reason worth writing down: a Next page module may only export the keys
 * Next knows about, so exporting this from there to test it in isolation
 * fails the build's own type check ("not assignable to type 'never'").
 * Rendering the whole admin page to exercise one toggle would drag in SWR,
 * the user table and the email settings panel, and break for reasons that
 * have nothing to do with this switch.
 *
 * Shaped after TimezoneSection, the section it sits beside: same card, same
 * save/saved/error handling.
 */
export function RequireTwoFactorSection() {
  const t = useT();
  const { requireTwoFactor, updateRequireTwoFactor } = useSiteSettings();
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState("");
  const [saved, setSaved] = React.useState(false);

  const handleToggle = async (next: boolean) => {
    setError("");
    setSaving(true);
    try {
      await updateRequireTwoFactor(next);
      setSaved(true);
      setTimeout(() => setSaved(false), 2000);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("adm.req.failed"));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="rounded-lg border border-border bg-bg-secondary p-4 space-y-3">
      <div className="flex items-center gap-2">
        <ShieldCheck className="h-4 w-4 text-text-tertiary" />
        <h2 className="text-sm font-semibold text-text-primary">
          {t("adm.req.title")}
        </h2>
      </div>
      <p className="text-xs text-text-secondary">
        {t("adm.req.desc")}
      </p>
      <div className="flex items-center gap-2">
        <Button
          variant="secondary"
          size="sm"
          onClick={() => handleToggle(!requireTwoFactor)}
          loading={saving}
          className="h-8 px-3 text-xs"
        >
          {requireTwoFactor ? t("adm.req.turnOff") : t("adm.req.turnOn")}
        </Button>
        <span className="text-xs text-text-tertiary">
          <SlotText
            text={t("adm.req.now", { state: SLOT })}
            slot={<strong>{requireTwoFactor ? t("adm.req.required") : t("adm.req.optional")}</strong>}
          />
        </span>
        {saved && <span className="text-xs text-status-success">{t("adm.saved")}</span>}
      </div>
      {error && <p className="text-xs text-status-error">{error}</p>}
    </section>
  );
}
