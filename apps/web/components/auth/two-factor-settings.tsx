'use client'

import * as React from 'react'
import { ShieldCheck } from 'lucide-react'
import { api, ApiError } from '@/lib/api'
import { setTokens } from '@/lib/auth'
import { useAuthStore } from '@/stores/auth-store'
import { Button } from '@/components/ui/button'
import { CodeInput, EMPTY_CODE } from '@/components/auth/code-input'
import { BackupCodes } from '@/components/auth/backup-codes'
import { CodeConfirmDialog } from '@/components/auth/code-confirm-dialog'
import { useT } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'
import type {
  AuthTokens,
  TwoFactorMethod,
  TwoFactorSetupResponse,
  TwoFactorConfirmResponse,
  TwoFactorDisableResponse,
  TwoFactorBackupCodesResponse,
} from '@/types'

/** What the user calls it, rather than what the column calls it. */
const METHOD_KEY: Record<TwoFactorMethod, MessageKey> = {
  totp: 'tfa.methodApp',
  email: 'tfa.methodEmail',
}

type Stage = 'idle' | 'choose' | 'totp' | 'email' | 'backup'

/**
 * Swap in the replacement pair an action handed back.
 *
 * Null-tolerant on purpose. Every FreeFrame §199 endpoint populates `tokens`, but
 * typing it nullable and checking here means this component keeps working
 * against an API that has not deployed the change yet — where the honest
 * behaviour is "keep the tokens we have", not "store undefined". Storing
 * undefined is exactly the bug FreeFrame §196 had to fix on the login screen, and
 * `setTokens` would write the literal string.
 */
function adoptTokens(tokens: AuthTokens | null | undefined) {
  if (!tokens?.access_token || !tokens?.refresh_token) return
  setTokens(tokens.access_token, tokens.refresh_token)
}

/**
 * Self-service two-factor, for the profile settings page.
 *
 * Reads the user's own state from /auth/me, which FreeFrame taught to report it.
 * Every action that WEAKENS the account — turning 2FA off, replacing the
 * backup codes, or starting a replacement enrolment — is gated on a
 * current code first, because a valid session alone must not be enough to
 * undo the protection that exists precisely because sessions get stolen.
 * The third of those is the one easiest to forget: starting a new enrolment
 * is not obviously destructive, and it is the most destructive of all, since
 * it decides what the account will answer to next.
 */
