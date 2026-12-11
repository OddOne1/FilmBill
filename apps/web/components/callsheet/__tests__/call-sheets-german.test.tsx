/**
 * The call sheet list, the new-sheet window and the editor's own controls in
 * German, through the real provider and catalogue, with the recorded API
 * answers of `callsheet-stub.ts`. (The layout designer inside the editor and
 * the sheet's PDF are not part of this: the PDF follows the sheet's own
 * language.)
 */
import * as React from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useCompanyStore } from '@/stores/company-store'
import { makeStub, PROJECT_ID, SHEET_ID } from './callsheet-stub'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown> }))
vi.mock('@/lib/api', () => ({
  api: new Proxy({}, { get: (_target, key: string) => (...args: unknown[]) => holder.api[key](...args) }),
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn() }),
  useParams: () => ({ id: PROJECT_ID }),
  usePathname: () => `/projects/${PROJECT_ID}`,
  useSearchParams: () => new URLSearchParams(),
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { CallSheetsList } from '../call-sheets-list'
import { CallSheetEditor } from '../call-sheet-editor'

const german = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages} formality="sie">
    {ui}
  </I18nProvider>
)
const WAIT = { timeout: 4000 }
const EDIT = ['projects.view', 'callsheets.view', 'callsheets.edit', 'design.view']

beforeEach(() => {
  useCompanyStore.setState({
    companies: [
      { id: 'c1', legal_name: 'YON Studio OG', trading_name: null, display_name: 'YON Studio OG', default_currency: 'EUR', role: 'producer', permissions: EDIT, expires_at: null },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
    can: (key: string) => EDIT.includes(key),
  } as never)
  holder.api = makeStub().api as never
})

describe('call sheets in German', () => {
  it('the list and the new-sheet window', async () => {
    render(german(<CallSheetsList projectId={PROJECT_ID} canEdit />))
    const row = await screen.findByTestId('call-sheet-row', {}, WAIT)
    expect(screen.getByRole('heading', { name: 'Tagesdispositionen' })).toBeInTheDocument()
    expect(row.textContent).toContain('Fassung 1')
    expect(screen.getByRole('columnheader', { name: 'Letzte Freigabe' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Neue Tagesdisposition' }))
    const make = await screen.findByRole('button', { name: 'Disposition erstellen' }, WAIT)
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText('Alle Arbeitstage des Abschnitts')).toBeInTheDocument()
    expect(within(dialog).getByRole('option', { name: 'Standard-Disposition' })).toBeInTheDocument()
    expect(within(dialog).getByRole('option', { name: 'Deutsch' })).toBeInTheDocument()
    await waitFor(() => expect((make as HTMLButtonElement).disabled).toBe(false), WAIT)
  })

  it('the editor names the release, the revisions and its warnings in German', async () => {
    render(german(<CallSheetEditor sheetId={SHEET_ID} />))
    expect(await screen.findByTestId('draft-status', {}, WAIT)).toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('warnings-panel')).toBeTruthy(), WAIT)
    expect(screen.getByRole('region', { name: 'Warnungen' })).toBeInTheDocument()
    expect(screen.getByText('Vor der Freigabe prüfen')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Fassungen' })).toBeInTheDocument()
    expect(screen.getByTestId('draft-status').textContent).toMatch(/Entwurf/)
    expect(screen.getByRole('button', { name: /Fassung \d+ freigeben/ })).toBeInTheDocument()
    expect(screen.getByTestId('sheet-toolbar')).toHaveTextContent('Tagesdisposition')
  })

  it('what a selected block shows on the sheet speaks German', async () => {
    render(german(<CallSheetEditor sheetId={SHEET_ID} />))
    await waitFor(() => expect(screen.getByTestId('warnings-panel')).toBeTruthy(), WAIT)
    const card = await waitFor(() => {
      const found = document.querySelector('[data-testid="canvas-block"][data-block-id="crew-2026-07-14"]') as HTMLElement
      expect(found).toBeTruthy()
      return found
    }, WAIT)
    fireEvent.click(card)
    const hide = await screen.findByRole('button', { name: 'Telefon von Ben Huber ausblenden' }, WAIT)
    expect(screen.getByText('In dieser Tagesdisposition')).toBeInTheDocument()
    expect(within(screen.getByTestId('crew-data')).getAllByText('Eingeblendet').length).toBeGreaterThan(0)
    expect(hide).toHaveAttribute('aria-pressed', 'false')
    expect(hide).toHaveAttribute('title', 'Telefon von Ben Huber ausblenden: Es wird in der Disposition ganz weggelassen')
  })
})
