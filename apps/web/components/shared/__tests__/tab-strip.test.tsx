import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { TabStrip } from '../tab-strip'

const ITEMS = [
  { key: 'a', label: 'Alpha' },
  { key: 'b', label: 'Beta' },
  { key: 'c', label: 'Gamma' },
] as const

describe('TabStrip', () => {
  it('marks the selected tab and reports a choice', () => {
    const onChange = vi.fn()
    render(<TabStrip items={ITEMS} value="b" onChange={onChange} label="Letters" />)
    expect(screen.getByRole('tablist', { name: 'Letters' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Beta' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: 'Alpha' })).toHaveAttribute('aria-selected', 'false')
    fireEvent.click(screen.getByRole('tab', { name: 'Gamma' }))
    expect(onChange).toHaveBeenCalledWith('c')
  })

  it('scrolls the selected tab into view, on first draw and when the selection changes', () => {
    const scrolled: string[] = []
    const original = HTMLElement.prototype.scrollIntoView
    HTMLElement.prototype.scrollIntoView = function (this: HTMLElement) {
      scrolled.push(this.textContent ?? '')
    }
    try {
      const { rerender } = render(<TabStrip items={ITEMS} value="c" onChange={() => {}} label="Letters" />)
      expect(scrolled).toEqual(['Gamma'])
      rerender(<TabStrip items={ITEMS} value="a" onChange={() => {}} label="Letters" />)
      expect(scrolled).toEqual(['Gamma', 'Alpha'])
    } finally {
      HTMLElement.prototype.scrollIntoView = original
    }
  })

  it('never wraps: the row scrolls sideways instead', () => {
    render(<TabStrip items={ITEMS} value="a" onChange={() => {}} label="Letters" />)
    const cls = screen.getByRole('tablist').className
    expect(cls).toContain('overflow-x-auto')
    expect(cls).toContain('whitespace-nowrap')
  })
})
