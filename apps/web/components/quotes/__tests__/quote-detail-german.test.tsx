/**
 * One quote in German: the header, the action buttons, the details form, the
 * history and the reasons, through the real provider and the real German
 * catalogue.
 */
import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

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
  usePathname: () => '/quotes/q1',
  useParams: () => ({ quoteId: 'q1' }),
  useRouter: () => ({ push: vi.fn() }),
}))

import de from '@/lib/i18n/messages/de.json'
import type { Messages } from '@/lib/i18n'
import { I18nProvider } from '@/components/shared/i18n-provider'
import { QuoteDetailScreen } from '../quote-detail'
import { ACCOUNTANT, EDITOR, finalizedQuote, makeQuote, seed, serve } from './quote-fixtures'

const german = (ui: React.ReactNode, formality: 'sie' | 'du' = 'sie') => (
  <I18nProvider locale="de" messages={de as Messages} formality={formality}>
    {ui}
  </I18nProvider>
)

beforeEach(() => {
  vi.clearAllMocks()
  seed(EDITOR)
})

describe('a draft quote, in German', () => {
  it('names the heading, actions, details and payment terms in German', async () => {
    serve(makeQuote({ payment_terms_choice: 'net14' }))
    render(german(<QuoteDetailScreen quoteId="q1" />))
    expect(await screen.findByTestId('quote-title')).toHaveTextContent('Angebot Entwurf')
    expect(screen.getByRole('button', { name: /Entwurfs-PDF/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Aus Budget aktualisieren/ })).toBeInTheDocument()
    expect(screen.getByTestId('finalize')).toHaveTextContent('Finalisieren …')
    expect(screen.getByTestId('delete-draft')).toHaveTextContent('Entwurf löschen …')
    expect(screen.getByLabelText('Betreff')).toBeInTheDocument()
    expect(screen.getByLabelText('Gültig bis')).toBeInTheDocument()
    expect(screen.getByRole('option', { name: '14 Tage netto' })).toBeInTheDocument()
    expect(screen.getByText('Verlauf')).toBeInTheDocument()
    expect(screen.getByText(/Noch nichts finalisiert/)).toBeInTheDocument()
    expect(screen.getByText('Vorschau')).toBeInTheDocument()
  })

  it('says in German why finalizing is off for someone who may not, with Sie or du', async () => {
    seed(['projects.view', 'budgets.view', 'quotes.view', 'quotes.edit'])
    serve(makeQuote())
    render(german(<QuoteDetailScreen quoteId="q1" />))
    await screen.findByTestId('finalize')
    expect(screen.getByTestId('finalize')).toBeDisabled()
    expect(screen.getByText(/Finalisieren braucht das Recht/)).toBeInTheDocument()
  })

  it('uses du in the preview note when chosen', async () => {
    serve(makeQuote())
    const { rerender } = render(german(<QuoteDetailScreen quoteId="q1" />))
    expect(await screen.findByText(/so wie Ihre Oberfläche/)).toBeInTheDocument()
    rerender(german(<QuoteDetailScreen quoteId="q1" />, 'du'))
    expect(await screen.findByText(/so wie deine Oberfläche/)).toBeInTheDocument()
  })
})

describe('a finalized quote, in German', () => {
  it('names the actions, the status and the history in German', async () => {
    serve(finalizedQuote())
    render(german(<QuoteDetailScreen quoteId="q1" />))
    expect(await screen.findByTestId('quote-title')).toHaveTextContent('Angebot AN-2026-0014')
    expect(screen.getByTestId('download-pdf')).toHaveTextContent('PDF herunterladen')
    expect(screen.getByTestId('send-email')).toHaveTextContent('Prüfen und senden …')
    expect(screen.getByTestId('mark-sent')).toHaveTextContent('Als gesendet markieren')
    expect(screen.getByTestId('accept')).toHaveTextContent('Als angenommen markieren')
    expect(screen.getByTestId('revise')).toHaveTextContent('Überarbeiten …')
    expect(screen.getByTestId('new-version')).toHaveTextContent('Neue Version')
    expect(screen.getByTestId('quote-versions')).toHaveTextContent('Version 1')
    expect(screen.getByTestId('quote-versions')).toHaveTextContent('Finalisiert')
  })

  it('says why a reader without edit rights cannot change it, in German', async () => {
    seed(ACCOUNTANT)
    serve(finalizedQuote())
    render(german(<QuoteDetailScreen quoteId="q1" />))
    expect(await screen.findByTestId('after-send-reason')).toHaveTextContent('Angebote zu ändern braucht das Recht')
  })
})

describe('the quote dialogs, in German', () => {
  it('finalize: title, number line, the blocking note and the reason the button waits', async () => {
    const { api } = await import('@/lib/api')
    const check = {
      number: 'AN-2026-0014',
      document_date: '2026-12-04',
      valid_until: '2027-01-03',
      out_of_order: { message: 'x', latest_number: 'AN-2026-0013', latest_date: '2026-12-10' },
      checks: [{ code: 'c', message: 'Die Prüfung ist rot.', blocking: true }],
      totals: makeQuote().totals,
    }
    serve(makeQuote(), { '/quotes/q1/finalize-check?document_date=' : check })
    vi.mocked(api.get).mockImplementation(async (path: string) => {
      if (path.startsWith('/quotes/q1/finalize-check')) return check as never
      if (path === '/quotes/q1') return makeQuote() as never
      return { html: '', warnings: [] } as never
    })
    render(german(<QuoteDetailScreen quoteId="q1" />))
    ;(await screen.findByTestId('finalize')).click()
    expect(await screen.findByText('Angebot finalisieren')).toBeInTheDocument()
    expect(await screen.findByTestId('finalize-number')).toHaveTextContent('Nummer: AN-2026-0014')
    expect(screen.getByText('Blockierend:')).toBeInTheDocument()
    expect(screen.getByTestId('dialog-why')).toHaveTextContent('Zuerst die als blockierend markierten Punkte beheben.')
    expect(screen.getByRole('button', { name: 'Als AN-2026-0014 finalisieren' })).toBeDisabled()
  })

  it('withdraw: German title, and the reason it waits for', async () => {
    serve(finalizedQuote())
    render(german(<QuoteDetailScreen quoteId="q1" />))
    ;(await screen.findByRole('button', { name: 'Zurückziehen' })).click()
    expect(await screen.findByText('Angebot zurückziehen')).toBeInTheDocument()
    expect(screen.getByTestId('dialog-why')).toHaveTextContent('Angeben, warum das Angebot zurückgezogen wird.')
  })
})
