"use client";

import * as React from "react";
import { mutate } from "swr";
import { Mail, Send } from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { useAuthStore } from "@/stores/auth-store";
import { useEmailSettings, MAIL_STATUS_KEY } from "@/hooks/use-email-settings";
import { MailInEffectBox, MailStatusPanel, RecentMail } from "@/components/settings/mail-visibility";
import { useT } from "@/components/shared/i18n-provider";
import type { MessageKey } from "@/lib/i18n/keys";

// ─── Email / SMTP settings (2026-07-30) ─────────────────────────────────────
// Deliberately backed by its own superadmin-only endpoint, NOT /site-settings
// -- that one is public (it serves login-page branding) and must never carry
// mail credentials. See apps/api/routers/email_settings.py.

type SmtpSecurity = "starttls" | "implicit_tls" | "none";

/** The three real arrangements, named the way an admin would recognise them
 *  rather than the way the column spells them. The port each one
 *  usually goes with is in the hint, because that is the thing people
 *  actually get wrong. */
const SMTP_SECURITY_OPTIONS: { value: SmtpSecurity; label: MessageKey; hint: MessageKey }[] = [
  {
    value: "starttls",
    label: "es.sec.starttls.label",
    hint: "es.sec.starttls.hint",
  },
  {
    value: "implicit_tls",
    label: "es.sec.implicit.label",
    hint: "es.sec.implicit.hint",
  },
  {
    value: "none",
    label: "es.sec.none.label",
    hint: "es.sec.none.hint",
  },
];

