import type { LogoSettings } from './letter-ops'

/** What is kept of the logo picture, in percent of its width and height. */
export type CropWindow = { x: number; y: number; width: number; height: number }

/** Opposite sides may be cut off this much together, so a tenth stays. */
export const CROP_MAX = 90
export const WHOLE: CropWindow = { x: 0, y: 0, width: 100, height: 100 }

export function windowOf(settings: LogoSettings): CropWindow {
  const x = settings.logo_crop_left ?? 0
  const y = settings.logo_crop_top ?? 0
  return {
    x,
    y,
    width: 100 - x - (settings.logo_crop_right ?? 0),
    height: 100 - y - (settings.logo_crop_bottom ?? 0),
  }
}

const within = (value: number, max: number) => Math.min(Math.max(Math.round(value), 0), max)

/** The stored form: whole percent cut off each side, a side at 0 left out. */
export function cutOf({ x, y, width, height }: CropWindow): LogoSettings {
  const left = within(x, CROP_MAX)
  const top = within(y, CROP_MAX)
  return {
    logo_crop_left: left || undefined,
    logo_crop_top: top || undefined,
    logo_crop_right: within(100 - x - width, CROP_MAX - left) || undefined,
    logo_crop_bottom: within(100 - y - height, CROP_MAX - top) || undefined,
  }
}

/** 100 % while the window is as large as the picture allows. */
export function zoomOf({ width, height }: CropWindow): number {
  return Math.round(10000 / Math.max(width, height, 1))
}

/** Where zooming stops: the window's shorter side is then a tenth. */
export function maxZoom({ width, height }: CropWindow): number {
  const ratio = Math.min(width, height) / Math.max(width, height, 1)
  return Math.max(100, Math.floor(1000 * ratio))
}

/** The window made smaller or larger around its middle, its shape kept. */
export function zoomed(crop: CropWindow, percent: number): CropWindow {
  const scale = 10000 / Math.max(percent, 100) / Math.max(crop.width, crop.height, 1)
  const width = Math.min(crop.width * scale, 100)
  const height = Math.min(crop.height * scale, 100)
  return {
    x: Math.min(Math.max(crop.x + (crop.width - width) / 2, 0), 100 - width),
    y: Math.min(Math.max(crop.y + (crop.height - height) / 2, 0), 100 - height),
    width,
    height,
  }
}
