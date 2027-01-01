import * as React from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { formatTyped, readTime, TimeInput } from '../time-input'

describe('formatTyped', () => {
  it.each([
    ['0930', '09:30'], ['1435', '14:35'], ['930', '09:30'], ['9', '09:'], ['14', '14:'], ['1', '1'],
    ['25', '02:5'], ['8:', '08:'], ['8.15', '08:15'], ['09::', '09:'], ['00', '00:'], ['ab', ''],
  ])('%s → %s', (typed, shown) => {
    expect(formatTyped(typed)).toBe(shown)
  })
})

describe('readTime', () => {
  it.each([['', ''], ['14', '14:00'], ['14:', '14:00'], ['9:05', '09:05'], ['09:3', null], ['24:00', null]])(
    '%s → %s',
    (text, time) => {
      expect(readTime(text as string)).toBe(time)
    },
  )
})

function field(value = '') {
  const onCommit = vi.fn()
  const view = render(
    <>
      <TimeInput aria-label="Start" value={value} onCommit={onCommit} />
      <button type="button">elsewhere</button>
    </>,
  )
  return { onCommit, view, input: screen.getByLabelText('Start') as HTMLInputElement }
}

describe('TimeInput', () => {
  it('the hours carry on into the minutes, and nothing saves before the field is left', async () => {
    const user = userEvent.setup()
    const { input, onCommit } = field()
    await user.click(input)
    await user.keyboard('14')
    expect(input).toHaveValue('14:')
    await user.keyboard('35')
    expect(input).toHaveValue('14:35')
    expect(input).toHaveFocus()
    expect(onCommit).not.toHaveBeenCalled()
    await user.tab()
    expect(onCommit).toHaveBeenCalledTimes(1)
    expect(onCommit).toHaveBeenCalledWith('14:35')
  })

  it('entering a filled field and typing replaces the time; Enter saves it', async () => {
    const user = userEvent.setup()
    const { input, onCommit } = field('06:00')
    await user.click(input)
    await user.keyboard('0715{Enter}')
    expect(onCommit).toHaveBeenCalledWith('07:15')
    expect(input).toHaveValue('07:15')
  })

  it('a half-typed time says so and saves nothing', async () => {
    const user = userEvent.setup()
    const { input, onCommit } = field('06:00')
    await user.click(input)
    await user.keyboard('093')
    await user.tab()
    expect(onCommit).not.toHaveBeenCalled()
    expect(input).toHaveAttribute('aria-invalid', 'true')
    expect(screen.getByRole('alert')).toHaveTextContent('09:30')
  })

  it('emptying it saves "no time"; leaving it untouched saves nothing', () => {
    const { input, onCommit } = field('06:00')
    fireEvent.blur(input)
    expect(onCommit).not.toHaveBeenCalled()
    fireEvent.change(input, { target: { value: '' } })
    fireEvent.blur(input)
    expect(onCommit).toHaveBeenCalledWith('')
  })

  it('a value from outside redraws the box', () => {
    const { input, view } = field('06:00')
    view.rerender(<TimeInput aria-label="Start" value="08:00" />)
    expect(input).toHaveValue('08:00')
  })

  it('in a form, each keystroke gives the form a complete time or none, and typing is not rewritten', async () => {
    const user = userEvent.setup()
    const seen: string[] = []
    function Form() {
      const [time, setTime] = React.useState('')
      return <TimeInput aria-label="At" value={time} onChange={(v) => { seen.push(v); setTime(v) }} />
    }
    render(<Form />)
    await user.click(screen.getByLabelText('At'))
    await user.keyboard('1730')
    expect(screen.getByLabelText('At')).toHaveValue('17:30')
    expect(seen).toEqual(['', '', '', '17:30'])
  })

  it('on a touch screen it stays the browser’s own time field', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(pointer: coarse)' }))
    try {
      const { onCommit } = field('06:00')
      const native = screen.getByLabelText('Start')
      expect(native).toHaveAttribute('type', 'time')
      fireEvent.change(native, { target: { value: '07:30' } })
      fireEvent.blur(native)
      expect(onCommit).toHaveBeenCalledWith('07:30')
    } finally {
      vi.unstubAllGlobals()
    }
  })
})
