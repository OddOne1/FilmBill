/**
 * Placing an added section on the page (2027-01-01): the sheet's own rows,
 * from the API's recorded answers, and the overlay's arrows, judged by the
 * layout they hand back. The rows' `data-row-id` / `data-block-id` in the
 * server's page are held by `test_documents_engine.py`.
 */
import * as React from 'react'
import { describe, expect, it } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { findBlock, walk, type Layout } from '@/components/design/layout-ops'
import type { Catalog } from '@/components/design/design-api'
import { fixtures as design } from '@/components/design/__tests__/api-stub'
import { fixtures } from './callsheet-stub'
import { addSection, gapsFor, isAdded, placeSection } from '../sheet-form-ops'
import { PlaceOverlay } from '../place-overlay'

const catalog = design.catalog as unknown as Catalog
const base = { page: fixtures.created.page, rows: fixtures.created.rows } as unknown as Layout
const added = () => addSection(base, catalog, 'custom_table', (n) => `Spalte ${n}`)
const ids = (layout: Layout) => walk(layout.rows).map((e) => e.block.id)

describe('an added section', () => {
  it('starts at the end of the page with column names in the person’s language', () => {
    const { layout, id } = added()
    const block = findBlock(layout, id)!.block
    expect(isAdded(block)).toBe(true)
    expect(layout.rows[layout.rows.length - 1].blocks[0].id).toBe(id)
    expect((block.settings.columns as any[]).map((c) => c.title)).toEqual(['Spalte 1', 'Spalte 2'])
    const { gaps, current } = gapsFor(layout, id)
    expect(current).toBe(gaps.length - 1)
  })

  it('goes between the sections of a day, and the layout’s own sections keep their order', () => {
    const { layout, id } = added()
    const times = 'kt-2026-07-14'
    const { gaps } = gapsFor(layout, id)
    const inDay = gaps.find((g) => g.parentId === 'day-2026-07-14' && g.rowIndex === 1)!
    const moved = placeSection(layout, id, inDay)
    const day = findBlock(moved, 'day-2026-07-14')!.block
    expect(day.rows![0].blocks[0].id).toBe(times)
    expect(day.rows![1].blocks[0].id).toBe(id)
    expect(ids(moved).filter((i) => i !== id)).toEqual(ids(base))
    // And it knows where it is now.
    const after = gapsFor(moved, id)
    expect(after.gaps[after.current]).toMatchObject({ parentId: 'day-2026-07-14', rowIndex: 1 })
  })

  it('can go to every place on the page and back to where it was', () => {
    const { layout, id } = added()
    const { gaps } = gapsFor(layout, id)
    gaps.forEach((gap, i) => {
      const moved = placeSection(layout, id, gap)
      expect(gapsFor(moved, id).current).toBe(i)
      expect(ids(moved).filter((x) => x !== id)).toEqual(ids(base))
    })
  })
})

describe('the handle on the preview', () => {
  /** A stand-in for the server's page: the elements the overlay measures. */
  function pageFor(layout: Layout) {
    const doc = document.implementation.createHTMLDocument('page')
    for (const entry of walk(layout.rows)) {
      const section = doc.createElement('section')
      section.setAttribute('data-block-id', entry.block.id)
      doc.body.appendChild(section)
    }
    return { doc, scale: 1, box: document.createElement('div') }
  }

  function Harness({ start, onLayout }: { start: Layout; onLayout: (l: Layout) => void }) {
    const [layout, setLayout] = React.useState(start)
    const seen = React.useRef<Set<string> | null>(null)
    React.useEffect(() => {
      onLayout(layout)
    }, [layout, onLayout])
    return <PlaceOverlay page={pageFor(layout)} layout={layout} onChange={(change) => setLayout(change)} seen={seen} />
  }

  it('is on the added section only, and the arrows move it one place', () => {
    const { layout, id } = added()
    let latest = layout
    render(<Harness start={layout} onLayout={(l) => (latest = l)} />)
    expect(screen.getAllByTestId(/^place-(?!overlay|line)/).map((e) => e.getAttribute('data-testid'))).toEqual([`place-${id}`])
    const down = screen.getByRole('button', { name: /down/i }) as HTMLButtonElement
    expect(down.disabled).toBe(true)
    expect(down.title).toBeTruthy()
    const before = gapsFor(layout, id).current
    fireEvent.click(screen.getByRole('button', { name: /up/i }))
    expect(gapsFor(latest, id).current).toBe(before - 1)
    fireEvent.click(screen.getByRole('button', { name: /down/i }))
    expect(gapsFor(latest, id).current).toBe(before)
  })
})
