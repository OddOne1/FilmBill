/**
 * The Documents tab (DD2): blocks are placed on the page's grid, what is saved
 * is what was placed, and which document uses a layout is chosen here.
 *
 * The catalog is the API's real answer (`fixtures/api.json`); the layout
 * answers are typed by the generated types. Dragging needs real geometry, so
 * these move blocks with the keyboard, which goes through the same rules.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import api from './fixtures/api.json'
import type { LetterAssignment, LetterCatalog, LetterLayout } from '../design-api'
import { addBlock, moveToZone, zoneBlocks } from '../letter-ops'
import { savedLayout } from './api-stub'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown> }))
vi.mock('@/lib/api', () => ({
  api: new Proxy({}, { get: (_t, key: string) => (...args: unknown[]) => holder.api[key](...args) }),
}))

import { DocumentsTab } from '../documents-tab'

const catalog = api.letter_catalog as LetterCatalog
const standard = catalog.doc_types.find((d) => d.doc_type === 'quote')!.standard_blocks
const WAIT = { timeout: 3000 }

let calls: { method: string; path: string; body?: any }[]
let layout: LetterLayout
let assignments: LetterAssignment[]
let sheets: any[]
let others: LetterLayout[]
let companyLogo: string | null

beforeEach(() => {
  calls = []
  assignments = []
  sheets = []
  others = []
  companyLogo = '/files/main.png'
  layout = {
    id: 'l1',
    name: 'Our letter',
    theme_id: null,
    theme_name: null,
    version: 3,
    is_active: true,
    page: { preset: 'din5008_b' },
    blocks: standard,
    used_for: [],
    updated_at: '2026-12-22T00:00:00Z',
  }
  const record = (method: string, path: string, body?: unknown) => calls.push({ method, path, body })
  holder.api = {
    get: vi.fn(async (path: string) => {
      record('get', path)
      if (path === '/documents/letter/catalog') return catalog
      if (path.startsWith('/documents/letter/layouts')) return { layouts: [layout, ...others] }
      if (path.startsWith('/documents/layouts/')) return savedLayout()
      if (path.startsWith('/documents/layouts')) return { layouts: sheets }
      if (path === '/documents/letter/assignments') return { assignments }
      if (path.startsWith('/documents/themes')) return { themes: [] }
      if (path === '/documents/assets') {
        return { assets: [{ id: 'a1', original_name: 'small-logo.png', width: 200, height: 100, used_by: [], url: '/files/a1.png' }] }
      }
      if (path === '/documents/assets/company-logo') return { url: companyLogo }
      throw new Error(`unexpected GET ${path}`)
    }),
    post: vi.fn(async (path: string, body?: any) => {
      record('post', path, body)
      if (path === '/documents/letter/preview') return { html: '<p>page</p>', warnings: [] }
      if (path === '/documents/letter/layouts/l1/use' || path === '/documents/letter/assignments/standard') {
        // As the server does: one layout per type and language.
        assignments = assignments.filter((a) => a.doc_type !== body.doc_type || a.language !== body.language)
        if (path.endsWith('/use')) assignments.push({ doc_type: body.doc_type, language: body.language, layout_id: 'l1' })
        return path.endsWith('/use') ? layout : { assignments }
      }
      if (path === '/documents/layouts/check') return api.checks.good
      if (path === '/documents/preview') return { html: '<p>sheet</p>', warnings: [] }
      if (path === '/documents/layouts') return { ...savedLayout(), name: body.name }
      if (path.endsWith('/duplicate')) return path.includes('/letter/') ? layout : savedLayout()
      throw new Error(`unexpected POST ${path}`)
    }),
    patch: vi.fn(async (path: string, body?: any) => {
      record('patch', path, body)
      layout = { ...layout, version: 4, blocks: body.blocks }
      return layout
    }),
  } as never
})

const sent = (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path)
const place = (type: string) => screen.getByTestId(`block-${type}`).getAttribute('data-place')
const press = (type: string, key: string, shiftKey = false) =>
  fireEvent.keyDown(screen.getByTestId(`block-${type}`), { key, shiftKey })

async function ready() {
  render(<DocumentsTab canEdit />)
  await screen.findByTestId('letter-canvas', undefined, WAIT)
}

describe('arranging the page', () => {
  it('shows the blocks above and below the table, the fixed parts apart, and nothing to save', async () => {
    await ready()
    const above = within(screen.getByTestId('zone-above'))
    const below = within(screen.getByTestId('zone-below'))
    expect(above.getByTestId('block-document_title')).toBeInTheDocument()
    expect(below.getByTestId('block-totals')).toBeInTheDocument()
    for (const type of ['letterhead', 'items_table', 'footer_columns']) {
      expect(screen.getByTestId(`fixed-${type}`)).toBeInTheDocument()
    }
    expect(screen.getByRole('button', { name: 'Save layout' })).toBeDisabled()
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
  })

  it('a moved and narrowed block is saved with a place for every block of its zone only', async () => {
    await ready()
    press('signature', 'ArrowLeft', true) // narrower
    for (let i = 0; i < 6; i += 1) press('signature', 'ArrowLeft', true)
    press('signature', 'ArrowRight')
    expect(place('signature')!.startsWith('1,')).toBe(true)
    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }))
    await waitFor(() => expect(sent('patch', '/documents/letter/layouts/l1')).toHaveLength(1), WAIT)
    const body = sent('patch', '/documents/letter/layouts/l1')[0].body
    expect(body.expected_version).toBe(3)
    const placed = Object.fromEntries(body.blocks.map((b: any) => [b.type, b.place]))
    expect(placed.signature).toMatchObject({ x: 1, w: 5 })
    expect(placed.totals).toBeDefined()
    // The zone above was not touched, so it keeps the standard page's flow.
    expect(placed.document_title).toBeUndefined()
  })

  it('shows a saved arrangement where it was left, and keeps it through a save', async () => {
    const places: Record<string, object> = { totals: { x: 6, y: 0, w: 6, h: 6 }, legal_notes: { x: 0, y: 2, w: 6, h: 3 } }
    layout.blocks = standard
      .filter((b) => !['payment_block', 'closing_text', 'signature'].includes(b.type))
      .map((b) => (places[b.type] ? { ...b, place: places[b.type] as never } : { ...b, place: null }))
    await ready()
    expect(place('totals')).toBe('6,0,6,6')
    expect(place('legal_notes')).toBe('0,2,6,3')
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Renamed' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }))
    await waitFor(() => expect(sent('patch', '/documents/letter/layouts/l1')).toHaveLength(1), WAIT)
    const blocks = sent('patch', '/documents/letter/layouts/l1')[0].body.blocks
    expect(blocks.find((b: any) => b.type === 'totals').place).toEqual(places.totals)
    // A block without a place is sent without the key, not with null.
    expect(blocks.find((b: any) => b.type === 'document_title')).not.toHaveProperty('place')
  })

  it('does not move a block onto another, and says why', async () => {
    await ready()
    const before = place('legal_notes')
    press('legal_notes', 'ArrowUp') // into the free row
    expect(place('legal_notes')).not.toBe(before)
    const touching = place('legal_notes')
    press('legal_notes', 'ArrowUp') // the totals are there
    expect(place('legal_notes')).toBe(touching)
    expect(screen.getByRole('status')).toHaveTextContent('Another block is in the way')
  })

  it('moves a block across the items table, removes one and adds it back', async () => {
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Move Introduction below the items table' }))
    expect(within(screen.getByTestId('zone-below')).getByTestId('block-intro_text')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Remove Signature' }))
    expect(screen.queryByTestId('block-signature')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Signature' }))
    expect(within(screen.getByTestId('zone-below')).getByTestId('block-signature')).toBeInTheDocument()
  })

  it('offers no removal for what the previewed document needs', async () => {
    await ready()
    for (const name of ['Remove Title', 'Remove Totals', 'Remove Items table', 'Remove Letterhead and address']) {
      expect(screen.queryByRole('button', { name })).toBeNull()
    }
    // A quote can do without payment information; an invoice cannot. Choosing
    // what uses the layout is what changes the preview.
    expect(screen.getByRole('button', { name: 'Remove Payment information' })).toBeInTheDocument()
    fireEvent.change(screen.getByRole('combobox', { name: 'New document type' }), { target: { value: 'invoice' } })
    expect(screen.queryByRole('button', { name: 'Remove Payment information' })).toBeNull()
  })

  it('previews the compact head when it is chosen', async () => {
    await ready()
    fireEvent.change(screen.getByLabelText('Head in the preview'), { target: { value: 'compact' } })
    await waitFor(() => expect(sent('post', '/documents/letter/preview').at(-1)!.body.head_style).toBe('compact'), WAIT)
  })

  it('previews the unsaved page as the document that uses it', async () => {
    assignments = [{ doc_type: 'invoice', language: null, layout_id: 'l1' }]
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Remove Signature' }))
    await waitFor(() => {
      const last = sent('post', '/documents/letter/preview').at(-1)!.body
      expect(last.doc_type).toBe('invoice')
      expect(last.blocks.map((b: any) => b.type)).not.toContain('signature')
      expect(last).not.toHaveProperty('sample_size')
    }, WAIT)
  })
})

describe('how blocks look and where their words come from', () => {
  const save = async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Save layout' }))
    await waitFor(() => expect(sent('patch', '/documents/letter/layouts/l1')).toHaveLength(1), WAIT)
    const blocks = sent('patch', '/documents/letter/layouts/l1')[0].body.blocks
    return Object.fromEntries(blocks.map((b: any) => [b.type, b.settings]))
  }

  it('saves the size and position of the title and the totals set apart', async () => {
    await ready()
    fireEvent.change(screen.getByLabelText('Title size'), { target: { value: '22' } })
    fireEvent.click(screen.getByRole('button', { name: 'Right' }))
    // The standard page sets the totals apart already; unticking joins them.
    const apart = screen.getByRole('checkbox', { name: 'Set the totals apart from the items table' })
    expect(apart).toBeChecked()
    fireEvent.click(apart)
    expect(screen.getByRole('button', { name: 'Right' })).toHaveAttribute('aria-pressed', 'true')
    const settings = await save()
    expect(settings.document_title).toEqual({ size_pt: 22, align: 'right' })
    expect(settings.totals.separate).toBeUndefined()
    expect(settings.intro_text).toBeUndefined()
  })

  const openLogo = async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Change logo' }))
    const dialog = await screen.findByRole('dialog', undefined, WAIT)
    // The picture has arrived and been measured: 200 × 100 on screen.
    const picture = (await within(dialog).findByAltText('The logo picture', undefined, WAIT)) as HTMLImageElement
    Object.defineProperty(picture, 'naturalWidth', { value: 200, configurable: true })
    Object.defineProperty(picture, 'naturalHeight', { value: 100, configurable: true })
    picture.parentElement!.getBoundingClientRect = () => ({ x: 0, y: 0, width: 200, height: 100 }) as DOMRect
    fireEvent.load(picture)
    return within(dialog)
  }
  const zoom = (dialog: ReturnType<typeof within>, value: string) =>
    fireEvent.change(dialog.getByRole('slider', { name: /Zoom/ }), { target: { value } })
  const window_ = (dialog: ReturnType<typeof within>) =>
    dialog.getByRole('group', { name: 'Window on the logo: the arrow keys move it' })

  it('saves which picture the logo is, the window cut on it and how it fills the box', async () => {
    await ready()
    const dialog = await openLogo()
    fireEvent.click(dialog.getByRole('button', { name: 'Choose another picture' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Choose' }, WAIT))
    const again = within(await screen.findByRole('dialog', undefined, WAIT))
    const picture = again.getByAltText('The logo picture') as HTMLImageElement
    expect(picture.getAttribute('src')).toContain('/files/a1.png')
    picture.parentElement!.getBoundingClientRect = () => ({ x: 0, y: 0, width: 200, height: 100 }) as DOMRect
    fireEvent.load(picture)
    zoom(again, '200') // half as wide and high, around the middle
    fireEvent.keyDown(window_(again), { key: 'ArrowRight', shiftKey: true }) // 10 px of 200
    fireEvent.click(again.getByRole('radio', { name: 'Stretch to fit' }))
    fireEvent.click(again.getByRole('button', { name: 'Apply' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(await screen.findByText('small-logo.png', {}, WAIT)).toBeInTheDocument()
    const settings = await save()
    expect(settings.letterhead).toEqual({
      logo_fit: 'stretch',
      logo_crop_left: 30,
      logo_crop_top: 25,
      logo_crop_right: 20,
      logo_crop_bottom: 25,
      logo_asset_id: 'a1',
    })
  })

  it('changes nothing when the logo popup is cancelled', async () => {
    await ready()
    const dialog = await openLogo()
    zoom(dialog, '200')
    fireEvent.click(dialog.getByRole('radio', { name: 'Stretch to fit' }))
    fireEvent.click(dialog.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
    // Opened again, it starts from the layout, not from what was dropped.
    const again = await openLogo()
    expect(again.getByRole('slider', { name: /Zoom/ })).toHaveValue('100')
    fireEvent.click(again.getByRole('button', { name: 'Apply' }))
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
  })

  it('shows a saved cut on the picture, and the whole picture again leaves nothing cut', async () => {
    layout = {
      ...layout,
      blocks: standard.map((b) =>
        b.type === 'letterhead' ? { ...b, settings: { logo_crop_left: 25, logo_crop_right: 25, logo_crop_top: 25, logo_crop_bottom: 25 } } : b,
      ),
    }
    await ready()
    expect(screen.getByTestId('logo-picture')).toHaveTextContent('Your company logo (from Branding)')
    const dialog = await openLogo()
    expect(dialog.getByRole('slider', { name: /Zoom/ })).toHaveValue('200')
    fireEvent.click(dialog.getByRole('button', { name: 'Show the whole picture' }))
    fireEvent.click(dialog.getByRole('button', { name: 'Apply' }))
    const settings = await save()
    expect(JSON.parse(JSON.stringify(settings.letterhead))).toEqual({})
  })

  it('says where to add a logo when the company has none', async () => {
    companyLogo = null
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Change logo' }))
    const dialog = within(await screen.findByRole('dialog', undefined, WAIT))
    expect(await dialog.findByText(/has no logo that can be printed/, undefined, WAIT)).toBeInTheDocument()
    expect(dialog.getByRole('button', { name: 'Choose another picture' })).toBeEnabled()
  })

  it('hides and reorders the item columns, between a fixed name and sum', async () => {
    await ready()
    const printed = () => Array.from(screen.getByTestId('column-order').children).map((li) => li.textContent)
    expect(printed()).toEqual(['Name', 'Description / serial', 'Amount', 'Days', 'Price', 'Discount', 'VAT', 'Sum'].map((n) => expect.stringContaining(n)))
    fireEvent.click(screen.getByRole('button', { name: 'Move Price left' }))
    expect(printed()[3]).toContain('Price')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Discount' }))
    const settings = await save()
    expect(settings.items_table).toEqual({
      column_order: ['description', 'amount', 'price', 'days', 'discount', 'vat'],
      hidden_columns: ['discount'],
    })
    // Neither name nor sum is offered.
    expect(screen.queryByRole('checkbox', { name: 'Name' })).toBeNull()
    expect(screen.queryByRole('checkbox', { name: 'Sum' })).toBeNull()
    expect(screen.getByText(/Invoices and credit notes always print/)).toBeInTheDocument()
  })

  it('moving a column back and showing it again leaves nothing to save', async () => {
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Move Days right' }))
    fireEvent.click(screen.getByRole('button', { name: 'Move Days left' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'VAT' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'VAT' }))
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
  })

  it('shows the columns an invoice cannot hide as ticked and locked, and says why', async () => {
    assignments = [{ doc_type: 'invoice', language: null, layout_id: 'l1' }]
    await ready()
    for (const name of ['Amount', 'Days', 'VAT']) {
      const box = screen.getByRole('checkbox', { name })
      expect(box).toBeChecked()
      expect(box).toBeDisabled()
    }
    expect(screen.getByRole('checkbox', { name: 'Price' })).toBeEnabled()
    expect(screen.getAllByText('always printed here')).toHaveLength(3)
  })

  it('offers a purchase order only the columns it has, and keeps the place of the others', async () => {
    assignments = [{ doc_type: 'purchase_order', language: null, layout_id: 'l1' }]
    await ready()
    for (const name of ['Days', 'Discount', 'Description']) expect(screen.queryByRole('checkbox', { name })).toBeNull()
    for (const name of ['Amount', 'Price']) expect(screen.getByRole('checkbox', { name })).toBeDisabled()
    // Price goes above Amount in one step: the absent Days between them is stepped over.
    fireEvent.click(screen.getByRole('button', { name: 'Move Price left' }))
    const settings = await save()
    expect(settings.items_table.column_order).toEqual(['description', 'price', 'days', 'amount', 'discount', 'vat'])
  })

  it('choosing the standard values again leaves nothing to save', async () => {
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Left' }))
    fireEvent.click(screen.getByRole('button', { name: 'Centre' }))
    fireEvent.change(screen.getByLabelText('Title size'), { target: { value: '18' } })
    fireEvent.change(screen.getByLabelText('Title size'), { target: { value: '' } })
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
  })

  it('links the blocks with preset texts to them, for someone who may change them', async () => {
    render(<DocumentsTab canEdit canEditTexts />)
    await screen.findByTestId('letter-canvas', undefined, WAIT)
    fireEvent.click(screen.getByRole('button', { name: 'Own text' }))
    // Added below the table: the standard page does not have it.
    expect(within(screen.getByTestId('zone-below')).getByTestId('block-custom_text')).toBeInTheDocument()
    for (const block of ['Introduction', 'Legal notes', 'Closing text', 'Own text']) {
      const link = screen.getByRole('link', { name: `Edit preset text of ${block} (new tab)` })
      expect(link).toHaveAttribute('href', '/settings/company/document-texts')
      expect(link).toHaveAttribute('target', '_blank')
    }
  })

  it('offers no link to someone who may not, and renders the preview again on return', async () => {
    await ready()
    expect(screen.queryByRole('link')).toBeNull()
    await waitFor(() => expect(sent('post', '/documents/letter/preview')).toHaveLength(1), WAIT)
    fireEvent.focus(window)
    await waitFor(() => expect(sent('post', '/documents/letter/preview')).toHaveLength(2), WAIT)
  })
})

describe('which documents use it', () => {
  const posts = () =>
    calls
      .filter((c) => c.method === 'post' && (c.path.endsWith('/use') || c.path.endsWith('/standard')))
      .map((c) => [c.path.endsWith('/use') ? 'use' : 'standard', c.body.doc_type, c.body.language])
  const pressed = (name: string) => screen.getByRole('button', { name }).getAttribute('aria-pressed')
  const add = (type: string) => fireEvent.change(screen.getByRole('combobox', { name: 'New document type' }), { target: { value: type } })
  const idle = () => waitFor(() => expect(screen.getByRole('button', { name: 'Quotes, German' })).toBeEnabled(), WAIT)

  it('a type nobody has is chosen in the list and gets both languages at once', async () => {
    await ready()
    expect(screen.queryByRole('button', { name: 'Another document type' })).toBeNull()
    add('quote')
    await screen.findByTestId('use-quote', undefined, WAIT)
    await idle()
    expect(posts()).toEqual([['use', 'quote', null]])
    expect(pressed('Quotes, German')).toBe('true')
    expect(pressed('Quotes, English')).toBe('true')
  })

  it('one language stays on, the other falls back, and × stops using the layout', async () => {
    assignments = [{ doc_type: 'quote', language: null, layout_id: 'l1' }]
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Quotes, English' }))
    await waitFor(() => expect(pressed('Quotes, English')).toBe('false'), WAIT)
    await idle()
    expect(posts()).toEqual([['use', 'quote', 'de'], ['standard', 'quote', null]])
    expect(screen.getByTestId('use-quote')).toHaveTextContent('English: standard page')

    fireEvent.click(screen.getByRole('button', { name: 'Quotes, German' }))
    expect(screen.getByRole('status')).toHaveTextContent('One language stays on')
    expect(posts()).toHaveLength(2)

    fireEvent.click(screen.getByRole('button', { name: 'Quotes, English' }))
    await waitFor(() => expect(pressed('Quotes, English')).toBe('true'), WAIT)
    await idle()
    // Both again is one assignment, and the German one goes.
    expect(posts().slice(2)).toEqual([['use', 'quote', null], ['standard', 'quote', 'de']])

    fireEvent.click(screen.getByRole('button', { name: 'Stop using it for Quotes' }))
    await waitFor(() => expect(screen.queryByTestId('use-quote')).toBeNull(), WAIT)
    expect(posts().at(-1)).toEqual(['standard', 'quote', null])
  })

  it('takes nothing from another layout until it is confirmed', async () => {
    others = [{ ...layout, id: 'l2', name: 'Their letter' }]
    assignments = [{ doc_type: 'quote', language: null, layout_id: 'l2' }]
    await ready()
    add('quote')
    expect(screen.getByTestId('use-new')).toHaveTextContent('Quotes now use “Their letter”')
    fireEvent.click(within(screen.getByTestId('use-new')).getByRole('button', { name: 'Quotes, German' }))
    expect(posts()).toEqual([])
    fireEvent.click(screen.getByRole('button', { name: 'Use this layout' }))
    await screen.findByTestId('use-quote', undefined, WAIT)
    // Only English is taken: German stays with the other layout.
    expect(posts()).toEqual([['use', 'quote', 'en']])
    expect(screen.getByTestId('use-quote')).toHaveTextContent('German: Their letter')
  })

  it('the plus button adds another document type, and a line can change its type', async () => {
    assignments = [{ doc_type: 'quote', language: null, layout_id: 'l1' }]
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Another document type' }))
    add('invoice')
    await screen.findByTestId('use-invoice', undefined, WAIT)
    await idle()
    expect(posts()).toEqual([['use', 'invoice', null]])

    fireEvent.change(screen.getByRole('combobox', { name: 'Document type, now Invoices' }), { target: { value: 'letter' } })
    await screen.findByTestId('use-letter', undefined, WAIT)
    await waitFor(() => expect(screen.queryByTestId('use-invoice')).toBeNull(), WAIT)
    expect(posts().slice(1)).toEqual([['use', 'letter', null], ['standard', 'invoice', null]])
  })

  it('takes a choice while changes are unsaved, and keeps them', async () => {
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Remove Signature' }))
    expect(screen.getByTestId('use-for')).toHaveTextContent('saved straight away')
    const read = () => calls.filter((c) => c.method === 'get' && c.path.startsWith('/documents/letter/layouts')).length
    const before = read()
    add('quote')
    await screen.findByTestId('use-quote', undefined, WAIT)
    await idle()
    expect(posts()).toEqual([['use', 'quote', null]])
    // The page being edited is still the edited one.
    expect(screen.queryByTestId('block-signature')).toBeNull()
    expect(screen.getByRole('button', { name: 'Save layout' })).toBeEnabled()
    expect(read()).toBe(before)
  })
})

describe('what the preview follows', () => {
  const last = () => sent('post', '/documents/letter/preview').at(-1)?.body
  const shows = (doc_type: string, language: string) =>
    waitFor(() => expect(last()).toMatchObject({ doc_type, language }), WAIT)
  const languageChoice = () => screen.queryByRole('combobox', { name: 'Preview language' })

  it('there is no choice of document, and one language needs none either', async () => {
    assignments = [{ doc_type: 'invoice', language: 'en', layout_id: 'l1' }]
    await ready()
    await shows('invoice', 'en')
    expect(screen.queryByRole('combobox', { name: 'Preview as' })).toBeNull()
    expect(languageChoice()).toBeNull()
  })

  it('both languages give the choice, right above the preview', async () => {
    assignments = [{ doc_type: 'quote', language: null, layout_id: 'l1' }]
    await ready()
    await shows('quote', 'de')
    const pane = within(screen.getByTestId('preview-pane'))
    fireEvent.change(pane.getByRole('combobox', { name: 'Preview language' }), { target: { value: 'en' } })
    await shows('quote', 'en')
    expect(pane.getByRole('combobox', { name: 'Head in the preview' })).toBeInTheDocument()
  })

  it('with several documents, the one picked in the list, until it is taken off', async () => {
    assignments = [
      { doc_type: 'quote', language: null, layout_id: 'l1' },
      { doc_type: 'invoice', language: 'de', layout_id: 'l1' },
    ]
    await ready()
    await shows('quote', 'de')
    const eye = (type: string) => screen.getByRole('button', { name: `Show ${type} in the preview` })
    expect(eye('Quotes')).toHaveAttribute('aria-pressed', 'true')
    fireEvent.click(eye('Invoices'))
    await shows('invoice', 'de')
    expect(eye('Invoices')).toHaveAttribute('aria-pressed', 'true')
    expect(languageChoice()).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Stop using it for Invoices' }))
    await shows('quote', 'de')
    await waitFor(() => expect(screen.queryByRole('button', { name: /in the preview$/ })).toBeNull(), WAIT)
  })
})

describe('document and call sheet layouts in one list', () => {
  const sheet = () => {
    const full = savedLayout()
    return { id: full.id, name: full.name, is_active: true, theme_id: null, theme_name: null, block_count: 3 }
  }
  const picker = () => screen.getByRole('combobox', { name: 'Layout' })

  it('lists both kinds and opens the editor each needs', async () => {
    sheets = [sheet()]
    render(<DocumentsTab canEdit sheetCatalog={api.catalog as never} />)
    await screen.findByTestId('letter-canvas', undefined, WAIT)
    const groups = Array.from(picker().querySelectorAll('optgroup')).map((g) => g.label)
    expect(groups).toEqual(['Documents', 'Call sheets'])
    fireEvent.change(picker(), { target: { value: `sheet:${sheet().id}` } })
    await screen.findByTestId('breadcrumb', undefined, WAIT)
    expect(screen.queryByTestId('letter-canvas')).toBeNull()
    expect(screen.getByTestId('use-for')).toHaveTextContent('when you create a call sheet')
    expect(screen.getByRole('button', { name: 'Discard changes' })).toBeDisabled()
    const name = screen.getByLabelText('Name') as HTMLInputElement
    fireEvent.change(name, { target: { value: 'Renamed' } })
    fireEvent.click(screen.getByRole('button', { name: 'Discard changes' }))
    expect(name.value).toBe(savedLayout().name)
  })

  it('an old address of the call sheet layouts opens on one', async () => {
    sheets = [sheet()]
    render(<DocumentsTab canEdit openCallSheets sheetCatalog={api.catalog as never} />)
    await screen.findByTestId('breadcrumb', undefined, WAIT)
    expect((picker() as HTMLSelectElement).value).toBe(`sheet:${sheet().id}`)
  })

  it('a new layout starts blank or as a copy of one', async () => {
    sheets = [sheet()]
    await ready()
    const start = (value: string) => {
      fireEvent.click(screen.getByRole('button', { name: 'New layout' }))
      fireEvent.change(screen.getByRole('combobox', { name: 'Start from' }), { target: { value } })
      fireEvent.click(screen.getByRole('button', { name: 'Create' }))
    }
    const created = async (path: string) => {
      await waitFor(() => expect(sent('post', path)).toHaveLength(1), WAIT)
      await waitFor(() => expect(screen.getByRole('button', { name: 'New layout' })).toBeEnabled(), WAIT)
      return sent('post', path)[0].body
    }
    start('copy:letter:l1')
    await created('/documents/letter/layouts/l1/duplicate')
    start(`copy:sheet:${sheet().id}`)
    await created(`/documents/layouts/${sheet().id}/duplicate`)
    start('new:sheet')
    expect(await created('/documents/layouts')).toEqual({ name: "New sheet layout", kind: 'sheet' })
  })
})

describe('moving between the zones, as a list', () => {
  it('puts a block moved up just before the table and one moved down before the footer', () => {
    const up = moveToZone(standard, 'd-totals', 'above')
    expect(zoneBlocks(up, 'above').at(-1)!.type).toBe('totals')
    const down = moveToZone(standard, 'd-intro_text', 'below')
    expect(down.at(-1)!.type).toBe('footer_columns')
    expect(zoneBlocks(down, 'below').at(-1)!.type).toBe('intro_text')
  })

  it('adds a missing block on the side of the table the standard page has it', () => {
    const without = standard.filter((b) => b.type !== 'intro_text' && b.type !== 'totals')
    expect(zoneBlocks(addBlock(without, standard, 'intro_text'), 'above').map((b) => b.type)).toContain('intro_text')
    expect(zoneBlocks(addBlock(without, standard, 'totals'), 'below').map((b) => b.type)).toContain('totals')
  })
})
