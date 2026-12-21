import { describe, it, expect, vi } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import { Button } from '../ui/button'

describe('Button component', () => {
  it('renders with text', () => {
    render(<Button>Click me</Button>)
    expect(screen.getByRole('button', { name: 'Click me' })).toBeInTheDocument()
  })

  it('primary variant has correct classes', () => {
    render(<Button variant="primary">Primary</Button>)
    const button = screen.getByRole('button')
    expect(button.className).toContain('bg-accent')
  })

  it('ghost variant has correct classes', () => {
    render(<Button variant="ghost">Ghost</Button>)
    const button = screen.getByRole('button')
    expect(button.className).toContain('text-text-secondary')
  })

  it('loading state shows spinner and disables button', () => {
    render(<Button loading>Submit</Button>)
    const button = screen.getByRole('button')
    expect(button).toBeDisabled()
    // Spinner icon (Loader2) should be present as an SVG
    expect(button.querySelector('svg')).toBeInTheDocument()
  })

  it('disabled prop disables the button', () => {
    render(<Button disabled>Disabled</Button>)
    expect(screen.getByRole('button')).toBeDisabled()
  })

  it('click handler fires when not disabled', () => {
    const handleClick = vi.fn()
    render(<Button onClick={handleClick}>Click</Button>)
    fireEvent.click(screen.getByRole('button'))
    expect(handleClick).toHaveBeenCalledOnce()
  })

  it('click handler does not fire when disabled', () => {
    const handleClick = vi.fn()
    render(<Button disabled onClick={handleClick}>Click</Button>)
    fireEvent.click(screen.getByRole('button'))
    expect(handleClick).not.toHaveBeenCalled()
  })

  it('is a thumb tall on a phone for every size, and the desktop size is unchanged', () => {
    render(
      <>
        <Button size="sm">Small</Button>
        <Button size="md">Medium</Button>
        <Button size="lg">Large</Button>
      </>,
    )
    const cls = (name: string) => screen.getByRole('button', { name }).className.split(/\s+/)
    expect(cls('Small')).toEqual(expect.arrayContaining(['h-8', 'max-md:h-10']))
    expect(cls('Medium')).toEqual(expect.arrayContaining(['h-9', 'max-md:h-11']))
    expect(cls('Large')).toContain('h-11')
  })
})
