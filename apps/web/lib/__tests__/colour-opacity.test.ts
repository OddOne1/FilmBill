/**
 * `bg-status-error/10` and the like must produce CSS. Tailwind 3 writes nothing
 * for an opacity on a plain `var()` colour, silently, so error boxes lost their
 * tint while every test on class names stayed green. This builds the CSS from
 * the real config for every colour it defines.
 */
import { describe, it, expect } from 'vitest'
import postcss from 'postcss'
import tailwind from 'tailwindcss'
import config from '../../tailwind.config'

const colours = Object.entries(
  config.theme!.extend!.colors as Record<string, Record<string, string>>,
).flatMap(([group, shades]) =>
  Object.keys(shades).map((shade) => (shade === 'DEFAULT' ? group : `${group}-${shade}`)),
)

async function build(classes: string[], layers: string) {
  const result = await postcss([
    tailwind({ ...config, content: [{ raw: classes.join(' '), extension: 'html' }] }),
  ]).process(layers, { from: undefined })
  return result.css
}

describe('theme colours with an opacity', () => {
  it('writes a background for every colour with a modifier, in that strength', async () => {
    const css = await build(colours.map((c) => `bg-${c}/10`), '@tailwind utilities;')

    expect(colours.length).toBeGreaterThan(20)
    for (const colour of colours) {
      const rule = css.split(`.bg-${colour}\\/10 {`)[1]?.split('}')[0]
      expect(rule, colour).toContain('calc(0.1 * 100%)')
    }
  })

  it('leaves no placeholder behind in the base styles or a plain colour', async () => {
    const css = await build(colours.map((c) => `text-${c}`), '@tailwind base; @tailwind utilities;')

    expect(css).toContain('--border-primary')
    expect(css).not.toContain('<alpha-value>')
  })
})
