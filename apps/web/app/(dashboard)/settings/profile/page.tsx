'use client'

import * as React from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { User, Camera, LogOut } from 'lucide-react'
import { useAuthStore } from '@/stores/auth-store'
import { api } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Avatar } from '@/components/shared/avatar'
import { AvatarCropper } from '@/components/shared/avatar-cropper'
import { setTokens } from '@/lib/auth'
import { CodeInput, EMPTY_CODE } from '@/components/auth/code-input'
import { TwoFactorSettings } from '@/components/auth/two-factor-settings'
import { PasswordField } from '@/components/auth/password-field'
import { BackupEmailForm } from '@/components/auth/backup-email-form'
import { PasswordSubmitNote } from '@/components/auth/password-submit-note'
import { passwordSubmitBlock, usePasswordPolicy } from '@/lib/password-policy'
import { useT } from '@/components/shared/i18n-provider'
import { AppearanceSection } from '@/components/settings/appearance-section'
import { Mail } from 'lucide-react'
import type {
  LoginResponse,
  SetPasswordResponse,
  PasswordStrength,
  TwoFactorMethod,
} from '@/types'

export default function ProfilePage() {
  const t = useT()
  const { user, fetchUser, logout } = useAuthStore()

  const [firstName, setFirstName] = React.useState(user?.first_name ?? '')
  const [lastName, setLastName] = React.useState(user?.last_name ?? '')
  const [isSavingProfile, setIsSavingProfile] = React.useState(false)
  const [profileError, setProfileError] = React.useState('')
  const [profileSuccess, setProfileSuccess] = React.useState(false)

  const [newPassword, setNewPassword] = React.useState('')
  const [confirmPassword, setConfirmPassword] = React.useState('')
  const [passwordStrength, setPasswordStrength] =
    React.useState<PasswordStrength | null>(null)
  const passwordPolicy = usePasswordPolicy()
  const [isSavingPassword, setIsSavingPassword] = React.useState(false)
  const [passwordError, setPasswordError] = React.useState('')
  const [passwordSuccess, setPasswordSuccess] = React.useState(false)
  const [pwCodeDialogOpen, setPwCodeDialogOpen] = React.useState(false)
  const [pwCode, setPwCode] = React.useState<string[]>(EMPTY_CODE)
  const [codeError, setCodeError] = React.useState('')
  const [isVerifyingCode, setIsVerifyingCode] = React.useState(false)
  // a 2FA-enrolled user's emailed reset code does not, on its own,
  // produce a session (FreeFrame §193 gates it), so the password change has a second
  // step for them.
  //
  // the pending token this used to carry is gone. The second factor is
  // now presented to /auth/set-password, which this page can reach with the
  // session it already has, so nothing has to survive the hop. What replaces
  // it is this notice, because an email-primary user needs to be TOLD a code
  // has been sent — the automatic send that happens at login deliberately
  // does not happen on this path (FreeFrame §199: the primary credential here was a
  // magic code, so mailing the second factor to the same inbox would prove
  // nothing).
  const [pw2faNotice, setPw2faNotice] = React.useState('')
  const [pw2faMethod, setPw2faMethod] = React.useState<TwoFactorMethod | null>(null)
  const [pw2faDialogOpen, setPw2faDialogOpen] = React.useState(false)
  const [pw2faCode, setPw2faCode] = React.useState<string[]>(EMPTY_CODE)
  const [avatarFile, setAvatarFile] = React.useState<File | null>(null)
  const [cropperOpen, setCropperOpen] = React.useState(false)
  const [isSavingAvatar, setIsSavingAvatar] = React.useState(false)
  const [avatarError, setAvatarError] = React.useState('')
  const avatarInputRef = React.useRef<HTMLInputElement>(null)

  // Sync name fields when user loads
  React.useEffect(() => {
    if (user?.first_name !== undefined) setFirstName(user.first_name ?? '')
    if (user?.last_name) setLastName(user.last_name)
  }, [user?.first_name, user?.last_name])

  async function handleProfileSave(e: React.FormEvent) {
    e.preventDefault()
    setProfileError('')
    setProfileSuccess(false)
    if (!lastName.trim()) {
      setProfileError(t('setup.lastNameRequired'))
      return
    }
    setIsSavingProfile(true)
    try {
      await api.patch('/users/' + user?.id, {
        first_name: firstName.trim() || null,
        last_name: lastName.trim(),
      })
      await fetchUser()
      setProfileSuccess(true)
      setTimeout(() => setProfileSuccess(false), 3000)
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : t('profile.saveFailed')
      setProfileError(message)
    } finally {
      setIsSavingProfile(false)
    }
  }

  function handleAvatarFileSelected(e: React.ChangeEvent<HTMLInputElement>) {
  const f = e.target.files?.[0]
  e.target.value = ''
  if (!f) return
  setAvatarError('')
  setAvatarFile(f)
  setCropperOpen(true)
}

async function handleAvatarCropped(blob: Blob) {
  setIsSavingAvatar(true)
  setAvatarError('')
  try {
    // Uploaded straight through the API (matches the project-poster
    // upload pattern in project-settings-dialog.tsx) rather than a
    // presigned browser->S3 PUT -- see apps/api/routers/users.py::
    // upload_avatar for why: a direct presigned URL to AIStor's LAN-only
    // HTTP endpoint gets blocked as mixed content on this HTTPS page in
    // any browser without an override already set, which is what broke
    // this in Safari. One request now does the upload and persists
    // avatar_url server-side, instead of upload-URL + PUT + PATCH.
    const formData = new FormData()
    formData.append('file', blob, 'avatar.webp')
    await api.upload('/users/me/avatar', formData)
    await fetchUser()
    setCropperOpen(false)
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : t('profile.avatarFailed')
    setAvatarError(message)
  } finally {
    setIsSavingAvatar(false)
  }
}

  async function handlePasswordSave(e: React.FormEvent) {
    e.preventDefault()
    setPasswordError('')
    // the old `length < 8` check is gone, not relaxed. It was the only
    // password rule this app had and it was enforced in the browser only;
    // PasswordField now shows the real rules live, and the server enforces
    // them. Keeping a second, weaker copy here would just be a number that
    // disagrees with both.
    if (newPassword !== confirmPassword) {
      setPasswordError(t('auth.passwordMismatch'))
      return
    }
    setIsSavingPassword(true)
    try {
      await api.post('/auth/send-magic-code', { email: user?.email, purpose: 'password_reset' })
      setPwCodeDialogOpen(true)
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : t('profile.verifyFailed')
      setPasswordError(message)
    } finally {
      setIsSavingPassword(false)
    }
  }

  /** Sets the password and clears the form. Shared by both routes into it —
   *  straight through for a user without 2FA, and with the second factor for
   *  a user who has one.
   *
   *  `reauthCode` is the CHANGE-gate proof. Changing a password that
   *  already exists now needs the current second factor, for the same reason
   *  FreeFrame §192 gave for disabling 2FA: a stolen session must not be able to take
   *  the account.
   *
   *  That is also why the enrolled path no longer calls
   *  /auth/2fa/verify-login first. It used to spend the 2FA code converting
   *  a pending token into a session this page ALREADY HAD, and the code was
   *  consumed there — leaving nothing to present here. One code, spent once,
   *  by the endpoint that actually needs it. */
  async function finishPasswordChange(reauthCode?: string) {
    const res = await api.post<SetPasswordResponse>('/auth/set-password', {
      password: newPassword,
      ...(reauthCode ? { reauth_code: reauthCode } : {}),
    })
    // setting a password bumps token_version, which ends every
    // session this user holds INCLUDING this tab's. The pair the response
    // carries is the replacement; without adopting it, the next request from
    // this page would 401 and the user would be signed out by the act of
    // changing their own password. Guarded rather than unpacked blind — the
    // FreeFrame §196 rule about not storing `undefined` over working tokens.
    if (res?.access_token && res?.refresh_token) {
      setTokens(res.access_token, res.refresh_token)
    }
    setPwCodeDialogOpen(false)
    setPw2faDialogOpen(false)
    setPwCode(EMPTY_CODE)
    setPw2faCode(EMPTY_CODE)
    setPw2faNotice('')
    setNewPassword('')
    setConfirmPassword('')
    setPasswordSuccess(true)
    setTimeout(() => setPasswordSuccess(false), 3000)
  }

  async function handleConfirmPasswordCode(value?: string) {
    const entered = value ?? pwCode.join('')
    setCodeError('')
    if (entered.length < 6) {
      setCodeError(t('auth.codeIncomplete'))
      return
    }
    setIsVerifyingCode(true)
    try {
      // the same rule, on a surface it deliberately left alone: branch on
      // `requires_2fa`, never on whether a token happens to be present.
      // Unpacking this unguarded is what used to overwrite an enrolled
      // user's working session with `undefined` halfway through a password
      // change.
      //
      // `purpose` names the pool this code was minted into. Reset
      // codes no longer share the login pool, so verifying without it would
      // check a slot this code was never written to.
      const res = await api.post<LoginResponse>('/auth/verify-magic-code', {
        email: user?.email,
        code: entered,
        purpose: 'password_reset',
      })

      if (res.requires_2fa) {
        // Correct, not a failure: an enrolled user still has a second factor
        // to clear. The code goes to /auth/set-password, not to
        // /auth/2fa/verify-login — this page already holds a session, and
        // spending the code to mint a second one would leave nothing to
        // prove the change with.
        setPw2faMethod(res.method ?? null)
        setPwCode(EMPTY_CODE)
        setPw2faCode(EMPTY_CODE)
        setPwCodeDialogOpen(false)
        setPw2faDialogOpen(true)
        return
      }

      await finishPasswordChange()
    } catch (err: unknown) {
      const message = err instanceof Error ? err.message : t('bemail.codeBad')
      setCodeError(message)
    } finally {
      setIsVerifyingCode(false)
    }
  }

  /** Mail this user a one-time code, for the email-primary case.
   *
   *  FreeFrame §192's authenticated branch of /auth/2fa/send-email-fallback is what
   *  makes this possible without a pending token: it accepts a SESSION, which
   *  is exactly what this page has. Without it an email-primary user would
   *  reach a code box with no way to obtain a code — the automatic send only
   *  happens at login, and FreeFrame §199 deliberately suppresses even that one when
   *  the primary credential was itself an emailed code. */
  async function sendSecondFactorEmail() {
    setCodeError('')
    setIsVerifyingCode(true)
    try {
      await api.post('/auth/2fa/send-email-fallback', {})
      setPw2faNotice(t('profile.weSentCode', { email: user?.email ?? t('profile.signInAddress') }))
    } catch (err: unknown) {
      setCodeError(err instanceof Error ? err.message : t('profile.sendCodeFailed'))
    } finally {
      setIsVerifyingCode(false)
    }
  }

  async function handleConfirmSecondFactor(value?: string) {
    const entered = value ?? pw2faCode.join('')
    setCodeError('')
    if (entered.length < 6) {
      setCodeError(t('auth.codeIncomplete'))
      return
    }
    setIsVerifyingCode(true)
    try {
      await finishPasswordChange(entered)
    } catch (err: unknown) {
      setCodeError(err instanceof Error ? err.message : t('profile.invalidCode'))
      setPw2faCode(EMPTY_CODE)
    } finally {
      setIsVerifyingCode(false)
    }
  }

  // the same shared rule the other three password forms use.
  const passwordBlock = passwordSubmitBlock(
    {
      password: newPassword,
      confirmPassword,
      strength: passwordStrength,
      policy: passwordPolicy,
    },
    t,
  )

  return (
    <div className="p-6 space-y-8">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-accent-muted">
          <User className="h-5 w-5 text-accent" />
        </div>
        <div>
          <h1 className="text-lg font-semibold text-text-primary">{t('profile.title')}</h1>
          <p className="text-sm text-text-secondary">
            {t('profile.subtitle')}
          </p>
        </div>
      </div>

      {/* Side by side on a wide window, one under the other on a narrow one:
          the person's own details first, then how the app looks for them. */}
      <div className="grid items-start gap-10 xl:grid-cols-2">
      <div className="max-w-xl space-y-8">
      {/* Profile section */}
      <section className="space-y-4">
        <h2 className="text-sm font-semibold text-text-primary border-b border-border pb-2">
          {t('profile.title')}
        </h2>

        <div className="flex items-center gap-4">
          <button type="button" onClick={() => avatarInputRef.current?.click()} className="group relative inline-flex shrink-0 rounded-full">
          <Avatar src={user?.avatar_url} name={user?.name} colorSeed={user?.id} size="lg" />
          <span className="absolute inset-0 flex items-center justify-center rounded-full bg-black/40 opacity-0 transition-opacity group-hover:opacity-100">
          <Camera className="h-4 w-4 text-white" />
          </span>
          </button>
          <input ref={avatarInputRef} type="file" accept="image/*" className="hidden" onChange={handleAvatarFileSelected} />
          <div>
          <p className="text-sm font-medium text-text-primary">{user?.name ?? t('common.loading')}</p>
          <p className="text-xs text-text-tertiary">{user?.email ?? ''}</p>
          {avatarError && <p className="mt-1 text-xs text-status-error">{avatarError}</p>}
          </div>
          </div>
          <AvatarCropper file={avatarFile} open={cropperOpen} onOpenChange={setCropperOpen} onCropped={handleAvatarCropped} saving={isSavingAvatar} />

        <form onSubmit={handleProfileSave} className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div className="space-y-1.5">
              <label htmlFor="firstName" className="text-xs font-medium text-text-secondary">
                {t('setup.firstName')}
              </label>
              <Input
                id="firstName"
                value={firstName}
                onChange={(e) => setFirstName(e.target.value)}
                placeholder={t('setup.optional')}
              />
            </div>

            <div className="space-y-1.5">
              <label htmlFor="lastName" className="text-xs font-medium text-text-secondary">
                {t('setup.lastName')}
              </label>
              <Input
                id="lastName"
                value={lastName}
                onChange={(e) => setLastName(e.target.value)}
                placeholder={t('setup.required')}
              />
            </div>
          </div>

          <div className="space-y-1.5">
            <label htmlFor="email" className="text-xs font-medium text-text-secondary">
              {t('auth.methodEmail')}
            </label>
            <Input
              id="email"
              value={user?.email ?? ''}
              disabled
              className="opacity-60 cursor-not-allowed"
            />
            <p className="text-2xs text-text-tertiary">
              {t('profile.emailFixed')}
            </p>
          </div>

          {profileError && (
            <p className="text-xs text-status-error">{profileError}</p>
          )}
          {profileSuccess && (
            <p className="text-xs text-status-success">{t('profile.saved')}</p>
          )}

          <Button type="submit" variant="primary" size="sm" loading={isSavingProfile}>
            {t('profile.save')}
          </Button>
        </form>
      </section>

      {/* Password section */}
      <section className="space-y-4">
        <h2 className="text-sm font-semibold text-text-primary border-b border-border pb-2">
          {t('profile.changePassword')}
        </h2>

        <form onSubmit={handlePasswordSave} className="space-y-4">
          <PasswordField
            id="newPassword"
            label={t('profile.newPassword')}
            value={newPassword}
            onChange={(v) => { setNewPassword(v); setPasswordError('') }}
            userInputs={[
              user?.email ?? '',
              user?.name ?? '',
              user?.backup_email ?? '',
            ]}
            onStrengthChange={setPasswordStrength}
          />
          <div className="space-y-1.5">
            <label htmlFor="confirmPassword" className="text-xs font-medium text-text-secondary">{t('profile.confirmNew')}</label>
            <Input
              id="confirmPassword"
              type="password"
              value={confirmPassword}
              onChange={(e) => { setConfirmPassword(e.target.value); setPasswordError('') }}
              placeholder={t('profile.repeatNew')}
              // live, as soon as both fields differ, instead of only
              // after a submit the user could not reach.
              error={
                confirmPassword && newPassword !== confirmPassword
                  ? t('auth.passwordMismatch')
                  : undefined
              }
            />
          </div>
          {passwordError && <p className="text-xs text-status-error">{passwordError}</p>}
          {passwordSuccess && <p className="text-xs text-status-success">{t('profile.passwordChanged')}</p>}
          {/* FreeFrame §202 — a blocked submit always says why, and a score that is
              merely pending or unavailable never blocks. The server still
              decides: the blocklist and the "must not contain your own name"
              rule only exist there, so `passwordError` above renders a real
              refusal rather than a case this button prevents. */}
          <PasswordSubmitNote reason={passwordBlock} />

          {/* M1 — where the confirmation code goes. Before this, an account
              without a verified backup address pressed Save and waited for a
              code that the server had decided not to send. This is the
              person's own account, so naming its state reveals nothing. */}
          <p className="text-xs text-text-tertiary" data-testid="reset-code-destination">
            {t('profile.codeDestination')}
          </p>
          {user && (user.backup_email_state ?? 'missing') !== 'verified' && (
            <p className="text-xs text-status-warning">
              {t('profile.noBackup')}
            </p>
          )}

          <Button
            type="submit"
            variant="secondary"
            size="sm"
            loading={isSavingPassword}
            disabled={!!passwordBlock}
          >
            {t('profile.savePassword')}
          </Button>
        </form>
      </section>

      {/* FreeFrame §200 — where password resets are delivered. Placed between the
          password section and 2FA because that is the order it matters in:
          it is the recovery channel for the thing directly above, and the
          reason the thing directly below is a real second factor rather than
          a second use of the same mailbox. */}
      <section className="space-y-4">
        <h2 className="flex items-center gap-2 border-b border-border pb-2 text-sm font-semibold text-text-primary">
          <Mail className="h-4 w-4 text-text-tertiary" />
          {t('bemail.label')}
        </h2>
        <p className="text-xs leading-relaxed text-text-tertiary">
          {t('profile.resetText', { email: user?.email ?? t('profile.signInAddress') })}
        </p>
        {user && <BackupEmailForm user={user} onChanged={fetchUser} />}
      </section>

      <TwoFactorSettings />

      {/* Log out lives here now that the sidebar avatar is a plain link
          rather than a menu. Removing the popup should not remove the
          only way out. */}
      <section className="rounded-lg border border-border bg-bg-secondary p-5">
        <h2 className="text-sm font-semibold text-text-primary">{t('profile.session')}</h2>
        <p className="mt-1 text-xs text-text-tertiary">
          {t('profile.signedInAs', { email: user?.email ?? '' })}
        </p>
        <Button
          variant="secondary"
          size="sm"
          onClick={logout}
          className="mt-4 text-status-error hover:text-status-error"
        >
          <LogOut className="h-4 w-4" />
          {t('profile.logout')}
        </Button>
      </section>
      </div>

      <div className="max-w-xl">
        <AppearanceSection />
      </div>
      </div>

      <Dialog.Root open={pwCodeDialogOpen} onOpenChange={setPwCodeDialogOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-full max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary shadow-xl p-6">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('profile.confirmChange')}</Dialog.Title>
            <Dialog.Description className="mt-1.5 text-sm text-text-tertiary leading-relaxed">
              {t('profile.confirmChangeText', { email: user?.email ?? '' })}
            </Dialog.Description>
            <div className="mt-4 space-y-2">
              {/* The shared digit boxes, rather than a seventh
                  free-text code field. */}
              <CodeInput
                value={pwCode}
                onChange={(next) => { setPwCode(next); setCodeError('') }}
                onComplete={(code) => handleConfirmPasswordCode(code)}
                invalid={!!codeError}
                autoFocus
              />
              {codeError && <p className="text-xs text-status-error">{codeError}</p>}
            </div>
            <div className="flex items-center justify-end gap-2 mt-5">
              <Button variant="secondary" size="sm" onClick={() => setPwCodeDialogOpen(false)} disabled={isVerifyingCode}>{t('common.cancel')}</Button>
              <Button variant="primary" size="sm" onClick={() => handleConfirmPasswordCode()} loading={isVerifyingCode}>{t('common.confirm')}</Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>

      {/* Second factor, for an enrolled user finishing a password change. */}
      <Dialog.Root open={pw2faDialogOpen} onOpenChange={setPw2faDialogOpen}>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
          <Dialog.Content className="fixed left-1/2 top-1/2 z-50 w-full max-w-sm -translate-x-1/2 -translate-y-1/2 rounded-xl border border-border bg-bg-secondary shadow-xl p-6">
            <Dialog.Title className="text-sm font-semibold text-text-primary">{t('profile.oneMoreStep')}</Dialog.Title>
            <Dialog.Description className="mt-1.5 text-sm text-text-tertiary leading-relaxed">
              {pw2faNotice ||
                (pw2faMethod === 'email'
                  ? t('profile.sendYourself')
                  : t('profile.enterAuthCode'))}
              {' '}{t('profile.backupWorksToo')}
            </Dialog.Description>
            <div className="mt-4 space-y-2">
              <CodeInput
                value={pw2faCode}
                onChange={(next) => { setPw2faCode(next); setCodeError('') }}
                onComplete={(code) => handleConfirmSecondFactor(code)}
                invalid={!!codeError}
                autoFocus
              />
              {codeError && <p className="text-xs text-status-error">{codeError}</p>}
            </div>
            <div className="flex items-center justify-end gap-2 mt-5">
              {/* Offered to everyone, not only email-primary users: FreeFrame §191's
                  emailed fallback exists precisely for the TOTP user whose
                  authenticator is not to hand, and hiding it behind the
                  method would withhold it in the one situation it is for. */}
              <Button
                variant="ghost"
                size="sm"
                onClick={sendSecondFactorEmail}
                disabled={isVerifyingCode}
                className="mr-auto"
              >
                {t('profile.emailMeCode')}
              </Button>
              <Button variant="secondary" size="sm" onClick={() => setPw2faDialogOpen(false)} disabled={isVerifyingCode}>{t('common.cancel')}</Button>
              <Button variant="primary" size="sm" onClick={() => handleConfirmSecondFactor()} loading={isVerifyingCode}>{t('common.confirm')}</Button>
            </div>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  )
}
