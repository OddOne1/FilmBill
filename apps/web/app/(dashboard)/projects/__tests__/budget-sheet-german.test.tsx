/** The budget sheet editor, the costs tab and the globals/adjustments panels in German. */
import * as React from 'react'
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react'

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
  usePathname: () => '/projects/p1/budgets/b1',
  useParams: () => ({ id: 'p1', budgetId: 'b1' }),
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}))

import { api } from '@/lib/api'
import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { BudgetSheetEditor } from '../[id]/budgets/[budgetId]/budget-sheet'
import { AdjustmentsPanel, GlobalsPanel } from '../[id]/budgets/[budgetId]/budget-panels'
import { CostsTab } from '../[id]/budgets/[budgetId]/budget-costs'
import { makeCalculated, makeLedger, makeSheet } from './fixtures'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.post).mockResolvedValue({} as never)
  vi.mocked(api.get).mockResolvedValue(makeLedger() as never)
})

describe('The budget sheet in German', () => {
  it('names the columns, the units and the row actions in German', () => {
    render(german(<BudgetSheetEditor sheet={makeSheet()} calc={makeCalculated()} editable onChange={vi.fn()} onError={vi.fn()} />))
    for (const heading of ['Menge', 'Tage', 'Einheit', 'Preis', 'Rabatt', 'Summe', 'Einzelkosten', 'Kosten', 'Marge %']) {
      expect(screen.getByRole('columnheader', { name: heading })).toBeInTheDocument()
    }
    expect(screen.getByRole('columnheader', { name: 'Rabatt' })).toHaveAttribute('title', expect.stringContaining('Tippen Sie 10 %'))
    expect(screen.getByLabelText('Menge — Gaffer')).toBeInTheDocument()
    expect(screen.getByLabelText('Einheit — Gaffer')).toBeInTheDocument()
    expect(screen.getByLabelText('Gaffer nach oben')).toBeInTheDocument()
    expect(screen.getByLabelText('Gaffer duplizieren')).toBeInTheDocument()
    expect(screen.getByLabelText('Gaffer in Abschnitt verschieben')).toBeInTheDocument()
    expect(screen.getByLabelText('Einklappen: Crew')).toHaveAttribute('aria-expanded', 'true')
    const unit = screen.getByLabelText('Einheit — Gaffer') as HTMLSelectElement
    expect(Array.from(unit.options).map((option) => option.textContent)).toContain('halber Tag')
  })

  it('says in German what a followed global is and what it points at', () => {
    render(german(<BudgetSheetEditor sheet={makeSheet()} calc={makeCalculated()} editable onChange={vi.fn()} onError={vi.fn()} />))
    const button = screen.getByLabelText('Tage — DoP')
    expect(button.getAttribute('title')).toMatch(/^Folgt der globalen Größe „shoot_days“ \(3\)/)
  })

  it('creates a new section with a German name', async () => {
    const onChange = vi.fn()
    render(german(<BudgetSheetEditor sheet={makeSheet()} calc={makeCalculated()} editable onChange={onChange} onError={vi.fn()} />))
    fireEvent.click(screen.getByRole('button', { name: 'Abschnitt' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/budgets/b1/sections', { name: 'Neuer Abschnitt' }))
  })

  it('uses the du wording for the tip when asked', () => {
    render(german(<BudgetSheetEditor sheet={makeSheet()} calc={makeCalculated()} editable onChange={vi.fn()} onError={vi.fn()} />, 'du'))
    expect(screen.getByRole('columnheader', { name: 'Rabatt' })).toHaveAttribute('title', expect.stringContaining('Tippe 10 %'))
  })
})

describe('The globals and adjustments panels in German', () => {
  it('names the globals panel and asks for a key in German', () => {
    render(german(<GlobalsPanel sheet={makeSheet()} calc={makeCalculated()} editable onChange={vi.fn()} onError={vi.fn()} />))
    expect(screen.getByRole('heading', { name: 'Globale Größen' })).toBeInTheDocument()
    expect(screen.getByLabelText('Schlüssel der neuen globalen Größe')).toBeInTheDocument()
    expect(screen.getByText(/in die Menge oder den Zeitraum einer Position/)).toBeInTheDocument()
  })

  it('says what an adjustment applies to, in German', () => {
    render(german(<AdjustmentsPanel sheet={makeSheet()} calc={makeCalculated()} editable onChange={vi.fn()} onError={vi.fn()} />))
    expect(screen.getByRole('heading', { name: 'Anpassungen' })).toBeInTheDocument()
    expect(screen.getByLabelText('Gilt für')).toBeInTheDocument()
    const select = screen.getByLabelText('Geltungsbereich der neuen Anpassung') as HTMLSelectElement
    expect(select.options[0].textContent).toBe('Ganzes Budget')
    expect(screen.getByRole('button', { name: 'Equipment-Rabatt' })).toBeInTheDocument()
  })
})

describe('The costs tab in German', () => {
  it('opens the order form and says what is missing', async () => {
    render(german(<CostsTab sheet={makeSheet()} canEdit canPickParty={false} onChange={vi.fn()} />))
    fireEvent.click(await screen.findByRole('button', { name: 'Bestellung hinzufügen' }))
    const form = screen.getByTestId('entry-form-commitment')
    expect(within(form).getByText('Neue Bestellung (Auftrag, Buchung oder Vereinbarung)')).toBeInTheDocument()
    expect(within(form).getByRole('button', { name: 'Bestellung speichern' })).toBeDisabled()
    expect(screen.getByTestId('entry-missing').textContent).toBe('Es fehlt: einen Betrag.')
    const place = within(form).getByLabelText('Wohin es gehört') as HTMLSelectElement
    expect(place.options[0].textContent).toBe('1100 Crew – nur Abschnitt (nicht budgetiert)')
  })

  it('shows the filters and the read-only reason in German', async () => {
    render(german(<CostsTab sheet={makeSheet()} canEdit={false} canPickParty={false} onChange={vi.fn()} />))
    expect(await screen.findByLabelText('Nach Abschnitt filtern')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: 'Jeder Bestellstatus' })).toBeInTheDocument()
    expect(screen.getByTestId('costs-read-only').textContent).toContain('Sie können die Kosten lesen')
  })
})
