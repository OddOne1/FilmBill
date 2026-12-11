'use client'

import { useState, useEffect } from 'react'
import { useRouter } from 'next/navigation'
import { api, ApiError } from '@/lib/api'
import { setTokens } from '@/lib/auth'
import { useAuthStore } from '@/stores/auth-store'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { PasswordField } from '@/components/auth/password-field'
import { PasswordSubmitNote } from '@/components/auth/password-submit-note'
import { passwordSubmitBlock, usePasswordPolicy } from '@/lib/password-policy'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'
import type { AuthTokens, PasswordStrength } from '@/types'

/**
 * What GET /auth/invite/{token} actually returns.
 *
 * `org_name` is newly populated; it was declared on the backend's
 * response model and never filled, so this card rendered an empty line
 * where the instance name belongs.
 *
 * `inviter_name` and `role` were never on that endpoint AT ALL — not
 * declared, not returned — and they cannot be: `users` has no `invited_by`
 * column and the invite carries no role (roles are per-project in this app,
 * and /users/invite does not take one). They are typed optional here so the
 * card can omit the line rather than render "Invited by  as ". Adding them
 * for real needs a schema change and is deliberately out of FreeFrame §199's scope.
 */
interface InviteDetails {
  email: string
  org_name: string | null
  inviter_name?: string | null
}

interface InviteAcceptProps {
  token: string
}

interface FormErrors {
  name?: string
  password?: string
  confirmPassword?: string
  general?: string
}

function validate(
  name: string,
  password: string,
  confirmPassword: string,
  t: TranslateFn,
): FormErrors {
  const errors: FormErrors = {}
  if (!name.trim()) errors.name = t('invite.nameRequired')
  // the `length < 8` rule is gone. It was a browser-only check that
  // the server never shared, and /auth/accept-invite now runs the real
  // policy: twelve characters, all four character classes, not in the
  // common-password blocklist, not containing the invitee's own name or
  // address, and a strength score. PasswordField shows all of that live and
  // gates the submit button; whatever gets past it comes back as a server
  // error, which is rendered in `errors.general`.
  if (!password) errors.password = t('auth.passwordRequired')
  if (password !== confirmPassword) errors.confirmPassword = t('auth.passwordMismatch')
  return errors
}

export function InviteAccept({ token }: InviteAcceptProps) {
  const t = useT()
  const router = useRouter()
  const [invite, setInvite] = useState<InviteDetails | null>(null)
  const [inviteError, setInviteError] = useState<string | null>(null)
  const [inviteLoading, setInviteLoading] = useState(true)

  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [errors, setErrors] = useState<FormErrors>({})
  const [strength, setStrength] = useState<PasswordStrength | null>(null)
  const [submitting, setSubmitting] = useState(false)
  const policy = usePasswordPolicy()

  // one shared rule, and it always produces a sentence when it blocks.
  // The old condition was `!strength?.meetsPolicy || !confirmPassword`, which
  // was silently permanently true on this page: `strength` stayed null because
  // the dictionary loader threw, and nothing on screen said so.
  const submitBlock = passwordSubmitBlock(
    {
      password,
      confirmPassword,
      strength,
      policy,
    },
    t,
  )

  useEffect(() => {
    async function fetchInvite() {
      try {
        const data = await api.get<InviteDetails>(`/auth/invite/${token}`)
        setInvite(data)
      } catch (err) {
        if (err instanceof ApiError) {
          setInviteError(err.status === 404 ? t('invite.invalidLink') : err.detail)
        } else {
          setInviteError(t('invite.loadFailed'))
        }
      } finally {
        setInviteLoading(false)
      }
    }
    fetchInvite()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    const validation = validate(name, password, confirmPassword, t)
    if (Object.keys(validation).length > 0) {
      setErrors(validation)
      return
    }

    setSubmitting(true)
    setErrors({})
    try {
      const res = await api.post<AuthTokens>('/auth/accept-invite', {
        token,
        name,
        password,
      })
      setTokens(res.access_token, res.refresh_token)
      await useAuthStore.getState().fetchUser()
      router.replace('/')
    } catch (err) {
      if (err instanceof ApiError) {
        setErrors({ general: err.detail })
      } else {
        setErrors({ general: t('auth.genericError') })
      }
    } finally {
      setSubmitting(false)
    }
  }

  if (inviteLoading) {
    return (
      <div className="flex items-center justify-center py-12">
        <div className="h-5 w-5 animate-spin rounded-full border-2 border-border border-t-accent" />
      </div>
    )
  }

  if (inviteError) {
    return (
      <div className="text-center py-8">
        <div className="mb-4 mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-status-error/15">
          <svg className="h-6 w-6 text-status-error" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
          </svg>
        </div>
        <h2 className="text-lg font-semibold text-text-primary mb-2">{t('invite.invalidTitle')}</h2>
        <p className="text-sm text-text-secondary">{inviteError}</p>
      </div>
    )
  }

  return (
    <div className="animate-fade-in">
      {/* Invite card */}
      {invite && (
        <div className="mb-8 rounded-lg border border-border bg-bg-secondary p-4">
          <p className="text-xs text-text-tertiary uppercase tracking-wider mb-2">{t('invite.invitedTo')}</p>
          <p className="text-base font-semibold text-text-primary mb-1">
            {invite.org_name || 'FilmBill'}
          </p>
          {invite.inviter_name && (
            <p className="text-sm text-text-secondary">
              {t('invite.invitedBy')} <span className="text-text-primary">{invite.inviter_name}</span>
            </p>
          )}
          <p className="text-sm text-text-tertiary mt-1">{invite.email}</p>
        </div>
      )}

      <div className="mb-6">
        <h1 className="text-xl font-semibold text-text-primary mb-1">{t('invite.title')}</h1>
        <p className="text-sm text-text-secondary">{t('invite.text')}</p>
      </div>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        {errors.general && (
          <div className="rounded-md border border-status-error/30 bg-status-error/10 px-3 py-2.5 text-sm text-status-error">
            {errors.general}
          </div>
        )}

        <Input
          label={t('invite.fullName')}
          type="text"
          placeholder={t('invite.namePlaceholder')}
          autoComplete="name"
          value={name}
          onChange={(e) => { setName(e.target.value); setErrors((p) => ({ ...p, name: undefined })) }}
          error={errors.name}
        />

        <PasswordField
          label={t('auth.passwordLabel')}
          value={password}
          onChange={(v) => { setPassword(v); setErrors((p) => ({ ...p, password: undefined })) }}
          // Both are things the server will reject the password for
          // containing, and both are known here before any session exists.
          userInputs={[name, invite?.email ?? '', invite?.org_name ?? '']}
          onStrengthChange={setStrength}
          error={errors.password}
        />

        <Input
          label={t('auth.confirmPassword')}
          type="password"
          placeholder={t('auth.repeatPassword')}
          autoComplete="new-password"
          value={confirmPassword}
          onChange={(e) => { setConfirmPassword(e.target.value); setErrors((p) => ({ ...p, confirmPassword: undefined })) }}
          // live, as soon as both fields have something and differ,
          // rather than only after a submit that used to be unreachable.
          error={
            errors.confirmPassword ??
            (confirmPassword && password !== confirmPassword
              ? t('auth.passwordMismatch')
              : undefined)
          }
        />

        <PasswordSubmitNote reason={submitBlock} />

        <Button
          type="submit"
          size="lg"
          loading={submitting}
          className="mt-2 w-full"
          disabled={!!submitBlock}
        >
          {t('invite.join')}
        </Button>
      </form>
    </div>
  )
}
