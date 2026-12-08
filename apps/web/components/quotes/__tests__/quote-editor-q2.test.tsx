import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(), patch: vi.fn(), post: vi.fn(), put: vi.fn(), upload: vi.fn(), download: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class ApiError extends Error {
    status = 0
    detail = ''
  },
}))
const push = vi.fn()
vi.mock('next/navigation', () => ({
  usePathname: () => '/quotes/q1',
  useParams: () => ({ quoteId: 'q1' }),
  useRouter: () => ({ push }),
}))

import { QuoteDetailScreen } from '../quote-detail'
import { EDITOR, makeQuote, seed, serve } from './quote-fixtures'

/**
 * Q2 in the browser. Every sum is the server's; these tests check what the
 * screen shows and what it sends, never a number it worked out.
 */

beforeEach(() => {
  vi.clearAllMocks()
  seed(EDITOR)
})

const ALEXA = {
  ...makeQuote().lines[0],
  id: 'l9',
  name: 'Alexa 35',
  kind: 'equipment_rental',
  quantity: '10.0000',
  period_value: '3.0000',
  factor: '10.0000',
  unit_price: '1200.0000',
  net: '360000.00',
}

describe('Part 0: every figure a sum is made of is on the row', () => {
  it('shows the factor, so amount × days × factor × price can be read off the line', async () => {
    serve(makeQuote({ lines: [ALEXA] }))
    render(<QuoteDetailScreen quoteId="q1" />)
    const factor = (await screen.findByRole('textbox', { name: 'Factor of Alexa 35' })) as HTMLInputElement
    expect(factor.value).toBe('10')
    expect((screen.getByRole('textbox', { name: 'Amount of Alexa 35' }) as HTMLInputElement).value).toBe('10')
    expect((screen.getByRole('textbox', { name: 'Days of Alexa 35' }) as HTMLInputElement).value).toBe('3')
    expect(screen.getByTestId('line-net').textContent).toContain('360,000.00')
  })
})
