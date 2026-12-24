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

beforeEach(() => {
  calls = []
  assignments = []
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
      if (path.startsWith('/documents/letter/layouts')) return { layouts: [layout] }
      if (path === '/documents/letter/assignments') return { assignments }
      if (path.startsWith('/documents/themes')) return { themes: [] }
      if (path === '/documents/assets') {
        return { assets: [{ id: 'a1', original_name: 'small-logo.png', width: 200, height: 100, used_by: [], url: null }] }
      }
      throw new Error(`unexpected GET ${path}`)
    }),
    post: vi.fn(async (path: string, body?: any) => {
      record('post', path, body)
      if (path === '/documents/letter/preview') return { html: '<p>page</p>', warnings: [] }
      if (path === '/documents/letter/layouts/l1/use') {
        assignments = [{ doc_type: body.doc_type, language: body.language, layout_id: 'l1' }]
        return layout
      }
      if (path === '/documents/letter/assignments/standard') {
        assignments = []
        return { assignments }
      }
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
    // A quote can do without payment information; an invoice cannot.
    expect(screen.getByRole('button', { name: 'Remove Payment information' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Preview as'), { target: { value: 'invoice' } })
    expect(screen.queryByRole('button', { name: 'Remove Payment information' })).toBeNull()
  })

  it('previews the compact head when it is chosen', async () => {
    await ready()
    fireEvent.change(screen.getByLabelText('Head in the preview'), { target: { value: 'compact' } })
    await waitFor(() => expect(sent('post', '/documents/letter/preview').at(-1)!.body.head_style).toBe('compact'), WAIT)
  })

  it('previews the unsaved page as the chosen document', async () => {
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Remove Signature' }))
    fireEvent.change(screen.getByLabelText('Preview as'), { target: { value: 'invoice' } })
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

  it('saves how the logo fills its box, what is cut off and which picture it is', async () => {
    await ready()
    fireEvent.click(screen.getByRole('radio', { name: 'Stretch to fit' }))
    fireEvent.change(screen.getByRole('slider', { name: 'Cut off on the left' }), { target: { value: '20' } })
    fireEvent.click(screen.getByRole('button', { name: 'Choose another picture' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Choose' }, WAIT))
    expect(await screen.findByText('small-logo.png', {}, WAIT)).toBeInTheDocument()
    const settings = await save()
    expect(settings.letterhead).toEqual({ logo_fit: 'stretch', logo_crop_left: 20, logo_asset_id: 'a1' })
  })

  it('going back to the company logo, scaled and uncut, leaves nothing to save', async () => {
    await ready()
    expect(screen.getByTestId('logo-picture')).toHaveTextContent('Your company logo (from Branding)')
    fireEvent.click(screen.getByRole('radio', { name: 'Stretch to fit' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Scale to fit' }))
    fireEvent.change(screen.getByRole('slider', { name: 'Cut off at the top' }), { target: { value: '10' } })
    fireEvent.change(screen.getByRole('slider', { name: 'Cut off at the top' }), { target: { value: '0' } })
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
  })

  it('hides and reorders the item columns, between a fixed name and sum', async () => {
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Move Price up' }))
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
    fireEvent.click(screen.getByRole('button', { name: 'Move Days down' }))
    fireEvent.click(screen.getByRole('button', { name: 'Move Days up' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'VAT' }))
    fireEvent.click(screen.getByRole('checkbox', { name: 'VAT' }))
    expect(screen.getByText('Nothing to save')).toBeInTheDocument()
  })

  it('shows the columns an invoice cannot hide as ticked and locked, and says why', async () => {
    await ready()
    fireEvent.change(screen.getByLabelText('Preview as'), { target: { value: 'invoice' } })
    for (const name of ['Amount', 'Days', 'VAT']) {
      const box = screen.getByRole('checkbox', { name })
      expect(box).toBeChecked()
      expect(box).toBeDisabled()
    }
    expect(screen.getByRole('checkbox', { name: 'Price' })).toBeEnabled()
    expect(screen.getAllByText('always printed here')).toHaveLength(3)
  })

  it('offers a purchase order only the columns it has, and keeps the place of the others', async () => {
    await ready()
    fireEvent.change(screen.getByLabelText('Preview as'), { target: { value: 'purchase_order' } })
    for (const name of ['Days', 'Discount', 'Description']) expect(screen.queryByRole('checkbox', { name })).toBeNull()
    for (const name of ['Amount', 'Price']) expect(screen.getByRole('checkbox', { name })).toBeDisabled()
    // Price goes above Amount in one step: the absent Days between them is stepped over.
    fireEvent.click(screen.getByRole('button', { name: 'Move Price up' }))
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
  it('chooses the layout for a type and goes back to the standard page', async () => {
    await ready()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Quotes, German' }))
    await waitFor(() =>
      expect(sent('post', '/documents/letter/layouts/l1/use')[0]?.body).toEqual({ doc_type: 'quote', language: 'de' }),
    )
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Quotes, German' })).toBeChecked(), WAIT)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Quotes, German' }))
    await waitFor(() =>
      expect(sent('post', '/documents/letter/assignments/standard')[0]?.body).toEqual({
        doc_type: 'quote',
        language: 'de',
      }),
    )
  })

  it('waits for unsaved changes, and says so', async () => {
    await ready()
    fireEvent.click(screen.getByRole('button', { name: 'Remove Signature' }))
    expect(screen.getByRole('checkbox', { name: 'Invoices, Both languages' })).toBeDisabled()
    expect(within(screen.getByTestId('use-for')).getByText(/Save or discard your changes/)).toBeInTheDocument()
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
