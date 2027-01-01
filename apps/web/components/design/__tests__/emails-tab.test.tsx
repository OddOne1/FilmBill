/**
 * The Emails tab (DD4): blocks are stacked, moved and filled in, what is saved
 * is what is on screen, the preview is the server's, and which email uses a
 * layout is chosen here.
 *
 * The catalog is the API's real answer (`fixtures/api.json`); the layout
 * answers are typed by the generated types.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import api from './fixtures/api.json'
import type { MailAssignment, MailCatalog, MailLayout } from '../design-api'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown> }))
vi.mock('@/lib/api', () => ({
  api: new Proxy({}, { get: (_t, key: string) => (...args: unknown[]) => holder.api[key](...args) }),
}))

import { EmailsTab } from '../emails-tab'

const catalog = api.mail_catalog as unknown as MailCatalog
const WAIT = { timeout: 3000 }

let calls: { method: string; path: string; body?: any }[]
let layout: MailLayout
let assignments: MailAssignment[]
let refuse: string | null

beforeEach(() => {
  calls = []
  assignments = []
  refuse = null
  layout = {
    id: 'm1',
    name: 'Our mail',
    theme_id: null,
    theme_name: null,
    version: 2,
    is_active: true,
    blocks: catalog.default_blocks,
    used_for: [],
    updated_at: '2026-12-23T00:00:00Z',
  }
  const record = (method: string, path: string, body?: unknown) => calls.push({ method, path, body })
  holder.api = {
    get: vi.fn(async (path: string) => {
      record('get', path)
      if (path === '/documents/mail/catalog') return catalog
      if (path.startsWith('/documents/mail/layouts')) return { layouts: [layout] }
      if (path === '/documents/mail/assignments') return { assignments }
      if (path.startsWith('/documents/themes')) return { themes: [] }
      if (path === '/documents/assets') return { assets: [] }
      throw new Error(`unexpected GET ${path}`)
    }),
    post: vi.fn(async (path: string, body?: any) => {
      record('post', path, body)
      if (path === '/documents/mail/preview') {
        return { subject: 'Quote Q-1', html: '<p>the mail</p>', text: 'the mail', warnings: ['A warning from the server.'] }
      }
      if (path === '/documents/mail/layouts/m1/use') {
        assignments = [...assignments, { doc_type: body.doc_type, language: body.language, layout_id: 'm1' }]
        return layout
      }
      throw new Error(`unexpected POST ${path}`)
    }),
    patch: vi.fn(async (path: string, body?: any) => {
      record('patch', path, body)
      if (refuse) throw { detail: refuse }
      layout = { ...layout, version: 3, blocks: body.blocks }
      return layout
    }),
  } as never
})

const sent = (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path)
const previewed = () => sent('post', '/documents/mail/preview').at(-1)?.body
const order = () => within(screen.getByTestId('mail-blocks')).getAllByRole('region').map((r) => r.getAttribute('aria-label'))

async function ready() {
  render(<EmailsTab canEdit />)
  await screen.findByTestId('mail-blocks', undefined, WAIT)
}

describe('the email designer', () => {
  it('stacks the blocks, keeps the required ones and saves what is on screen', async () => {
    await ready()
    expect(order()).toEqual(['Logo', 'Message', 'Document summary', 'Company details'])
    expect(screen.queryByRole('button', { name: 'Remove Message' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Remove Company details' })).toBeNull()

    fireEvent.change(screen.getByRole('combobox', { name: 'Add a block' }), { target: { value: 'button' } })
    // A new block goes above the company details, which close the mail.
    expect(order()).toEqual(['Logo', 'Message', 'Document summary', 'Button', 'Company details'])
    fireEvent.change(screen.getByLabelText('Button says (German)'), { target: { value: 'Unsere Arbeit' } })
    fireEvent.change(screen.getByLabelText(/^Where the button leads/), { target: { value: 'https://acme.example' } })
    fireEvent.click(screen.getByRole('button', { name: 'Move Button up' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove Logo' }))
    expect(order()).toEqual(['Message', 'Button', 'Document summary', 'Company details'])

    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }))
    await waitFor(() => expect(sent('patch', '/documents/mail/layouts/m1')).toHaveLength(1), WAIT)
    const body = sent('patch', '/documents/mail/layouts/m1')[0].body
    expect(body.expected_version).toBe(2)
    expect(body.blocks.map((b: any) => b.type)).toEqual(['message', 'button', 'summary', 'footer'])
    expect(body.blocks[1].settings).toEqual({ label_de: 'Unsere Arbeit', url: 'https://acme.example' })
  })

  it('shows the server’s mail, at a phone’s width when asked, with its warnings', async () => {
    await ready()
    const frame = await screen.findByTitle('Email preview', undefined, WAIT)
    expect(frame.getAttribute('srcdoc')).toBe('<p>the mail</p>')
    expect(frame.getAttribute('sandbox')).toBe('')
    expect(screen.getByText('Quote Q-1')).toBeTruthy()
    expect(screen.getByText('A warning from the server.')).toBeTruthy()
    fireEvent.click(screen.getByRole('radio', { name: 'Phone' }))
    expect((screen.getByTitle('Email preview') as HTMLIFrameElement).style.width).toBe('390px')

    fireEvent.change(screen.getByRole('combobox', { name: 'Preview language' }), { target: { value: 'en' } })
    await waitFor(() => expect(previewed()?.language).toBe('en'), WAIT)
  })

  it('previews the document and language it is used for, with no choice to make', async () => {
    assignments = [{ doc_type: 'invoice', language: 'en', layout_id: 'm1' }]
    await ready()
    await waitFor(() => expect(previewed()).toMatchObject({ doc_type: 'invoice', language: 'en' }), WAIT)
    expect(screen.queryByRole('combobox', { name: 'Preview language' })).toBeNull()
    expect(screen.queryByRole('combobox', { name: 'Preview as' })).toBeNull()
  })

  it('shows why a save was refused', async () => {
    refuse = 'The button has no web address. Enter one that starts with https:// or mailto:.'
    await ready()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Other name' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }))
    expect(await screen.findByText(refuse, undefined, WAIT)).toBeTruthy()
  })

  it('chooses which emails are sent with the layout', async () => {
    await ready()
    const add = (type: string) =>
      fireEvent.change(screen.getByRole('combobox', { name: 'New document type' }), { target: { value: type } })
    add('invoice')
    await screen.findByTestId('use-invoice', undefined, WAIT)
    expect(sent('post', '/documents/mail/layouts/m1/use')[0].body).toEqual({ doc_type: 'invoice', language: null })
    // Payment reminders, call sheets and crew mails have their own line.
    await waitFor(() => expect(screen.getByRole('button', { name: 'Another document type' })).toBeEnabled(), WAIT)
    fireEvent.click(screen.getByRole('button', { name: 'Another document type' }))
    const offered = Array.from(screen.getByRole('combobox', { name: 'New document type' }).querySelectorAll('option')).map((o) => o.textContent)
    expect(offered).toEqual(expect.arrayContaining(['Payment reminders', 'Call sheets', 'Crew emails']))
    add('reminder')
    await screen.findByTestId('use-reminder', undefined, WAIT)
    expect(sent('post', '/documents/mail/layouts/m1/use')[1].body).toEqual({ doc_type: 'reminder', language: null })
  })

  it('offers nothing to change without the right to edit', async () => {
    render(<EmailsTab canEdit={false} />)
    await screen.findByTestId('mail-blocks', undefined, WAIT)
    expect(screen.queryByRole('button', { name: 'Save layout' })).toBeNull()
    expect(screen.queryByRole('combobox', { name: 'Add a block' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Move Logo down' })).toBeNull()
  })
})
