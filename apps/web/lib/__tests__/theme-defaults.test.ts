/**
 * Look B defaults: Night (dark) and Sand and navy (light).
 *
 * What is under test is the *data* in app/globals.css (the token values the
 * browser really applies) against the values the Branding editor falls back to
 * (DEFAULT_*_TOKENS), plus the readability of the pairs people actually read.
 * The CSS is parsed into a token map and the numbers are checked; nothing here
 * asserts on source text.
 */
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { DEFAULT_DARK_TOKENS, DEFAULT_LIGHT_TOKENS } from '../color-utils'

const css = readFileSync(join(__dirname, '../../app/globals.css'), 'utf8')

/** Token map of the first rule whose selector list contains `selector`. */
function tokensOf(selector: string): Record<string, string> {
  const re = /([^{}]+)\{([^{}]*)\}/g
  let m: RegExpExecArray | null
  while ((m = re.exec(css))) {
    const selectors = m[1].replace(/\/\*[\s\S]*?\*\//g, '').split(',').map((s) => s.trim())
    if (!selectors.includes(selector)) continue
    const out: Record<string, string> = {}
    const body = m[2].replace(/\/\*[\s\S]*?\*\//g, '')
    for (const d of Array.from(body.matchAll(/(--[\w-]+)\s*:\s*([^;]+);/g))) out[d[1]] = d[2].trim()
    if (Object.keys(out).length) return out
  }
  throw new Error(`no token rule for ${selector}`)
}

const dark = tokensOf('[data-theme="dark"]')
const light = tokensOf('[data-theme="light"]')

function lum(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
  const [r, g, b] = c.map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}
function contrast(a: string, b: string): number {
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x)
  return (hi + 0.05) / (lo + 0.05)
}

describe.each([
  ['Night (dark)', dark, DEFAULT_DARK_TOKENS],
  ['Sand and navy (light)', light, DEFAULT_LIGHT_TOKENS],
] as const)('%s', (_name, t, d) => {
  it('CSS values equal the Branding editor defaults', () => {
    expect(t['--bg-primary']).toBe(d.bgPrimary)
    expect(t['--bg-secondary']).toBe(d.bgSecondary)
    expect(t['--text-primary']).toBe(d.textPrimary)
    expect(t['--text-secondary']).toBe(d.textSecondary)
    expect(t['--border-primary']).toBe(d.borderPrimary)
    expect(t['--accent']).toBe(d.accent)
    expect(t['--accent-foreground']).toBe(d.accentForeground)
  })

  it('body and secondary text are readable on page and cards (AA, 4.5:1)', () => {
    for (const bg of ['--bg-primary', '--bg-secondary', '--bg-tertiary']) {
      expect(contrast(t['--text-primary'], t[bg])).toBeGreaterThanOrEqual(4.5)
      expect(contrast(t['--text-secondary'], t[bg])).toBeGreaterThanOrEqual(4.5)
    }
  })

  it('hint text and the button label stay readable', () => {
    expect(contrast(t['--text-tertiary'], t['--bg-secondary'])).toBeGreaterThanOrEqual(4)
    expect(contrast(t['--text-tertiary'], t['--bg-primary'])).toBeGreaterThanOrEqual(3.5)
    expect(contrast(t['--accent-foreground'], t['--accent'])).toBeGreaterThanOrEqual(4.5)
  })

  it('status colours keep their meaning and are readable on a card', () => {
    for (const k of ['success', 'warning', 'error', 'info', 'draft']) {
      expect(contrast(t[`--status-${k}`], t['--bg-secondary'])).toBeGreaterThanOrEqual(4.5)
    }
  })
})

describe('shape tokens', () => {
  const root = tokensOf(':root')
  it('defines a radius scale and a pill button radius used by every theme', () => {
    for (const k of ['xs', 'sm', 'md', 'lg', 'xl', '2xl', 'btn']) {
      expect(root[`--radius-${k}`]).toMatch(/^\d+px$/)
    }
    expect(parseInt(root['--radius-btn'], 10)).toBeGreaterThanOrEqual(999)
    expect(parseInt(root['--radius-md'], 10)).toBeGreaterThan(parseInt(root['--radius-sm'], 10))
  })
})
