'use client'

import { useState } from 'react'
import { useRouter } from 'next/navigation'
import { api, ApiError } from '@/lib/api'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useT, type TranslateFn } from '@/components/shared/i18n-provider'

interface FormState {
  email: string
  firstName: string
  lastName: string
  password: string
  confirmPassword: string
}

interface FormErrors {
  email?: string
  firstName?: string
  lastName?: string
  password?: string
  confirmPassword?: string
  general?: string
}

function validate(form: FormState, t: TranslateFn): FormErrors {
  const errors: FormErrors = {}
  if (!form.email) {
    errors.email = t('auth.emailRequired')
  } else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email)) {
    errors.email = t('auth.emailInvalid')
  }
  // Only last name is required, matching User.last_name's NOT NULL and
  // first_name's nullable -- the same split the profile form already uses.
  if (!form.lastName.trim()) {
    errors.lastName = t('setup.lastNameRequired')
  }
  if (!form.password) {
    errors.password = t('auth.passwordRequired')
  } else if (form.password.length < 8) {
    errors.password = t('setup.passwordShort')
  }
  if (!form.confirmPassword) {
    errors.confirmPassword = t('setup.confirmRequired')
  } else if (form.password !== form.confirmPassword) {
    errors.confirmPassword = t('auth.passwordMismatch')
  }
  return errors
}

export function SetupWizard() {
  const t = useT()
  const router = useRouter()
  const [form, setForm] = useState<FormState>({
    email: '',
    firstName: '',
    lastName: '',
    password: '',
    confirmPassword: '',
  })
  const [errors, setErrors] = useState<FormErrors>({})
  const [loading, setLoading] = useState(false)
  const [success, setSuccess] = useState(false)

  function handleChange(field: keyof FormState) {
    return (e: React.ChangeEvent<HTMLInputElement>) => {
      setForm((prev) => ({ ...prev, [field]: e.target.value }))
      // Clear field error on change
      if (errors[field]) {
        setErrors((prev) => ({ ...prev, [field]: undefined }))
      }
    }
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    const validation = validate(form, t)
    if (Object.keys(validation).length > 0) {
      setErrors(validation)
      return
    }

    setLoading(true)
    setErrors({})
    try {
      await api.post('/setup/create-superadmin', {
        email: form.email,
        first_name: form.firstName.trim() || null,
        last_name: form.lastName.trim(),
        password: form.password,
      })
      setSuccess(true)
      setTimeout(() => {
        router.push('/login')
      }, 1800)
    } catch (err) {
      if (err instanceof ApiError) {
        setErrors({ general: err.detail })
      } else {
        setErrors({ general: t('auth.genericError') })
      }
    } finally {
      setLoading(false)
    }
  }

  if (success) {
    return (
      <div className="text-center py-8 animate-fade-in">
        <div className="mb-4 mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-status-success/15">
          <svg className="h-6 w-6 text-status-success" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
          </svg>
        </div>
        <h2 className="text-lg font-semibold text-text-primary mb-1">{t('setup.created')}</h2>
        <p className="text-sm text-text-secondary">{t('setup.redirecting')}</p>
      </div>
    )
  }

  return (
    <div>
      <div className="mb-8">
        <h1 className="text-xl font-semibold text-text-primary mb-1">{t('setup.welcome')}</h1>
        <p className="text-sm text-text-secondary">
          {t('setup.intro')}
        </p>
      </div>

      <form onSubmit={handleSubmit} className="flex flex-col gap-4">
        {errors.general && (
          <div className="rounded-md border border-status-error/30 bg-status-error/10 px-3 py-2.5 text-sm text-status-error">
            {errors.general}
          </div>
        )}

        <div className="grid grid-cols-2 gap-4">
          <Input
            label={t('setup.firstName')}
            type="text"
            placeholder={t('setup.optional')}
            autoComplete="given-name"
            value={form.firstName}
            onChange={handleChange('firstName')}
            error={errors.firstName}
          />
          <Input
            label={t('setup.lastName')}
            type="text"
            placeholder={t('setup.required')}
            autoComplete="family-name"
            value={form.lastName}
            onChange={handleChange('lastName')}
            error={errors.lastName}
          />
        </div>

        <Input
          label={t('auth.emailLabel')}
          type="email"
          placeholder={t('auth.emailPlaceholder')}
          autoComplete="email"
          value={form.email}
          onChange={handleChange('email')}
          error={errors.email}
        />

        <Input
          label={t('auth.passwordLabel')}
          type="password"
          placeholder={t('setup.passwordHint')}
          autoComplete="new-password"
          value={form.password}
          onChange={handleChange('password')}
          error={errors.password}
        />

        <Input
          label={t('auth.confirmPassword')}
          type="password"
          placeholder={t('auth.repeatPassword')}
          autoComplete="new-password"
          value={form.confirmPassword}
          onChange={handleChange('confirmPassword')}
          error={errors.confirmPassword}
        />

        <Button
          type="submit"
          size="lg"
          loading={loading}
          className="mt-2 w-full"
        >
          {t('setup.create')}
        </Button>
      </form>
    </div>
  )
}
