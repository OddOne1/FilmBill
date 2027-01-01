/**
 * The sheet layout editor (D1 part 3), driven the way a person drives it and
 * judged by what it SENDS: the preview request, the check request, the PDF
 * request. The answers are the API's real ones (see api-stub.ts).
 *
 * Readiness is gated on the fetched values — the first preview request, the
 * server's HTML in the frame — never on static chrome (CI-fix, rule 17b).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { clone, fixtures, last, makeStub, savedLayout, SERVER_HTML } from './api-stub'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown> }))
vi.mock('@/lib/api', () => ({
  api: new Proxy(
    {},
    { get: (_target, key: string) => (...args: unknown[]) => holder.api[key](...args) },
  ),
}))

import { LayoutEditor } from '../layout-editor'

type Stub = ReturnType<typeof makeStub>
let stub: Stub

beforeEach(() => {
  stub = makeStub()
  holder.api = stub.api as never
})
afterEach(() => {
  vi.restoreAllMocks()
})

const WAIT = { timeout: 3000 }

function renderEditor({ canEdit = true, layout = savedLayout() } = {}) {
  const onSaved = vi.fn()
  const view = render(
    <LayoutEditor saved={layout} catalog={clone(fixtures.catalog) as never} themes={[]} canEdit={canEdit} onSaved={onSaved} />,
  )
  return { ...view, onSaved }
}

/** The editor is ready once the server's page is in the frame. */
async function ready() {
  await waitFor(() => {
    const frame = screen.getByTitle('Sheet preview') as HTMLIFrameElement
    expect(frame.getAttribute('srcdoc')).toBe(SERVER_HTML)
  }, WAIT)
}

const ids = (body: { rows: { blocks: { id: string }[] }[] }) => body.rows.map((r) => r.blocks.map((b) => b.id))

function block(id: string) {
  return document.querySelector(`[data-testid="canvas-block"][data-block-id="${id}"]`) as HTMLElement
}

function dropZone(target: object) {
  const json = JSON.stringify(target)
  const zone = Array.from(document.querySelectorAll('[data-testid="drop-zone"]')).find((z) => z.getAttribute('data-drop') === json)
  if (!zone) throw new Error(`no drop zone ${json}`)
  return zone as HTMLElement
}

function drag(id: string, target: object) {
  fireEvent.dragStart(block(id))
  fireEvent.dragOver(dropZone(target))
  fireEvent.drop(dropZone(target))
}

describe('the preview', () => {
  it('shows the HTML the server rendered, in a frame that runs nothing', async () => {
    renderEditor()
    await ready()
    const frame = screen.getByTitle('Sheet preview') as HTMLIFrameElement
    // `sandbox=""`: no scripts, no forms, no same-origin.
    expect(frame.getAttribute('sandbox')).toBe('')
    // What was asked for is the layout on screen, unsaved, with the sample size.
    const body = last(stub.calls.previews)
    expect(ids(body)).toEqual([['hdr'], ['crew'], ['notes']])
    expect(body.sample_size).toBe(10)
  })

  it('asks again with another sample size when it is changed', async () => {
    renderEditor()
    await ready()
    fireEvent.change(screen.getByLabelText('Sample rows'), { target: { value: '40' } })
    await waitFor(() => expect(last(stub.calls.previews).sample_size).toBe(40), WAIT)
  })

  it('keeps the last good page and says why while a render fails', async () => {
    renderEditor()
    await ready()
    stub.api.post.mockImplementation(async (path: string) => {
      if (path === '/documents/preview') throw Object.assign(new Error('x'), { status: 422, detail: 'Your layout has a block the engine refused.' })
      return clone(fixtures.checks.good)
    })
    fireEvent.change(screen.getByLabelText('Sample rows'), { target: { value: '5' } })
    expect(await screen.findByText('Your layout has a block the engine refused.', {}, WAIT)).toBeInTheDocument()
    expect((screen.getByTitle('Sheet preview') as HTMLIFrameElement).getAttribute('srcdoc')).toBe(SERVER_HTML)
  })

  it('Render PDF preview sends the same request to the PDF route and opens the file', async () => {
    const target = { location: { href: '' }, close: vi.fn() }
    vi.spyOn(window, 'open').mockReturnValue(target as never)
    const createObjectURL = vi.fn(() => 'blob:sheet-preview')
    Object.defineProperty(URL, 'createObjectURL', { value: createObjectURL, configurable: true })
    renderEditor()
    await ready()
    fireEvent.click(screen.getByRole('button', { name: /Render PDF preview/ }))
    await waitFor(() => expect(target.location.href).toBe('blob:sheet-preview'), WAIT)
    expect(stub.calls.pdfs).toHaveLength(1)
    expect(stub.calls.pdfs[0]).toEqual(last(stub.calls.previews))
    expect(screen.getByText(/Page breaks are exact only in the PDF preview/)).toBeInTheDocument()
  })
})

