import { render } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { CodeText } from '../code-text'

describe('CodeText', () => {
  it('turns text between backticks into code elements', () => {
    const { container } = render(
      <p>
        <CodeText text="Columns `sku`, `name` and more" />
      </p>,
    )
    const codes = Array.from(container.querySelectorAll('code')).map((node) => node.textContent)
    expect(codes).toEqual(['sku', 'name'])
    expect(container.textContent).toBe('Columns sku, name and more')
  })

  it('prints an unmatched backtick literally', () => {
    const { container } = render(
      <p>
        <CodeText text="a ` b" />
      </p>,
    )
    expect(container.querySelectorAll('code')).toHaveLength(0)
    expect(container.textContent).toBe('a ` b')
  })
})
