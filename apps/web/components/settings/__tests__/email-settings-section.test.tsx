/**
 * M1 — Settings → Email & SMTP says which server mail uses, what was sent,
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
  return { ...actual, api: { get: vi.fn(), post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }
})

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

describe('In effect right now', () => {
  it('shows every field with where it came from, and says the default is overridden', async () => {
    renderSection()
    const box = await screen.findByTestId('mail-in-effect')
    await within(box).findByText('smtp.office365.com')

    const rows = within(box).getAllByText(/^(saved here|server default)$/).map((n) => n.textContent)
    expect(rows).toEqual([
      'server default',
      'saved here',
      'saved here',
      'saved here',
      'saved here',
      'saved here',
      'saved here',
      'server default',
    ])
    expect(within(box).getByText("These saved settings override the server's default (mailpit:1025).")).toBeInTheDocument()
    // The password is "set", never a value.
    expect(within(box).getByText('set')).toBeInTheDocument()
  })

  it('Use server defaults asks first, naming what it clears, then shows every field as server default', async () => {
    const user = userEvent.setup()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true)
    vi.mocked(api.post).mockImplementation(async (url: string) => {
      if (url === '/email-settings/use-server-defaults') {
        effective = DEFAULTS
        return DEFAULTS
      }
      throw new Error(`unexpected POST ${url}`)
    })
    renderSection()
    const box = await screen.findByTestId('mail-in-effect')
    await within(box).findByText('smtp.office365.com')

    await user.click(within(box).getByRole('button', { name: 'Use server defaults' }))

    expect(confirm).toHaveBeenCalledWith(
      "Clear the mail settings saved here (Host, Port, Security, User name, Password, From address)?\n\n" +
        "Mail will then go through the server's own settings (mailpit:1025). This is recorded in the activity log.",
    )
    expect(api.post).toHaveBeenCalledWith('/email-settings/use-server-defaults', {})
    await within(box).findByText('mailpit')
    expect(within(box).queryByText('saved here')).toBeNull()
    expect(within(box).queryByText(/override the server's default/)).toBeNull()
  })

  it('does nothing when the confirmation is declined', async () => {
    const user = userEvent.setup()
    vi.spyOn(window, 'confirm').mockReturnValue(false)
    renderSection()
    const box = await screen.findByTestId('mail-in-effect')
    await within(box).findByText('smtp.office365.com')
    await user.click(within(box).getByRole('button', { name: 'Use server defaults' }))
    expect(api.post).not.toHaveBeenCalled()
  })

  it('says why Use server defaults is disabled when nothing is saved', async () => {
    effective = DEFAULTS
    renderSection()
    const box = await screen.findByTestId('mail-in-effect')
    await within(box).findByText('mailpit')
    expect(within(box).getByRole('button', { name: 'Use server defaults' })).toBeDisabled()
    expect(
      within(box).getByText("Nothing is saved here, so the server's defaults are already in effect."),
    ).toBeInTheDocument()
  })

  it('the confirmation names only saved fields', () => {
    const t = (key: Parameters<typeof translate>[2], params?: Parameters<typeof translate>[3]) =>
      translate('en', en as Messages, key, params, 'sie')
    expect(serverDefaultsQuestion(MIXED, t)).toContain('(Host, Port, Security, User name, Password, From address)')
  })
})

describe('Send test', () => {
  it("goes to the signed-in admin by default and shows the server's answer word for word", async () => {
    const user = userEvent.setup()
    const DETAIL =
      'Accepted by smtp.office365.com:587 (STARTTLS) as office@yon.studio for root@yon.studio. ' +
      "The mail server's reply: 250 2.0.0 OK <x@y>. Accepted means the server took the message; " +
      'it does not show that it arrived. See Recent mail below.'
    vi.mocked(api.post).mockResolvedValue({ success: true, detail: DETAIL })
    renderSection()

    const to = await screen.findByLabelText('Send the test to')
    await waitFor(() => expect(to).toHaveValue(ADMIN_EMAIL))
    await user.click(screen.getByRole('button', { name: /send test/i }))

    expect(api.post).toHaveBeenCalledWith('/email-settings/test', { to_email: ADMIN_EMAIL })
    expect(await screen.findByTestId('test-result')).toHaveTextContent(DETAIL)
  })

  it("shows the provider's error when the server refuses", async () => {
    const user = userEvent.setup()
    vi.mocked(api.post).mockResolvedValue({
      success: false,
      detail: 'smtp.office365.com:587 (STARTTLS) did not accept the test email: (535, b"5.7.3 Authentication unsuccessful")',
    })
    renderSection()
    const to = await screen.findByLabelText('Send the test to')
    await waitFor(() => expect(to).toHaveValue(ADMIN_EMAIL))
    await user.click(screen.getByRole('button', { name: /send test/i }))
    expect(await screen.findByTestId('test-result')).toHaveTextContent('5.7.3 Authentication unsuccessful')
  })

  it('says why Send test is disabled when the address box is empty', async () => {
    const user = userEvent.setup()
    renderSection()
    const to = await screen.findByLabelText('Send the test to')
    await waitFor(() => expect(to).toHaveValue(ADMIN_EMAIL))
    await user.clear(to)
    expect(screen.getByRole('button', { name: /send test/i })).toBeDisabled()
    expect(screen.getByText('Enter an address to send the test to.')).toBeInTheDocument()
  })
})

describe('Recent mail', () => {
  it('gives a mail that was not sent its reason in plain words', async () => {
    renderSection()
    const recent = await screen.findByTestId('recent-mail')
    expect(await within(recent).findByText('Not sent: no verified backup address for this account.')).toBeInTheDocument()
    expect(within(recent).getByRole('cell', { name: 'Password reset code' })).toBeInTheDocument()
  })

  it('filters by status through the API', async () => {
    const user = userEvent.setup()
    renderSection()
    const recent = await screen.findByTestId('recent-mail')
    await within(recent).findByText(/^Not sent:/)
    await user.selectOptions(within(recent).getByLabelText('Status'), 'failed')
    await waitFor(() =>
      expect(vi.mocked(api.get).mock.calls.map((c) => c[0])).toContain('/mail-log?status=failed&limit=50'),
    )
  })

  it('says "No mail yet." when the log is empty', async () => {
    log = []
    renderSection()
    const recent = await screen.findByTestId('recent-mail')
    expect(await within(recent).findByText('No mail yet.')).toBeInTheDocument()
  })
})

describe('Mail status', () => {
  it('shows a worker that is down as down, and the last failure', async () => {
    renderSection()
    const status = await screen.findByTestId('mail-status')
    expect(await within(status).findByText(/not running\. No worker answered for the mail queue\./)).toBeInTheDocument()
    expect(within(status).getByText(/535 5\.7\.3 Authentication unsuccessful/)).toBeInTheDocument()
    expect(within(status).getByText('smtp.office365.com')).toBeInTheDocument()
  })
})

describe('Admin → Users', () => {
  it('says when reset by email is impossible for an account', () => {
    const { rerender } = render(<NoResetByEmailNote backupEmailState="missing" />)
    expect(screen.getByTestId('no-reset-by-email')).toHaveTextContent(
      'Password reset by email is not possible for this account (no verified backup address).',
    )
    rerender(<NoResetByEmailNote backupEmailState="pending" />)
    expect(screen.getByTestId('no-reset-by-email')).toBeInTheDocument()
    rerender(<NoResetByEmailNote backupEmailState="verified" />)
    expect(screen.queryByTestId('no-reset-by-email')).toBeNull()
  })
})
