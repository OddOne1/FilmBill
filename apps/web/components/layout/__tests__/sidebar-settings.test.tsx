/**
 * The foot of the sidebar is a Settings entry, not a second user button
 * (Mathias, 2027-01-02). Who is signed in is the top bar's user menu.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'

let pathname = '/'
vi.mock('@/stores/auth-store', () => ({
  useAuthStore: () => ({
    user: { name: 'Tester', email: 't@example.com', avatar_url: null },
    logout: vi.fn(),
  }),
}))
vi.mock('@/hooks/use-site-settings', () => ({
  useSiteSettings: () => ({ orgName: 'FilmBill', logoDarkUrl: null, logoLightUrl: null }),
}))
vi.mock('next/navigation', () => ({ usePathname: () => pathname }))

import { Sidebar } from '../sidebar'

beforeEach(() => {
  pathname = '/'
})

describe('sidebar settings entry', () => {
  it('reads Settings, leads to the settings, and shows no user', () => {
    render(<Sidebar collapsed={false} onToggle={() => {}} />)
    const entry = screen.getByRole('link', { name: 'Settings' })
    expect(entry).toHaveAttribute('href', '/settings/profile')
    expect(entry.className).not.toContain('bg-nav-text/15')
    expect(screen.queryByText('Tester')).not.toBeInTheDocument()
    expect(screen.queryByText('t@example.com')).not.toBeInTheDocument()
  })

  it('keeps its name when the sidebar is collapsed', () => {
    render(<Sidebar collapsed onToggle={() => {}} />)
    expect(screen.getByRole('link', { name: 'Settings' })).toHaveAttribute('title', 'Settings')
  })

  it('is highlighted on any settings page', () => {
    pathname = '/settings/company/tax'
    render(<Sidebar collapsed={false} onToggle={() => {}} />)
    expect(screen.getByRole('link', { name: 'Settings' }).className).toContain('bg-nav-text/15')
  })
})
