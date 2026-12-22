/**
 * The Themes tab (D1 part 3): what is edited is what the preview is asked
 * to render, inline, before anything is saved — and saving sends it.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { clone, fixtures, last, makeStub, SERVER_HTML } from './api-stub'

const holder = vi.hoisted(() => ({ api: null as unknown as Record<string, (...args: unknown[]) => unknown> }))
vi.mock('@/lib/api', () => ({
  api: new Proxy({}, { get: (_t, key: string) => (...args: unknown[]) => holder.api[key](...args) }),
}))

import { ThemesTab } from '../themes-tab'

let stub: ReturnType<typeof makeStub>
beforeEach(() => {
  stub = makeStub()
  holder.api = stub.api as never
})

const WAIT = { timeout: 3000 }

async function ready() {
  await waitFor(() => expect((screen.getByTitle('Sheet preview') as HTMLIFrameElement).getAttribute('srcdoc')).toBe(SERVER_HTML), WAIT)
}

describe('editing a theme', () => {
  it('sends the new accent colour and text sizes to the preview, inline, unsaved', async () => {
    render(<ThemesTab catalog={clone(fixtures.catalog) as never} canEdit />)
    await ready()
    fireEvent.change(screen.getByLabelText('Accent'), { target: { value: '#E11D48' } })
    fireEvent.change(screen.getByLabelText('H1 size'), { target: { value: '22' } })
    fireEvent.change(screen.getByLabelText('P1 size'), { target: { value: '10' } })
    fireEvent.change(screen.getByLabelText('Heading font'), { target: { value: 'lora' } })
    await waitFor(() => {
      const theme = last(stub.calls.previews).theme
      expect(theme.palette.accent).toBe('#E11D48')
      expect(theme.text_styles.h1.size_pt).toBe(22)
      expect(theme.text_styles.p1.size_pt).toBe(10)
      expect(theme.fonts.heading).toBe('lora')
    }, WAIT)
    // The quick sample in the table follows too.
    expect(screen.getByTestId('sample-h1')).toHaveStyle({ fontSize: '22pt' })
    expect(stub.calls.patches).toHaveLength(0)
    expect(screen.getByText('Unsaved changes')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Save theme' }))
    await waitFor(() => expect(stub.calls.patches).toHaveLength(1), WAIT)
    const sent = stub.calls.patches[0].body
    expect(sent.palette.accent).toBe('#E11D48')
    expect(sent.text_styles.h1.size_pt).toBe(22)
  })

  it('a text style may take a palette colour or its own hex', async () => {
    render(<ThemesTab catalog={clone(fixtures.catalog) as never} canEdit />)
    await ready()
    fireEvent.change(screen.getByLabelText('H2 colour'), { target: { value: 'custom' } })
    fireEvent.change(screen.getByLabelText('H2 colour hex'), { target: { value: '#123456' } })
    await waitFor(() => expect(last(stub.calls.previews).theme.text_styles.h2.color).toBe('#123456'), WAIT)
  })

  it('without design.edit nothing can be changed, and it says why', async () => {
    render(<ThemesTab catalog={clone(fixtures.catalog) as never} canEdit={false} />)
    await ready()
    expect(screen.getByLabelText('Accent')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Save theme' })).not.toBeInTheDocument()
    expect(screen.getByText(/changing designs needs the design editing permission/)).toBeInTheDocument()
  })
})

describe('a favourite theme per document type', () => {
  it('is set and cleared at once, without saving the theme', async () => {
    render(<ThemesTab catalog={clone(fixtures.catalog) as never} canEdit />)
    await ready()
    fireEvent.click(screen.getByRole('checkbox', { name: 'Invoices' }))
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Invoices' })).toBeChecked(), WAIT)
    fireEvent.click(screen.getByRole('checkbox', { name: 'Invoices' }))
    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Invoices' })).not.toBeChecked(), WAIT)
    expect(stub.calls.favourites.map((c) => [c.path.split('/').pop(), c.body.doc_type])).toEqual([
      ['favourite', 'invoice'],
      ['clear', 'invoice'],
    ])
    expect(stub.calls.patches).toHaveLength(0)
  })
})
