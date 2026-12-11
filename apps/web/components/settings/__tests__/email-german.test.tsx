/**
 * (German copy of the M1 fixtures) M1 — Settings → Email & SMTP says which server mail uses, what was sent,
 * and why something was not.
 *
 * Every assertion waits for a value that only the fetched data can produce
 * (a host name, a reason, an address) rather than for the section's static
 * chrome: the 14-ci-web-flake lesson — a test that is ready before its data is
 * a test that passes on the race.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

vi.mock('@/lib/api', async () => {
  const actual = await vi.importActual<typeof import('@/lib/api')>('@/lib/api')
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() }, setActiveLanguage: vi.fn() }
})
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/admin',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

const ADMIN_EMAIL = 'root@yon.studio'
vi.mock('@/stores/auth-store', () => {
  const state = { user: { id: 'admin-1', email: 'root@yon.studio' } }
  return {
    useAuthStore: (selector?: (s: typeof state) => unknown) => (selector ? selector(state) : state),
  }
})

import { api } from '@/lib/api'
import { EmailSettingsSection } from '@/components/settings/email-settings-section'
import { NoResetByEmailNote, serverDefaultsQuestion } from '@/components/settings/mail-visibility'
import { translate, type Messages } from '@/lib/i18n'
import en from '@/lib/i18n/messages/en.json'
import type { MailConfigInEffect, MailLogEntry, MailLogPage, MailStatus } from '@/types'

const SETTINGS = {
  mail_provider: 'smtp',
  mail_from_address: 'office@yon.studio',
  mail_from_name: null,
  aws_mail_access_key_id: null,
  aws_mail_secret_access_key_set: false,
  aws_mail_region: null,
  smtp_host: 'smtp.office365.com',
  smtp_port: 587,
  smtp_user: 'office@yon.studio',
  smtp_password_set: true,
  smtp_use_tls: true,
  smtp_security: 'starttls',
  effective_smtp_security: 'starttls',
  effective_provider: 'smtp',
  effective_from_address: 'office@yon.studio',
  effective_smtp_host: 'smtp.office365.com',
  using_env_fallback: false,
}

const MIXED: MailConfigInEffect = {
  provider: 'smtp',
  transport: 'smtp smtp.office365.com:587 starttls',
  server_default: 'mailpit:1025',
  overrides_server_default: true,
  override_note: "These saved settings override the server's default (mailpit:1025).",
  fields: [
    { field: 'provider', label: 'Provider', value: 'smtp', origin: 'server_default' },
    { field: 'smtp_host', label: 'Host', value: 'smtp.office365.com', origin: 'saved' },
    { field: 'smtp_port', label: 'Port', value: '587', origin: 'saved' },
    { field: 'smtp_security', label: 'Security', value: 'STARTTLS', origin: 'saved' },
    { field: 'smtp_user', label: 'User name', value: 'office@yon.studio', origin: 'saved' },
    { field: 'smtp_password', label: 'Password', value: 'set', origin: 'saved' },
    { field: 'from_address', label: 'From address', value: 'office@yon.studio', origin: 'saved' },
    { field: 'from_name', label: 'From name', value: 'FilmBill', origin: 'server_default' },
  ],
}

const DEFAULTS: MailConfigInEffect = {
  provider: 'smtp',
  transport: 'smtp mailpit:1025 none',
  server_default: 'mailpit:1025',
  overrides_server_default: false,
  override_note: null,
  fields: [
    { field: 'provider', label: 'Provider', value: 'smtp', origin: 'server_default' },
    { field: 'smtp_host', label: 'Host', value: 'mailpit', origin: 'server_default' },
    { field: 'smtp_port', label: 'Port', value: '1025', origin: 'server_default' },
    { field: 'smtp_security', label: 'Security', value: 'no encryption', origin: 'server_default' },
    { field: 'smtp_user', label: 'User name', value: null, origin: 'server_default' },
    { field: 'smtp_password', label: 'Password', value: 'not set', origin: 'server_default' },
    { field: 'from_address', label: 'From address', value: 'noreply@filmbill.test', origin: 'server_default' },
    { field: 'from_name', label: 'From name', value: 'FilmBill', origin: 'server_default' },
  ],
}

function entry(over: Partial<MailLogEntry>): MailLogEntry {
  return {
    id: crypto.randomUUID(),
    created_at: '2026-12-03T09:00:00Z',
    updated_at: '2026-12-03T09:00:00Z',
    kind: 'login_code',
    to_address: 'member@example.com',
    from_address: null,
    subject: null,
    status: 'sent',
    transport: 'smtp smtp.office365.com:587 starttls',
    detail: '250 2.0.0 OK',
    attempts: 1,
    user_id: null,
    company_id: null,
    ...over,
  }
}

const NOT_SENT = entry({
  kind: 'reset_code',
  status: 'not_sent',
  transport: null,
  detail: 'no verified backup address for this account',
})

const STATUS_DOWN: MailStatus = {
  worker: { alive: false, workers: [], detail: 'No worker answered for the mail queue.', checked_at: '2026-12-03T10:00:00Z' },
  worker_last_seen_at: null,
  last_mail: NOT_SENT,
  last_failure: entry({ status: 'failed', kind: 'invite', detail: '535 5.7.3 Authentication unsuccessful' }),
  transport: 'smtp smtp.office365.com:587 starttls',
  effective_smtp_host: 'smtp.office365.com',
}

let effective: MailConfigInEffect
let log: MailLogEntry[]

beforeEach(() => {
  vi.clearAllMocks()
  effective = MIXED
  log = [NOT_SENT]
  vi.mocked(api.get).mockImplementation(async (url: string) => {
    if (url === '/email-settings') return SETTINGS
    if (url === '/email-settings/effective') return effective
    if (url === '/health/mail') return STATUS_DOWN
    if (url.startsWith('/mail-log')) {
      const page: MailLogPage = { items: log, total: log.length, limit: 50, offset: 0 }
      return page
    }
    throw new Error(`unexpected GET ${url}`)
  })
})

function renderSection() {
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <EmailSettingsSection />
    </SWRConfig>,
  )
}


import * as React from 'react'
import { I18nProvider } from '@/components/shared/i18n-provider'
import deMessages from '@/lib/i18n/messages/de.json'

function renderGerman() {
  return render(
    <I18nProvider locale="de" messages={deMessages as Messages} formality="sie">
      <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
        <EmailSettingsSection />
      </SWRConfig>
    </I18nProvider>,
  )
}

describe('Email settings in German', () => {
  it('names the origin of each field and the buttons in German', async () => {
    renderGerman()
    const box = await screen.findByTestId('mail-in-effect')
    await within(box).findByText('smtp.office365.com')
    expect(within(box).getAllByText('hier gespeichert').length).toBe(6)
    expect(within(box).getAllByText('Server-Standard').length).toBe(2)
    expect(within(box).getByRole('button', { name: 'Server-Standard verwenden' })).toBeEnabled()
    expect(screen.getByRole('heading', { name: 'E-Mail & SMTP' })).toBeInTheDocument()
    expect(screen.getByText('Verbindet zunächst unverschlüsselt und wechselt dann zu TLS. Meist Port 587. Passt für Microsoft 365, Gmail und die meisten gehosteten Relays.')).toBeInTheDocument()
  })

  it('asks before clearing, in German, naming the saved fields', async () => {
    const user = userEvent.setup()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderGerman()
    const box = await screen.findByTestId('mail-in-effect')
    await within(box).findByText('smtp.office365.com')
    await user.click(within(box).getByRole('button', { name: 'Server-Standard verwenden' }))
    expect(confirm).toHaveBeenCalledWith(
      expect.stringContaining('Die hier gespeicherten Mail-Einstellungen (Host, Port, Security, User name, Password, From address) löschen?'),
    )
  })

  it('shows the status of the mail worker and the reason for a mail not sent in German', async () => {
    renderGerman()
    const status = await screen.findByTestId('mail-status')
    await within(status).findByText(/läuft nicht\./)
    expect(within(status).getByText(/Anmeldecodes und Einladungen warten/)).toBeInTheDocument()
    expect(within(status).getByText(/Code zum Zurücksetzen des Passworts · Nicht gesendet/)).toBeInTheDocument()
    const recent = await screen.findByTestId('recent-mail')
    await within(recent).findByText('member@example.com')
    expect(within(recent).getByText('Nicht gesendet: no verified backup address for this account.')).toBeInTheDocument()
    expect(within(recent).getByRole('combobox', { name: 'Art' })).toBeInTheDocument()
    expect(within(recent).getByRole('columnheader', { name: 'Zeit' })).toBeInTheDocument()
  })

  it('says in German when a password reset by email cannot work', () => {
    render(
      <I18nProvider locale="de" messages={deMessages as Messages} formality="sie">
        <NoResetByEmailNote backupEmailState="missing" />
      </I18nProvider>,
    )
    expect(screen.getByTestId('no-reset-by-email')).toHaveTextContent('Das Zurücksetzen des Passworts per E-Mail ist für dieses Konto nicht möglich')
  })
})