export function TwoFactorSettings() {
  const t = useT()
  const { user, fetchUser } = useAuthStore()
  // from /auth/me, not /site-settings' `require_2fa`. Those answer
  // different questions: `require_2fa` is "does this instance require it"
  // (what the login screen needs), this is "does the policy apply to ME"
  // (what this button needs). They coincide today and stop coinciding the
  // moment `two_factor_required_for` grows its per-role form. Reading the
  // same field the desktop reads is also what stops the two platforms
  // disagreeing about whether the button works.
  const requireTwoFactor = !!user?.two_factor_required
  const enrolled = !!user?.two_factor_enabled
  const method = (user?.two_factor_method ?? null) as TwoFactorMethod | null
  /** FreeFrame §205 — an email-factor user has no authenticator to open, so every
   *  re-auth dialog has to mail them a code. A TOTP user gets none. */
  const reauthNeedsMail = enrolled && method === 'email'

  const [stage, setStage] = React.useState<Stage>('idle')
  const [pendingMethod, setPendingMethod] = React.useState<TwoFactorMethod | null>(null)
  const [reauthFor, setReauthFor] = React.useState<null | 'enrol' | 'disable' | 'regenerate'>(null)
  const [secret, setSecret] = React.useState('')
  const [qr, setQr] = React.useState('')
  const [code, setCode] = React.useState<string[]>(EMPTY_CODE)
  const [codeError, setCodeError] = React.useState('')
  const [notice, setNotice] = React.useState('')
  const [error, setError] = React.useState('')
  const [success, setSuccess] = React.useState('')
  const [backupCodes, setBackupCodes] = React.useState<string[] | null>(null)
  /** Why the codes are on screen — the acknowledgement means something
   *  different for a fresh enrolment than for a replacement set. */
  const [backupReason, setBackupReason] = React.useState<'enrol' | 'regenerate'>('enrol')
  const [busy, setBusy] = React.useState(false)
  /** FreeFrame §205 — what the re-auth dialog says about the mail it just sent. */
  const [reauthNotice, setReauthNotice] = React.useState('')

  /** POST /auth/2fa/send-reauth-code.
   *
   *  `force` is false when a dialog opens — a code already in the inbox must
   *  not be invalidated by merely looking at the screen (FreeFrame §194's rule) — and
   *  true for "Send it again", where the user is saying the first one did
   *  not arrive.
   */
  async function sendReauthCode(force: boolean) {
    await api.post(`/auth/2fa/send-reauth-code?force=${force}`)
    setReauthNotice(
      force
        ? t('tfa.reauthResent', { email: user?.email ?? '' })
        : t('auth.codeSent', { email: user?.email ?? '' }),
    )
  }

  /** Open one of the three re-auth dialogs, mailing a code first when the
   *  user's factor is email. The send is best-effort: a failed mail must not
   *  stop the dialog opening, because a backup code is a perfectly good way
   *  through it and FreeFrame §205 just made backup codes typeable. */
  async function openReauth(which: 'enrol' | 'disable' | 'regenerate') {
    setSuccess('')
    setReauthNotice('')
    setReauthFor(which)
    if (!reauthNeedsMail) return
    try {
      await sendReauthCode(false)
    } catch {
      setReauthNotice(t('tfa.reauthFail'))
    }
  }

  function reset() {
    setStage('idle')
    setPendingMethod(null)
    setSecret('')
    setQr('')
    setCode(EMPTY_CODE)
    setCodeError('')
    setNotice('')
    setBackupCodes(null)
  }

  /** POST /auth/2fa/setup. `reauthCode` is present exactly when the account
   *  already has a live enrolment to protect. */
  async function startSetup(m: TwoFactorMethod, reauthCode?: string) {
    const res = await api.post<TwoFactorSetupResponse>('/auth/2fa/setup', {
      method: m,
      ...(reauthCode ? { reauth_code: reauthCode } : {}),
    })
    setCode(EMPTY_CODE)
    setCodeError('')
    if (res.method === 'email') {
      setNotice(
        res.email_code_sent
          ? t('auth.codeSent', { email: user?.email ?? '' })
          : t('auth.codeAlreadySent', { email: user?.email ?? '' }),
      )
      setStage('email')
    } else {
      setSecret(res.secret ?? '')
      setQr(res.qr_code_data_uri ?? '')
      setStage('totp')
    }
  }

  async function chooseMethod(m: TwoFactorMethod) {
    setError('')
    if (enrolled) {
      // Replacing a live factor needs proof of the current one first. The
      // method is chosen before the prompt so the dialog can fail and be
      // retried without losing the choice.
      setPendingMethod(m)
      void openReauth('enrol')
      return
    }
    setBusy(true)
    try {
      await startSetup(m)
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : t('auth.setupStartFailed'))
    } finally {
      setBusy(false)
    }
  }

  async function confirmSetup(value: string) {
    setCodeError('')
    setBusy(true)
    try {
      const res = await api.post<TwoFactorConfirmResponse>('/auth/2fa/confirm-setup', {
        code: value,
      })
      // adopted BEFORE anything else this component does, including
      // the /auth/me refetch on the way out of the backup-codes screen.
      // Enrolling bumps token_version, so the tokens this tab is holding
      // stopped working the moment that response was written; the next
      // request would 401 and sign the user out of the enrolment they just
      // completed.
      adoptTokens(res.tokens)
      // Held, not redirected past: hashed server-side the moment they are
      // issued, so this screen is the only time they exist in readable form.
      setBackupCodes(res.backup_codes)
      setBackupReason('enrol')
      setStage('backup')
    } catch (err) {
      setCodeError(err instanceof ApiError ? err.detail : t('auth.invalidCodeRetry'))
      setCode(EMPTY_CODE)
    } finally {
      setBusy(false)
    }
  }

  async function handleBackupAcknowledged() {
    const reason = backupReason
    reset()
    // /auth/me is the source of "is it on, and which method" — refetching is
    // what makes this section reflect what just happened. Worth doing after a
    // regeneration too: nothing about the enrolment changed, but the call
    // costs one request and keeps one path rather than two.
    await fetchUser()
    setSuccess(
      reason === 'enrol'
        ? t('tfa.nowOn')
        : t('tfa.newCodes'),
    )
  }

  async function handleReauthConfirmed(value: string) {
    if (reauthFor === 'enrol') {
      if (!pendingMethod) return
      await startSetup(pendingMethod, value)
      setReauthFor(null)
      return
    }
    if (reauthFor === 'disable') {
      const res = await api.post<TwoFactorDisableResponse>('/auth/2fa/disable', {
        code: value,
      })
      adoptTokens(res.tokens) // FreeFrame §199 — see confirmSetup
      setReauthFor(null)
      reset()
      await fetchUser()
      setSuccess(t('tfa.nowOff'))
      return
    }
    if (reauthFor === 'regenerate') {
      const res = await api.post<TwoFactorBackupCodesResponse>(
        '/auth/2fa/regenerate-backup-codes',
        { code: value },
      )
      adoptTokens(res.tokens) // FreeFrame §199 — see confirmSetup
      setReauthFor(null)
      setBackupCodes(res.backup_codes)
      setBackupReason('regenerate')
      setStage('backup')
    }
  }

  // ─── Render ──────────────────────────────────────────────────────────────

  if (stage === 'backup' && backupCodes) {
    return (
      <section className="rounded-lg border border-border bg-bg-secondary p-5">
        <BackupCodes codes={backupCodes} onAcknowledge={handleBackupAcknowledged} />
      </section>
    )
  }

  return (
    <section className="rounded-lg border border-border bg-bg-secondary p-5 space-y-3">
      <div className="flex items-center gap-2">
        <ShieldCheck className="h-4 w-4 text-text-tertiary" />
        <h2 className="text-sm font-semibold text-text-primary">{t('tfa.title')}</h2>
      </div>

      {stage === 'idle' && (
        <>
          <p className="text-xs text-text-secondary">
            {enrolled && method
              ? t('tfa.onUsing', { method: t(METHOD_KEY[method]) })
              : t('tfa.off')}
          </p>

          {success && <p className="text-xs text-status-success">{success}</p>}
          {error && <p className="text-xs text-status-error">{error}</p>}

          <div className="flex flex-wrap items-center gap-2">
            {enrolled ? (
              <>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => { setSuccess(''); setStage('choose') }}
                >
                  {t('tfa.changeMethod')}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => openReauth('regenerate')}
                >
                  {t('tfa.regenerate')}
                </Button>
                {/* FreeFrame §205 — disabled WITH THE REASON NEXT TO IT while the
                    instance requires two-factor. Hidden would have been
                    fewer pixels and a support ticket: a control that
                    vanishes leaves the user hunting for it, whereas a dead
                    one that says why answers the question on the spot. The
                    server refuses this with a 403 regardless — see
                    disable_two_factor — so this is the explanation, not the
                    enforcement. */}
                <Button
                  variant="secondary"
                  size="sm"
                  className="text-status-error hover:text-status-error"
                  disabled={requireTwoFactor}
                  onClick={() => openReauth('disable')}
                >
                  {t('tfa.turnOff')}
                </Button>
                {requireTwoFactor && (
                  <p
                    className="text-xs text-text-tertiary"
                    data-testid="disable-blocked-reason"
                  >
                    {t('tfa.required')}
                  </p>
                )}
              </>
            ) : (
              <Button
                variant="primary"
                size="sm"
                onClick={() => { setSuccess(''); setStage('choose') }}
              >
                {t('tfa.enable')}
              </Button>
            )}
          </div>
        </>
      )}

      {stage === 'choose' && (
        <>
          <p className="text-xs text-text-secondary">
            {t('tfa.chooseText')}
          </p>
          {error && <p className="text-xs text-status-error">{error}</p>}
          <div className="flex flex-col gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => chooseMethod('totp')}
              className="rounded-md border border-border bg-bg-primary p-3 text-left transition-colors hover:border-border-focus disabled:opacity-60"
            >
              <span className="block text-sm font-medium text-text-primary">{t('auth.methodApp')}</span>
              <span className="block text-xs text-text-tertiary mt-0.5">
                {t('auth.methodAppText')}
              </span>
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => chooseMethod('email')}
              className="rounded-md border border-border bg-bg-primary p-3 text-left transition-colors hover:border-border-focus disabled:opacity-60"
            >
              <span className="block text-sm font-medium text-text-primary">{t('auth.methodEmail')}</span>
              <span className="block text-xs text-text-tertiary mt-0.5">
                {t('tfa.emailMethodText', { email: user?.email ?? '' })}
              </span>
            </button>
          </div>
          <Button variant="secondary" size="sm" onClick={reset}>{t('common.cancel')}</Button>
        </>
      )}

      {(stage === 'totp' || stage === 'email') && (
        <>
          {stage === 'totp' ? (
            <>
              <p className="text-xs text-text-secondary">
                {t('auth.totpText')}
              </p>
              {qr && (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={qr}
                  alt={t('auth.qrAlt')}
                  className="h-40 w-40 rounded-md bg-white p-2"
                />
              )}
              {secret && (
                <p className="text-2xs text-text-tertiary">
                  {t('auth.cantScan')}{' '}
                  <span className="font-mono text-text-secondary">{secret}</span>
                </p>
              )}
            </>
          ) : (
            <p className="text-xs text-text-secondary">{notice}</p>
          )}

          <div className="max-w-xs space-y-2">
            <CodeInput
              value={code}
              onChange={(next) => { setCode(next); setCodeError('') }}
              onComplete={confirmSetup}
              invalid={!!codeError}
              autoFocus
            />
            {codeError && <p className="text-xs text-status-error">{codeError}</p>}
          </div>

          <div className="flex items-center gap-2">
            <Button
              variant="primary"
              size="sm"
              loading={busy}
              onClick={() => confirmSetup(code.join(''))}
            >
              {t('auth.turnOnTwoFactor')}
            </Button>
            <Button variant="secondary" size="sm" onClick={reset}>{t('common.cancel')}</Button>
          </div>

          {stage === 'email' && !enrolled && (
            <button
              type="button"
              onClick={() => chooseMethod('email')}
              className="text-xs text-text-tertiary hover:text-text-secondary transition-colors"
            >
              {t('auth.sendAgain')}
            </button>
          )}
          {stage === 'email' && enrolled && (
            // No resend button while REPLACING a live factor: FreeFrame makes
            // every /2fa/setup call on an enrolled account require fresh
            // proof, and the proof the user just gave may have been a
            // single-use backup code. Re-prompting for it behind a "send
            // again" link would be a worse surprise than starting over.
            <p className="text-2xs text-text-tertiary">
              {t('tfa.notArrive')}
            </p>
          )}
        </>
      )}

      <CodeConfirmDialog
        open={reauthFor !== null}
        onOpenChange={(open) => { if (!open) setReauthFor(null) }}
        title={
          reauthFor === 'disable'
            ? t('tfa.dlgOff')
            : reauthFor === 'regenerate'
              ? t('tfa.dlgReplace')
              : t('tfa.dlgConfirm')
        }
        description={
          // the description names the user's ACTUAL factor. One
          // string for both methods is how an email-factor user was told to
          // open an authenticator they never set up.
          <>
            {reauthNeedsMail ? t('tfa.dlgEmailCode') : t('profile.enterAuthCode')}{' '}
            {reauthFor === 'regenerate'
              ? t('tfa.dlgRegen')
              : reauthFor === 'enrol'
                ? t('tfa.dlgEnrol')
                : t('profile.backupWorksToo')}
          </>
        }
        notice={reauthNotice || undefined}
        // Absent for a TOTP user: there is no mail to resend, and offering it
        // would promise something that never arrives.
        onResend={reauthNeedsMail ? () => sendReauthCode(true) : undefined}
        confirmLabel={reauthFor === 'disable' ? t('tfa.turnOff') : t('tfa.continue')}
        onConfirm={handleReauthConfirmed}
      />
    </section>
  )
}
