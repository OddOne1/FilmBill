import { describe, expect, it } from 'vitest'
import { cutOf, maxZoom, windowOf, zoomed, zoomOf } from '../logo-crop'

describe('the window on the logo', () => {
  it('is the stored cut of each side, and back', () => {
    const cut = { logo_crop_left: 70, logo_crop_top: 10, logo_crop_right: 5, logo_crop_bottom: 60 }
    expect(windowOf(cut)).toEqual({ x: 70, y: 10, width: 25, height: 30 })
    expect(cutOf(windowOf(cut))).toEqual(cut)
  })

  it('never stores more than nine tenths cut from two opposite sides', () => {
    // Both edges round up: 44.5 and 45.5 would together be 91.
    const cut = cutOf({ x: 44.5, y: 0, width: 10, height: 100 })
    expect((cut.logo_crop_left ?? 0) + (cut.logo_crop_right ?? 0)).toBe(90)
  })

  it('keeps its shape and middle when zoomed, and stays on the picture', () => {
    const start = { x: 20, y: 40, width: 40, height: 20 }
    expect(zoomOf(start)).toBe(250)
    expect(zoomed(start, 500)).toEqual({ x: 30, y: 45, width: 20, height: 10 })
    // At a corner it moves inwards as it grows.
    expect(zoomed({ x: 0, y: 80, width: 40, height: 20 }, 100)).toEqual({ x: 0, y: 50, width: 100, height: 50 })
    expect(maxZoom(start)).toBe(500)
  })
})