export function EmailSettingsSection() {
  const t = useT();
  const {
    settings,
    isLoading,
    update,
    sendTest,
    effective,
    effectiveError,
    resetToServerDefaults,
  } = useEmailSettings();
  const signedInEmail = useAuthStore((s) => s.user?.email ?? "");

  const [provider, setProvider] = React.useState("smtp");
  const [fromAddress, setFromAddress] = React.useState("");
  const [fromName, setFromName] = React.useState("");
  const [smtpHost, setSmtpHost] = React.useState("");
  const [smtpPort, setSmtpPort] = React.useState("");
  const [smtpUser, setSmtpUser] = React.useState("");
  // the checkbox this replaces could only say two things, and read
  // "off" as implicit TLS rather than as no encryption, so a plaintext relay
  // was unreachable. `smtpUseTls` is still sent alongside it so an older API
  // (or a .env-only install) keeps behaving the same.
  const [smtpSecurity, setSmtpSecurity] = React.useState<SmtpSecurity>("starttls");
  const [awsKeyId, setAwsKeyId] = React.useState("");
  const [awsRegion, setAwsRegion] = React.useState("");

  // Secrets are write-only: always blank on load, never pre-filled from the
  // server (which never sends them), and only transmitted when the admin
  // actually types something. Same convention as the profile page's own
  // password field.
  const [smtpPassword, setSmtpPassword] = React.useState("");
  const [awsSecret, setAwsSecret] = React.useState("");

  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState("");
  const [saved, setSaved] = React.useState(false);

  const [testTo, setTestTo] = React.useState("");
  const [testing, setTesting] = React.useState(false);
  const [testResult, setTestResult] = React.useState<{ ok: boolean; detail: string } | null>(null);

  // The test goes to the signed-in admin unless they type another address
  // (M1). Filled once, when the address is known; never over what they typed.
  const testToTouched = React.useRef(false);
  React.useEffect(() => {
    if (!testToTouched.current && signedInEmail) setTestTo(signedInEmail);
  }, [signedInEmail]);

  /** The log and the status page change with every send; reload both. */
  const reloadMailViews = () =>
    mutate(
      (key) => typeof key === "string" && (key.startsWith("/mail-log") || key === MAIL_STATUS_KEY),
    );

  React.useEffect(() => {
    if (!settings) return;
    setProvider(settings.mail_provider ?? settings.effective_provider ?? "smtp");
    setFromAddress(settings.mail_from_address ?? "");
    setFromName(settings.mail_from_name ?? "");
    setSmtpHost(settings.smtp_host ?? "");
    setSmtpPort(settings.smtp_port ? String(settings.smtp_port) : "");
    setSmtpUser(settings.smtp_user ?? "");
    // The EFFECTIVE mode, not the stored one: a never-configured install has
    // no stored value, and showing an empty/"none" selector there would say
    // "unencrypted" about a connection that is really STARTTLS by default.
    setSmtpSecurity(
      (settings.smtp_security ?? settings.effective_smtp_security ?? "starttls") as SmtpSecurity,
    );
    setAwsKeyId(settings.aws_mail_access_key_id ?? "");
    setAwsRegion(settings.aws_mail_region ?? "");
    // Secret boxes intentionally not repopulated.
  }, [settings]);

  const handleSave = async () => {
    setError("");
    setSaved(false);
    setSaving(true);
    try {
      await update({
        mail_provider: provider,
        mail_from_address: fromAddress,
        mail_from_name: fromName,
        smtp_host: smtpHost,
        smtp_port: smtpPort.trim() ? parseInt(smtpPort, 10) : null,
        smtp_user: smtpUser,
        smtp_security: smtpSecurity,
        // Kept in sync so the legacy boolean never contradicts the mode —
        // it is what .env.prod holds and what an older API would read.
        smtp_use_tls: smtpSecurity === "starttls",
        aws_mail_access_key_id: awsKeyId,
        aws_mail_region: awsRegion,
        // Saving the form never clears a stored secret. Sent explicitly
        // rather than omitted: the generated type (P0b-2) makes these two
        // required, because the API gives them a default and therefore always
        // has a value for them — and "false" is what this form means. Clearing
        // a secret is its own deliberate action, not a side effect of pressing
        // Save with an empty box.
        smtp_password_clear: false,
        aws_mail_secret_access_key_clear: false,
        // Only sent when non-empty -- an untouched box leaves the stored
        // credential alone rather than wiping it.
        ...(smtpPassword ? { smtp_password: smtpPassword } : {}),
        ...(awsSecret ? { aws_mail_secret_access_key: awsSecret } : {}),
      });
      setSmtpPassword("");
      setAwsSecret("");
      setSaved(true);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : t("es.failed"));
    } finally {
      setSaving(false);
    }
  };

  const handleTest = async () => {
    setTestResult(null);
    setTesting(true);
    try {
      const res = await sendTest(testTo.trim());
      setTestResult({ ok: res.success, detail: res.detail });
    } catch (err: unknown) {
      setTestResult({
        ok: false,
        detail: err instanceof Error ? err.message : t("es.testFailed"),
      });
    } finally {
      setTesting(false);
      reloadMailViews();
    }
  };

  const inputClass =
    "h-8 w-full rounded-md border border-border bg-bg-secondary px-2 text-xs text-text-primary placeholder:text-text-tertiary focus:outline-none focus:border-border-focus";

  return (
    <section className="rounded-lg border border-border bg-bg-secondary p-4 space-y-4">
      <div className="flex items-center gap-2">
        <Mail className="h-4 w-4 text-text-tertiary" />
        <h2 className="text-sm font-semibold text-text-primary">{t("es.title")}</h2>
      </div>

      <p className="text-xs text-text-secondary">
        {isLoading
          ? t("common.loading")
          : settings?.using_env_fallback
            ? settings?.effective_smtp_host
              ? t("es.envHost", { host: settings.effective_smtp_host })
              : t("es.env")
            : t("es.savedHere")}
      </p>

      {/* M1: the sentence above in concrete terms — every field a send uses
          right now, and where each one came from. */}
      <MailInEffectBox
        effective={effective}
        error={effectiveError}
        onUseServerDefaults={async () => {
          await resetToServerDefaults();
          reloadMailViews();
        }}
      />

      <MailStatusPanel />

      <div className="flex items-center gap-2">
        <label className="text-xs font-medium text-text-tertiary w-28 shrink-0">{t("es.provider")}</label>
        <select
          value={provider}
          onChange={(e) => setProvider(e.target.value)}
          className="h-8 rounded-md border border-border bg-bg-secondary px-2 text-xs text-text-primary focus:outline-none focus:border-border-focus"
        >
          <option value="smtp">SMTP</option>
          <option value="ses">AWS SES</option>
        </select>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1.5">
          <label className="text-xs font-medium text-text-tertiary">{t("es.fromAddress")}</label>
          <input className={inputClass} value={fromAddress} onChange={(e) => setFromAddress(e.target.value)} placeholder="noreply@example.com" />
        </div>
        <div className="space-y-1.5">
          <label className="text-xs font-medium text-text-tertiary">{t("es.fromName")}</label>
          <input className={inputClass} value={fromName} onChange={(e) => setFromName(e.target.value)} placeholder="FilmBill" />
        </div>
      </div>

      {provider === "smtp" ? (
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary">{t("es.host")}</label>
            <input className={inputClass} value={smtpHost} onChange={(e) => setSmtpHost(e.target.value)} placeholder="smtp.office365.com" />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary">{t("es.port")}</label>
            <input className={inputClass} type="number" value={smtpPort} onChange={(e) => setSmtpPort(e.target.value)} placeholder="587" />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary">{t("es.user")}</label>
            <input className={inputClass} value={smtpUser} onChange={(e) => setSmtpUser(e.target.value)} autoComplete="off" />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary">
              {t("es.password")} {settings?.smtp_password_set && <span className="text-text-tertiary">{t("es.savedTag")}</span>}
            </label>
            <input
              className={inputClass}
              type="password"
              value={smtpPassword}
              onChange={(e) => setSmtpPassword(e.target.value)}
              placeholder={settings?.smtp_password_set ? t("es.keep") : t("es.notSet")}
              autoComplete="new-password"
            />
          </div>
          <div className="col-span-2 space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary" htmlFor="smtp-security">
              {t("es.encryption")}
            </label>
            <select
              id="smtp-security"
              className={inputClass}
              value={smtpSecurity}
              onChange={(e) => setSmtpSecurity(e.target.value as SmtpSecurity)}
            >
              {SMTP_SECURITY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {t(opt.label)}
                </option>
              ))}
            </select>
            <p className="text-xs text-text-tertiary">
              {t(SMTP_SECURITY_OPTIONS.find((o) => o.value === smtpSecurity)?.hint ?? "es.sec.starttls.hint")}
            </p>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3">
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary">{t("es.accessKey")}</label>
            <input className={inputClass} value={awsKeyId} onChange={(e) => setAwsKeyId(e.target.value)} autoComplete="off" />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary">
              {t("es.secretKey")} {settings?.aws_mail_secret_access_key_set && <span className="text-text-tertiary">{t("es.savedTag")}</span>}
            </label>
            <input
              className={inputClass}
              type="password"
              value={awsSecret}
              onChange={(e) => setAwsSecret(e.target.value)}
              placeholder={settings?.aws_mail_secret_access_key_set ? t("es.keep") : t("es.notSet")}
              autoComplete="new-password"
            />
          </div>
          <div className="space-y-1.5">
            <label className="text-xs font-medium text-text-tertiary">{t("es.region")}</label>
            <input className={inputClass} value={awsRegion} onChange={(e) => setAwsRegion(e.target.value)} placeholder="ap-south-1" />
          </div>
        </div>
      )}

      <div className="flex items-center gap-2">
        <Button variant="secondary" size="sm" onClick={handleSave} loading={saving} className="h-8 px-3 text-xs">
          {t("common.save")}
        </Button>
        {saved && <span className="text-xs text-status-success">{t("settings.saved")}</span>}
        {error && <span className="text-xs text-status-error">{error}</span>}
      </div>

      <div className="border-t border-border pt-3 space-y-2">
        <label className="text-xs font-medium text-text-tertiary">
          {t("es.testLabel")}
        </label>
        <div className="flex items-center gap-2">
          <input
            className={inputClass + " max-w-xs"}
            type="email"
            aria-label={t("es.testTo")}
            value={testTo}
            onChange={(e) => {
              testToTouched.current = true;
              setTestTo(e.target.value);
            }}
            placeholder="you@example.com"
          />
          <Button
            variant="secondary"
            size="sm"
            onClick={handleTest}
            loading={testing}
            disabled={!testTo.trim()}
            className="h-8 px-3 text-xs"
          >
            <Send className="h-3.5 w-3.5" />
            {t("es.sendTest")}
          </Button>
        </div>
        {/* 17c: the button is disabled only for an empty box, and says so. */}
        {!testTo.trim() && (
          <p className="text-xs text-text-tertiary">{t("es.enterAddress")}</p>
        )}
        {testResult && (
          <p
            data-testid="test-result"
            className={cn("text-xs", testResult.ok ? "text-status-success" : "text-status-error")}
          >
            {testResult.detail}
          </p>
        )}
      </div>

      <div className="border-t border-border pt-3">
        <RecentMail />
      </div>
    </section>
  );
}
