/**
 * Settings → Documents (V4a, D369): the scan's state in words. Off and down
 * must not read like "on and working".
 */
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen } from '@testing-library/react'
import { SWRConfig } from 'swr'

const state = vi.hoisted(() => ({ status: { enabled: true, reachable: true, version: 'ClamAV 1.5.2/27000' } as Record<string, unknown> | null }))

vi.mock('@/lib/api', () => ({
  ApiError: class extends Error {},
  setActiveCompanyId: vi.fn(),
  setActiveLanguage: vi.fn(),
  api: { get: vi.fn(async () => state.status) },
}))

import { ScannerStatus } from '../scanner-status'

function view() {
  return render(
    <SWRConfig value={{ provider: () => new Map(), dedupingInterval: 0 }}>
      <ScannerStatus />
    </SWRConfig>,
  )
}

describe('the virus scan on the documents settings', () => {
  beforeEach(() => {
    state.status = { enabled: true, reachable: true, version: 'ClamAV 1.5.2/27000' }
  })

  it('says it is on and names the scanner when it answers', async () => {
    view()
    expect(await screen.findByTestId('scan-status')).toHaveTextContent('On. Every file put into Documents or Receipts is checked first. Scanner: ClamAV 1.5.2/27000')
  })

  it('says it is checking while the scanner has not answered, instead of showing nothing', async () => {
    let answer: (value: unknown) => void = () => {}
    const { api } = await import('@/lib/api')
    vi.mocked(api.get).mockImplementationOnce(() => new Promise((resolve) => { answer = resolve }))
    view()
    expect(screen.getByTestId('scan-status')).toHaveTextContent('Checking whether the virus scanner answers')
    answer({ enabled: true, reachable: true, version: 'ClamAV 1.5.2/27000' })
    expect(await screen.findByText(/^On\./)).toBeInTheDocument()
  })

  it('says plainly when the scan is off', async () => {
    state.status = { enabled: false, reachable: false, version: null }
    view()
    expect(await screen.findByTestId('scan-status')).toHaveTextContent(/^Off\. Files put into Documents or Receipts are not checked for viruses/)
  })

  it('says that nothing can be uploaded when it is on but not answering', async () => {
    state.status = { enabled: true, reachable: false, version: null }
    view()
    const text = await screen.findByTestId('scan-status')
    expect(text).toHaveTextContent(/not answering/)
    expect(text).toHaveTextContent(/no file can be put into Documents or Receipts/)
    expect(text.className).toContain('text-status-error')
  })
})
