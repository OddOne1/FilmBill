import { describe, it, expect, beforeEach, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'

// The page is real; the two tab bodies are markers, because what is under
// test is which one the page draws after a reload, not what they contain
// (they have their own tests in components/design/__tests__).
vi.mock('@/components/design/design-api', () => ({
  designApi: { catalog: vi.fn(async () => ({ themes: [], layouts: [], blocks: [] })) },
  errorText: (_: unknown, fallback: string) => fallback,
}))
vi.mock('@/components/design/themes-tab', () => ({ ThemesTab: () => <div data-testid="themes-body" /> }))
vi.mock('@/components/design/documents-tab', () => ({
  DocumentsTab: ({ openCallSheets }: { openCallSheets?: boolean }) => (
    <div data-testid="documents-body" data-call-sheets={openCallSheets ? 'yes' : 'no'} />
  ),
}))

import DesignPage from '../design/page'
import { useCompanyStore } from '@/stores/company-store'

/** UI-3 part 5 (D202): Settings → Design keeps its tab in the address. */

beforeEach(() => {
  useCompanyStore.setState({
    companies: [
      {
        id: 'c1',
        legal_name: 'YON Studio OG',
        trading_name: null,
        display_name: 'YON Studio OG',
        default_currency: 'EUR',
        role: 'owner',
        permissions: ['design.view', 'design.edit'],
        expires_at: null,
      },
    ],
    activeCompanyId: 'c1',
    loaded: true,
    error: null,
  } as never)
})

describe('Settings → Design after a reload', () => {
  it('the old call sheet tab address opens Documents on a call sheet layout', async () => {
    window.history.replaceState(null, '', '/settings/design?tab=layouts')
    render(<DesignPage />)
    expect(await screen.findByTestId('documents-body')).toHaveAttribute('data-call-sheets', 'yes')
    expect(screen.getByRole('tab', { name: 'Documents' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.queryByRole('tab', { name: 'Sheet layouts' })).toBeNull()
  })

  it('without a tab it is Themes, and a click writes the tab', async () => {
    window.history.replaceState(null, '', '/settings/design')
    render(<DesignPage />)
    expect(await screen.findByTestId('themes-body')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('tab', { name: 'Documents' }))
    expect(await screen.findByTestId('documents-body')).toHaveAttribute('data-call-sheets', 'no')
    expect(window.location.search).toBe('?tab=documents')
  })

  it('says on a phone that the designer is made for a larger screen, and hides that line from 768 px up', async () => {
    window.history.replaceState(null, '', '/settings/design')
    render(<DesignPage />)
    await screen.findByTestId('themes-body')
    const hint = screen.getByTestId('phone-hint')
    expect(hint).toHaveTextContent('made for a larger display')
    expect(hint.className.split(/\s+/)).toContain('md:hidden')
  })
})
