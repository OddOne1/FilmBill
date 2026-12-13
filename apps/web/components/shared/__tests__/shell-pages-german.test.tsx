import * as React from 'react'
import { describe, expect, it, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

vi.mock('@/lib/api', () => ({ api: { patch: vi.fn() }, setActiveLanguage: vi.fn(), setActiveCompanyId: vi.fn() }))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => '/',
  useSearchParams: () => new URLSearchParams(),
  useParams: () => ({}),
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import DashboardError from '@/app/(dashboard)/error'
import DashboardNotFound from '@/app/(dashboard)/not-found'
import { ToastProvider, useToast } from '../toast'

const german = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages}>
    {ui}
  </I18nProvider>
)

describe('the error and not-found pages in German', () => {
  it('says what went wrong and offers a retry', () => {
    render(german(<DashboardError error={Object.assign(new Error('x'), { digest: 'abc123' })} reset={vi.fn()} />))
    expect(screen.getByRole('heading', { name: 'Etwas ist schiefgelaufen' })).toBeInTheDocument()
    expect(screen.getByText(/Fehler-ID:/)).toHaveTextContent('Fehler-ID: abc123')
    expect(screen.getByRole('button', { name: 'Noch einmal versuchen' })).toBeInTheDocument()
  })

  it('says the page does not exist and links home', () => {
    render(german(<DashboardNotFound />))
    expect(screen.getByRole('heading', { name: 'Seite nicht gefunden' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Zurück zur Startseite' })).toHaveAttribute('href', '/')
  })
})

describe('a notification in German', () => {
  it('can be dismissed with a German label', async () => {
    function Fire() {
      const { toast } = useToast()
      React.useEffect(() => toast('Gespeichert', 'success'), []) // eslint-disable-line react-hooks/exhaustive-deps
      return null
    }
    render(
      german(
        <ToastProvider>
          <Fire />
        </ToastProvider>,
      ),
    )
    expect(await screen.findByRole('button', { name: 'Hinweis schließen' })).toBeInTheDocument()
  })
})
