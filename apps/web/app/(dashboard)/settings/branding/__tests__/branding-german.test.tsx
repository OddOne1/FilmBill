/** Settings → Branding in German. */
import * as React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, fireEvent } from '@testing-library/react'
import { SWRConfig } from 'swr'

const get = vi.fn()
vi.mock('@/lib/api', () => ({
  api: { get: (path: string) => get(path), patch: vi.fn(), upload: vi.fn(), post: vi.fn(), delete: vi.fn() },
  setActiveLanguage: vi.fn(),
  setActiveCompanyId: vi.fn(),
}))
vi.mock('@/stores/auth-store', () => ({
  useAuthStore: () => ({ user: { email: 'admin@example.com' }, isSuperAdmin: true }),
}))
vi.mock('@/stores/theme-store', () => ({ useThemeStore: () => ({ resolvedTheme: 'light' }) }))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  usePathname: () => '/settings/branding',
  useParams: () => ({}),
  useSearchParams: () => new URLSearchParams(),
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { BrandingSection as BrandingPage } from '@/components/settings/branding-section'

beforeEach(() => {
  vi.clearAllMocks()
  get.mockImplementation(async () => ({
    org_name: 'Acme Film',
    logo_dark_url: null,
    logo_light_url: null,
    logo_login_url: null,
    favicon_url: null,
    theme_colors: null,
  }))
})

describe('Branding in German', () => {
  it('names the sections, hints and colour fields in German and warns about unsaved changes in German', async () => {
    render(
      <I18nProvider locale="de" messages={de as Messages} formality="sie">
        <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
          <BrandingPage />
        </SWRConfig>
      </I18nProvider>,
    )
    const name = (await screen.findByPlaceholderText('z. B. Muster Film GmbH')) as HTMLInputElement
    await waitFor(() => expect(name.value).toBe('Acme Film'))

    expect(screen.getByText('Name des Arbeitsbereichs')).toBeInTheDocument()
    expect(screen.getByText('Logo der Anmeldeseite', { selector: 'h2' })).toBeInTheDocument()
    expect(screen.getAllByText('Kein Logo').length).toBe(4)
    expect(screen.getAllByText('PNG, JPG, SVG oder WebP · max. 2 MB').length).toBe(3)
    expect(screen.getByText('Nur PNG · max. 2 MB')).toBeInTheDocument()
    expect(screen.getAllByText('Hintergrund (sekundär)').length).toBe(2)
    // The preview sentence keeps the bold word inside the German sentence.
    const showing = screen.getByText(/Gerade wird das Logo für den Modus/)
    expect(showing.textContent).toContain('Gerade wird das Logo für den Modus hell angezeigt.')
    expect(showing.querySelector('strong')?.textContent).toBe('hell')

    // A change brings up the bar in German, and the reset button for a custom name.
    fireEvent.change(name, { target: { value: 'Acme Studio' } })
    expect(await screen.findByText('Ungespeicherte Änderungen')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Verwerfen' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Änderungen speichern' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Name und Farben zurücksetzen/ })).toBeInTheDocument()
    expect(screen.getByText(/Enthält ungespeicherte Änderungen\./)).toBeInTheDocument()
  })
})
