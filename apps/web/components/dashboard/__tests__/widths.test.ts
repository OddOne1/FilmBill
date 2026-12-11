/**
 * The widths are real CSS. Tailwind writes only the classes it finds in the
 * files named in `tailwind.config.ts`; for a while the size classes sat in
 * `lib/`, outside that list, so the Size setting changed nothing on screen and
 * every test that looked at the class name stayed green. This builds the real
 * stylesheet from the real config and checks that each size's class is in it.
 */
import { describe, it, expect } from 'vitest'
import path from 'node:path'
import postcss from 'postcss'
import tailwind from 'tailwindcss'
import { SPAN } from '../widget-frame'

const root = path.resolve(__dirname, '../../..')

// The real config's own file list, minus the tests: a test file that quotes
// "md:col-span-2" is inside `components/` too and would put the class in the
// stylesheet by itself, which is exactly the leak this test exists to catch.
async function build(): Promise<string> {
  const { default: config } = await import('../../../tailwind.config')
  const content = (config.content as string[]).map((g) => path.join(root, g))
  const result = await postcss([
    tailwind({ ...config, content: [...content, '!' + path.join(root, '**/__tests__/**')] }),
  ]).process('@tailwind utilities;', { from: undefined })
  return result.css
}

describe('the size classes', () => {
  it.each(Object.entries(SPAN))('size %s (%s) is in the stylesheet Tailwind builds from the real config', async (_size, cls) => {
    const css = await build()
    const selector = '.' + cls.replace(':', '\\:')
    expect(css).toContain(selector)
  })

  it('the three sizes are three different widths', () => {
    expect(new Set(Object.values(SPAN)).size).toBe(3)
  })
})
