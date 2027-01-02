import { afterEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import { PreviewPane, type PreviewSource } from '../preview-pane'

const source: PreviewSource = {
  preview: async () => ({ html: '<p>page</p>' }),
  previewPdf: async () => new Blob(),
}

/** The preview box is `width` pixels wide. */
function columnOf(width: number) {
  vi.stubGlobal(
    'ResizeObserver',
    class {
      constructor(private tell: (entries: unknown[]) => void) {}
      observe() {
        this.tell([{ contentRect: { width, height: 900 } }])
      }
      disconnect() {}
    },
  )
}

const scaleOfPage = async () => {
  const frame = (await screen.findByTitle('Sheet preview', undefined, { timeout: 3000 })) as HTMLIFrameElement
  let scale = 0
  await waitFor(() => {
    scale = Number(/scale\((.+)\)/.exec(frame.style.transform)?.[1])
    expect(scale).toBeGreaterThan(0)
  })
  return scale
}

const show = (maxScale?: number) =>
  render(<PreviewPane body={{} as never} sampleSize={5} showSampleSize={false} source={source} maxScale={maxScale} />)

afterEach(() => vi.unstubAllGlobals())

describe('how large the previewed page is', () => {
  // An A4 page with its margin is 847 px wide.
  it('is shrunk to a narrow column', async () => {
    columnOf(423.5)
    show(1.4)
    expect(await scaleOfPage()).toBeCloseTo(0.5)
  })

  it('stays at its printed size in a wide column unless it may grow', async () => {
    columnOf(1694)
    show()
    expect(await scaleOfPage()).toBe(1)
  })

  it('fills a wide column up to the limit it is given', async () => {
    columnOf(1016.4)
    show(1.4)
    expect(await scaleOfPage()).toBeCloseTo(1.2)
  })

  it('stops at that limit', async () => {
    columnOf(1694)
    show(1.4)
    expect(await scaleOfPage()).toBe(1.4)
  })
})