describe('rule R1 at the drop', () => {
  it('refuses the contacts table beside the header with the engine’s sentence and leaves the page as it was', async () => {
    renderEditor()
    await ready()
    const before = stub.calls.previews.length
    drag('crew', { kind: 'inRow', parentId: null, rowIndex: 0, index: 1 })
    const refusal = await screen.findByTestId('refusal', {}, WAIT)
    expect(refusal).toHaveTextContent(fixtures.checks.r1.problems[0].message)
    // The candidate was asked about…
    expect(ids(last(stub.calls.checks))).toEqual([['hdr', 'crew'], ['notes']])
    // …and not applied: the canvas still has three rows, nothing new previewed.
    expect(screen.getAllByTestId('canvas-row')).toHaveLength(3)
    await new Promise((r) => setTimeout(r, 600))
    expect(stub.calls.previews.slice(before).every((b) => ids(b).length === 3)).toBe(true)
    expect(screen.getByTestId('dirty-mark')).toHaveTextContent('All changes saved')
  })
})

describe('a drag and the keyboard', () => {
  async function moveNotesUpBy(how: 'drag' | 'keyboard') {
    const view = renderEditor()
    await ready()
    if (how === 'drag') {
      drag('notes', { kind: 'newRow', parentId: null, rowIndex: 1 })
    } else {
      fireEvent.click(block('notes'))
      fireEvent.click(within(screen.getByTestId('block-settings')).getByRole('button', { name: /^Move up/ }))
    }
    await waitFor(() => expect(ids(last(stub.calls.previews))).toEqual([['hdr'], ['notes'], ['crew']]), WAIT)
    const body = last(stub.calls.previews)
    view.unmount()
    // Row ids are made fresh by a move; everything else must be identical.
    return body.rows.map((r: { blocks: unknown[] }) => r.blocks)
  }

  it('produce the same layout JSON', async () => {
    const dragged = await moveNotesUpBy('drag')
    stub = makeStub()
    holder.api = stub.api as never
    const keyed = await moveNotesUpBy('keyboard')
    expect(keyed).toEqual(dragged)
  })

  it('a button that cannot move says why', async () => {
    renderEditor()
    await ready()
    fireEvent.click(block('notes'))
    const down = within(screen.getByTestId('block-settings')).getByRole('button', { name: /^Move down/ })
    expect(down).toBeDisabled()
    expect(down).toHaveAttribute('title', 'This block is already at the bottom.')
  })
})

