/**
 * On a very wide screen the dashboard grows with it: the page puts no maximum
 * width around the widgets (they were stopped at 72rem with empty space on the
 * right). Rendered, and the wrapper's classes read from the DOM.
 */
import { describe, it, expect, vi } from 'vitest'
import { render, screen } from '@testing-library/react'

vi.mock('@/hooks/use-page-title', () => ({ usePageTitle: vi.fn() }))
vi.mock('@/stores/auth-store', () => ({ useAuthStore: () => ({ user: { first_name: 'Mia' } }) }))
vi.mock('@/components/dashboard/dashboard', () => ({ Dashboard: () => <div data-testid="widgets" /> }))

import HomePage from '../page'

describe('the dashboard page', () => {
  it('has no maximum width around the widgets', () => {
    render(<HomePage />)
    const wrapper = screen.getByTestId('widgets').parentElement as HTMLElement
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Mia')
    expect(wrapper.className).not.toMatch(/max-w-/)
  })
})
