/**
 * Project → Settings → Finances for producers: who may see this project's
 * finances. Only people who see all finances get the section; a save sends
 * exactly the ticked producers.
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { SWRConfig } from 'swr'

const server = vi.hoisted(() => {
  class FakeApiError extends Error {
    detail: string
    constructor(detail: string) {
      super(detail)
      this.detail = detail
    }
  }
  return {
    producers: [] as { user_id: string; name: string; email: string; shared: boolean }[],
    puts: [] as { path: string; body: unknown }[],
    gets: [] as string[],
    fail: null as string | null,
    FakeApiError,
  }
})
const FakeApiError = server.FakeApiError

vi.mock('@/lib/api', () => ({
  ApiError: server.FakeApiError,
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: {
    get: vi.fn(async (path: string) => {
      server.gets.push(path)
      return { producers: server.producers }
    }),
    put: vi.fn(async (path: string, body: { user_ids: string[] }) => {
      server.puts.push({ path, body })
      if (server.fail) throw new server.FakeApiError(server.fail)
      server.producers = server.producers.map((p) => ({ ...p, shared: body.user_ids.includes(p.user_id) }))
      return { producers: server.producers }
    }),
  },
}))

import { useCompanyStore } from '@/stores/company-store'
import { FinanceAccessSection } from '../finance-access'

function view(can: (permission: string) => boolean = () => true) {
  useCompanyStore.setState({ activeCompanyId: 'c1', companies: [], loaded: true, can } as never)
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <FinanceAccessSection projectId="p1" />
    </SWRConfig>,
  )
}

beforeEach(() => {
  server.producers = [
    { user_id: 'u1', name: 'Pia Producer', email: 'pia@example.com', shared: true },
    { user_id: 'u2', name: 'Paul Producer', email: 'paul@example.com', shared: false },
  ]
  server.puts.length = 0
  server.gets.length = 0
  server.fail = null
})

describe('finances for producers, in the project settings', () => {
  it('lists the producers with the shared ones ticked and Save off until something changes', async () => {
    view()
    expect(await screen.findByRole('checkbox', { name: /Pia Producer/ })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: /Paul Producer/ })).not.toBeChecked()
    expect(screen.getByTestId('fa-save')).toBeDisabled()
    // A disabled button says why.
    expect(screen.getByText('Nothing changed since the last save.')).toBeInTheDocument()
  })

  it('saves exactly the ticked producers for this project', async () => {
    view()
    await userEvent.click(await screen.findByRole('checkbox', { name: /Paul Producer/ }))
    await userEvent.click(screen.getByRole('checkbox', { name: /Pia Producer/ }))
    await userEvent.click(screen.getByTestId('fa-save'))
    await waitFor(() => expect(server.puts).toHaveLength(1))
    expect(server.puts[0]).toEqual({ path: '/projects/p1/finance-access', body: { user_ids: ['u2'] } })
    expect(await screen.findByText('Saved.')).toBeInTheDocument()
  })

  it('says why a save failed', async () => {
    server.fail = 'Only producers of your company can be given a project\'s finances.'
    view()
    await userEvent.click(await screen.findByRole('checkbox', { name: /Paul Producer/ }))
    await userEvent.click(screen.getByTestId('fa-save'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Only producers of your company')
  })

  it('draws nothing and asks for nothing for people who do not see all finances', async () => {
    const { container } = view((permission) => permission === 'finance.view')
    expect(container).toBeEmptyDOMElement()
    expect(server.gets).toEqual([])
  })

  it('says so when the company has no producers', async () => {
    server.producers = []
    view()
    expect(await screen.findByText(/There are no producers in your company yet/)).toBeInTheDocument()
  })
})
