/**
 * Phone layout of the shell (PH1): the sidebar is a drawer below 768 px.
 *
 * The real DashboardShell, Sidebar and Header are rendered. jsdom has no CSS
 * layout, so what is asserted is what the shell DECIDES: the menu button
 * exists, opening it slides the drawer in (the `translate-x-0` state, not the
 * `-translate-x-full` one), the dimmed area / Escape / moving to another page
 * close it, and on a phone the desktop "collapsed" choice is not applied
 * (an icon-only menu has no words in it).
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor, act } from '@testing-library/react'
import userEvent from '@testing-library/user-event'

let pathname = '/'
vi.mock('next/navigation', () => ({ usePathname: () => pathname, useRouter: () => ({ refresh: vi.fn() }) }))
vi.mock('@/lib/api', () => ({
  api: { get: vi.fn(() => new Promise(() => {})), patch: vi.fn(), post: vi.fn() },
  setActiveCompanyId: vi.fn(),
  ApiError: class extends Error {},
}))
vi.mock('@/hooks/use-site-settings', () => ({
  useSiteSettings: () => ({ orgName: 'FilmBill', logoDarkUrl: null, logoLightUrl: null }),
}))
vi.mock('@/stores/auth-store', () => ({
  useAuthStore: () => ({
    user: { id: 'u1', name: 'Tester', email: 't@example.com', avatar_url: null },
    fetchUser: vi.fn(),
  }),
}))
vi.mock('@/components/layout/command-palette', () => ({ CommandPalette: () => null }))

import { DashboardShell } from '../dashboard-shell'
import { SIDEBAR_COLLAPSED_KEY } from '@/lib/sidebar-preference'
import { useNotificationStore } from '@/stores/notification-store'

/** A window of this kind: `phone` makes `(max-width: 767px)` match. */
function setPhone(phone: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: phone,
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    onchange: null,
    dispatchEvent: () => false,
  })) as unknown as typeof window.matchMedia
}

const drawer = () => document.querySelector('aside') as HTMLElement
const isSlidIn = () => drawer().className.includes('translate-x-0') && !drawer().className.includes('-translate-x-full')

function renderShell() {
  return render(
    <DashboardShell>
      <p>page</p>
    </DashboardShell>,
  )
}

beforeEach(() => {
  pathname = '/'
  window.localStorage.clear()
  document.body.style.overflow = ''
  useNotificationStore.setState({ unreadCount: 0, notifications: [], fetchNotifications: vi.fn() } as never)
  setPhone(true)
})

describe('the sidebar as a drawer on a phone', () => {
  it('starts closed and opens from the menu button in the top bar', async () => {
    renderShell()
    expect(isSlidIn()).toBe(false)
    await userEvent.click(screen.getByTestId('open-menu'))
    expect(isSlidIn()).toBe(true)
    expect(screen.getByTestId('nav-backdrop')).toBeInTheDocument()
  })

  it('closes when the dimmed area is tapped', async () => {
    renderShell()
    await userEvent.click(screen.getByTestId('open-menu'))
    await userEvent.click(screen.getByTestId('nav-backdrop'))
    expect(isSlidIn()).toBe(false)
    expect(screen.queryByTestId('nav-backdrop')).not.toBeInTheDocument()
  })

  it('closes on Escape', async () => {
    renderShell()
    await userEvent.click(screen.getByTestId('open-menu'))
    await userEvent.keyboard('{Escape}')
    expect(isSlidIn()).toBe(false)
  })

  it('closes when the person moves to another page', async () => {
    const view = renderShell()
    await userEvent.click(screen.getByTestId('open-menu'))
    expect(isSlidIn()).toBe(true)
    pathname = '/projects'
    await act(async () => {
      view.rerender(
        <DashboardShell>
          <p>page</p>
        </DashboardShell>,
      )
    })
    expect(isSlidIn()).toBe(false)
  })

  it('keeps the page behind it from scrolling while open, and gives the scroll back', async () => {
    renderShell()
    await userEvent.click(screen.getByTestId('open-menu'))
    expect(document.body.style.overflow).toBe('hidden')
    await userEvent.keyboard('{Escape}')
    expect(document.body.style.overflow).toBe('')
  })

  it('still draws the words when this browser chose the collapsed desktop sidebar', async () => {
    window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, '1')
    renderShell()
    await waitFor(() => expect(screen.getByText('Dashboard')).toBeInTheDocument())
  })
})

describe('the same shell on a desktop window', () => {
  it('applies the collapsed choice: icons only', async () => {
    setPhone(false)
    window.localStorage.setItem(SIDEBAR_COLLAPSED_KEY, '1')
    renderShell()
    await waitFor(() => expect(screen.getByTitle('Expand sidebar')).toBeInTheDocument())
    expect(screen.queryByText('Dashboard')).not.toBeInTheDocument()
  })
})
