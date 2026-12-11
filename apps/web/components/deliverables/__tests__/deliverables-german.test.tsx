/** The Deliverables tab in German, through the real provider and catalogue. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, within } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
vi.mock('next/navigation', () => ({
  useRouter: () => ({ push: vi.fn(), refresh: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  usePathname: () => '/projects/p1',
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { DeliverablesTab } from '../deliverables-tab'

const german = (ui: React.ReactNode) => (
  <I18nProvider locale="de" messages={de as Messages} formality="sie">
    {ui}
  </I18nProvider>
)

const ROUND_OPEN = { number: 1, sent_on: '2026-12-01', feedback_due: '2026-12-04', outcome: 'open', closed_on: null, note: 'v1 auf Frame.io', feedback: null, waiting_late: true }
const FILM = {
  id: 'd1', project_id: 'p1', name: 'Hauptfilm 60 s', format: 'ProRes 422 HQ', due_date: '2026-12-20', status: 'in_review',
  delivered_on: null, notes: null, is_active: true, late: true, rounds: [ROUND_OPEN], created_at: '2026-11-01T08:00:00Z',
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.get).mockImplementation(async (path: string) => {
    if (path.startsWith('/projects/p1/deliverables')) return { deliverables: [FILM] } as never
    throw new Error(`unexpected GET ${path}`)
  })
})

describe('Deliverables in German', () => {
  it('the card, its round and its dead buttons speak German and say why', async () => {
    render(german(<DeliverablesTab projectId="p1" canEdit />))
    const card = await screen.findByTestId('deliverable')
    expect(within(card).getByTestId('deliverable-status').textContent).toBe('Warten auf Feedback')
    expect(within(card).getByTestId('deliverable-late').textContent).toBe('Überfällig')
    expect(card.textContent).toContain('Fällig 20.12.2026')
    const round = within(card).getByTestId('round')
    expect(round.textContent).toContain('Runde 1 · gesendet 01.12.2026, Feedback bis 04.12.2026 · Warten auf Feedback')
    expect(within(round).getByTestId('round-late').textContent).toBe('Das Feedback ist überfällig.')
    expect(within(card).getByTestId('deliverable-reason').textContent).toBe('Eine Runde wartet auf die Antwort des Kunden. Schließen Sie sie zuerst ab.')
    expect(within(card).getByTestId('deliverable-send')).toBeDisabled()
  })

  it('the add window names why Save is off', async () => {
    render(german(<DeliverablesTab projectId="p1" canEdit />))
    fireEvent.click(await screen.findByTestId('add-deliverable'))
    expect(screen.getByRole('button', { name: 'Speichern' })).toBeDisabled()
    expect(screen.getByText('Geben Sie dem Lieferobjekt einen Namen.')).toBeInTheDocument()
    expect(screen.getByLabelText('Fällig am')).toBeInTheDocument()
  })
})