describe('the selected block', () => {
  it('a width change is checked and previewed in the new unit', async () => {
    renderEditor()
    await ready()
    fireEvent.click(block('hdr'))
    fireEvent.change(screen.getByLabelText('Width unit'), { target: { value: 'mm' } })
    await waitFor(() => expect(last(stub.calls.previews).rows[0].blocks[0].width).toEqual({ unit: 'mm', value: 186 }), WAIT)
    fireEvent.click(screen.getByRole('button', { name: /^Narrower/ }))
    await waitFor(() => expect(last(stub.calls.previews).rows[0].blocks[0].width).toEqual({ unit: 'mm', value: 181 }), WAIT)
    expect(last(stub.calls.checks).rows[0].blocks[0].width).toEqual({ unit: 'mm', value: 181 })
  })

  it('an edited title is marked and kept; Reset to automatic brings the automatic one back', async () => {
    renderEditor()
    await ready()
    fireEvent.click(block('crew'))
    expect(screen.getByTestId('title-source')).toHaveTextContent('Automatic')
    fireEvent.change(screen.getByLabelText('Block title'), { target: { value: 'Crew list' } })
    expect(screen.getByTestId('title-source')).toHaveTextContent('Edited')
    await waitFor(() => expect(last(stub.calls.previews).rows[1].blocks[0].title).toEqual({ text: 'Crew list', source: 'manual' }), WAIT)
    fireEvent.click(screen.getByRole('button', { name: 'Reset to automatic' }))
    expect(screen.getByTestId('title-source')).toHaveTextContent('Automatic')
    await waitFor(() => expect(last(stub.calls.previews).rows[1].blocks[0].title).toEqual({ text: 'Contacts', source: 'auto' }), WAIT)
  })

  it('a colour override is one of the four, sent as the palette token chosen', async () => {
    renderEditor()
    await ready()
    fireEvent.click(block('hdr'))
    fireEvent.change(screen.getByLabelText('Header background'), { target: { value: 'accent' } })
    await waitFor(() => expect(last(stub.calls.previews).rows[0].blocks[0].style.header_background).toBe('accent'), WAIT)
  })

  it('saves the layout on screen with the version it started from', async () => {
    const { onSaved } = renderEditor()
    await ready()
    fireEvent.click(block('crew'))
    fireEvent.change(screen.getByLabelText('Block title'), { target: { value: 'Crew list' } })
    expect(screen.getByTestId('dirty-mark')).toHaveTextContent('Unsaved changes')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save layout' }))
    })
    await waitFor(() => expect(onSaved).toHaveBeenCalled(), WAIT)
    const saved = last(stub.calls.patches)
    expect(saved.path).toBe(`/documents/layouts/${savedLayout().id}`)
    expect(saved.body.expected_version).toBe(3)
    expect(saved.body.rows[1].blocks[0].title).toEqual({ text: 'Crew list', source: 'manual' })
  })
})

describe('adding a block', () => {
  it('is a button under the page, and the preview is asked with the new block', async () => {
    renderEditor()
    await ready()
    const add = screen.getByRole('group', { name: 'Blocks' })
    await act(async () => {
      fireEvent.click(within(add).getByRole('button', { name: /Free text/ }))
    })
    await waitFor(() => expect(last(stub.calls.previews).rows).toHaveLength(4), WAIT)
    expect(screen.getByTestId('dirty-mark')).toHaveTextContent('Unsaved changes')
  })
})

describe('without design.edit', () => {
  it('shows everything, changes nothing, and says why', async () => {
    renderEditor({ canEdit: false })
    await ready()
    expect(screen.getByText(/changing designs needs the design editing permission/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save layout' })).not.toBeInTheDocument()
    expect(screen.queryByRole('group', { name: 'Blocks' })).not.toBeInTheDocument()
    expect(screen.queryAllByTestId('drop-zone')).toHaveLength(0)
    expect(block('crew')).toHaveAttribute('draggable', 'false')
    fireEvent.click(block('crew'))
    expect(screen.getByLabelText('Block title')).toBeDisabled()
    expect(screen.queryByRole('button', { name: /^Move up/ })).not.toBeInTheDocument()
    // The preview is still the server's.
    expect((screen.getByTitle('Sheet preview') as HTMLIFrameElement).getAttribute('srcdoc')).toBe(SERVER_HTML)
  })
})
