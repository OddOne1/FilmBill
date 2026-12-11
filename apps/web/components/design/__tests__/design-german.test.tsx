/** The Design screens (themes, layout editor) in German, over the API's real catalogue answers. */
import * as React from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { clone, fixtures, makeStub, savedLayout, SERVER_HTML } from './api-stub'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown> }))
vi.mock('@/lib/api', () => ({
  api: new Proxy({}, { get: (_t, key: string) => (...args: unknown[]) => holder.api[key](...args) }),
  setActiveLanguage: vi.fn(),
  setActiveCompanyId: vi.fn(),
}))
vi.mock('next/navigation', () => ({
  usePathname: () => '/settings/design',
  useParams: () => ({}),
  useRouter: () => ({ replace: vi.fn(), push: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { ThemesTab } from '../themes-tab'
import { LayoutEditor } from '../layout-editor'

let stub: ReturnType<typeof makeStub>
beforeEach(() => {
  stub = makeStub()
  holder.api = stub.api as never
})

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)
const WAIT = { timeout: 3000 }

async function ready() {
  await waitFor(
    () => expect((screen.getByTitle('Vorschau der Disposition') as HTMLIFrameElement).getAttribute('srcdoc')).toBe(SERVER_HTML),
    WAIT,
  )
}

describe('Themes in German', () => {
  it('names the colours, text styles, fonts and buttons in German, and keeps the API values', async () => {
    render(german(<ThemesTab catalog={clone(fixtures.catalog) as never} canEdit />))
    await ready()
    // Palette names come from the API in English; the screen says them in German.
    expect(screen.getByLabelText('Akzent')).toBeInTheDocument()
    expect(screen.getByLabelText('Kopf-Hintergrund')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Farben' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Textstile' })).toBeInTheDocument()
    expect(screen.getByLabelText('H1: Größe')).toBeInTheDocument()
    expect(screen.getByLabelText('Beschriftung: Schrift')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Theme speichern' })).toBeDisabled()
    expect(screen.getByText('Nichts zu speichern')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Als Standard festlegen|Duplizieren/ })).toBeInTheDocument()

    // An edit still reaches the preview as the same data, whatever the language.
    fireEvent.change(screen.getByLabelText('Akzent'), { target: { value: '#E11D48' } })
    await waitFor(() => {
      const last = stub.calls.previews[stub.calls.previews.length - 1]
      expect(last.theme.palette.accent).toBe('#E11D48')
    }, WAIT)
    expect(await screen.findByText('Ungespeicherte Änderungen')).toBeInTheDocument()
  })

  it('says in German why a theme cannot be changed', async () => {
    render(german(<ThemesTab catalog={clone(fixtures.catalog) as never} canEdit={false} />))
    await ready()
    expect(screen.getByText(/Sie können dieses Theme ansehen, aber nicht ändern/)).toBeInTheDocument()
  })
})

describe('The layout editor in German', () => {
  it('names the palette blocks, the page settings and the move buttons in German', async () => {
    render(
      german(
        <LayoutEditor saved={savedLayout()} catalog={clone(fixtures.catalog) as never} themes={[]} canEdit onSaved={vi.fn()} />,
      ),
    )
    await ready()
    const palette = screen.getByRole('complementary', { name: 'Blöcke' })
    expect(within(palette).getByText('Kopfbereich')).toBeInTheDocument()
    expect(within(palette).getByText('Container (fließend)')).toBeInTheDocument()
    expect(within(palette).getByText('Container (frei)')).toBeInTheDocument()
    // The page settings show while no block is selected.
    const page = await screen.findByTestId('page-settings')
    expect(within(page).getByText('Hochformat')).toBeInTheDocument()
    expect(within(page).getByLabelText('Rand oben')).toBeInTheDocument()
    expect(screen.getByText('Alle Änderungen gespeichert')).toBeInTheDocument()

    // Selecting a block shows its settings, and a blocked move says why in German.
    const first = document.querySelector('[data-testid="canvas-block"]') as HTMLElement
    fireEvent.click(first)
    const settings = await screen.findByTestId('block-settings')
    expect(within(settings).getByRole('button', { name: 'Nach oben' })).toBeDisabled()
    expect(within(settings).getByRole('button', { name: 'Nach oben' }).getAttribute('title')).toBe('Dieser Block steht bereits ganz oben.')
    expect(within(settings).getByText('Fahren Sie über eine ausgegraute Schaltfläche, um zu sehen, warum sie hier nichts tut.')).toBeInTheDocument()
  })

  it('uses du in the hint when the person asked for it', async () => {
    render(
      german(
        <LayoutEditor saved={savedLayout()} catalog={clone(fixtures.catalog) as never} themes={[]} canEdit onSaved={vi.fn()} />,
        'du',
      ),
    )
    await ready()
    fireEvent.click(document.querySelector('[data-testid="canvas-block"]') as HTMLElement)
    const settings = await screen.findByTestId('block-settings')
    expect(within(settings).getByText('Fahr über eine ausgegraute Schaltfläche, um zu sehen, warum sie hier nichts tut.')).toBeInTheDocument()
  })
})
