import * as React from 'react'
import { describe, expect, it, vi } from 'vitest'
import { fireEvent, render, screen } from '@testing-library/react'
import { InheritedTime } from '../inherited-time'

/** E-fixes 5a: one field shows its own time, or the one it inherits and
 *  from where, or that there is none. */
function field(props: Partial<React.ComponentProps<typeof InheritedTime>> = {}) {
  const onChange = vi.fn()
  render(<InheritedTime label="Call" own={null} inherited={null} source={null} canEdit onChange={onChange} {...props} />)
  return { onChange, input: screen.queryByLabelText('Call') as HTMLInputElement | null, source: screen.getByTestId('inherited-time-source') }
}

describe('InheritedTime', () => {
  it('an empty own field shows the day’s time, greyed, “from the day”', () => {
    const { input, source } = field({ inherited: '18:00:00', source: 'day' })
    expect(input).toHaveValue('18:00')
    expect(input).toHaveClass('text-text-tertiary')
    expect(source).toHaveTextContent('from the day')
    expect(screen.getByTestId('inherited-time')).toHaveAttribute('data-state', 'day')
    expect(screen.queryByTestId('inherited-time-reset')).toBeNull()
  })

  it('… or the strip’s, “from the strip”', () => {
    const { input, source } = field({ inherited: '07:00:00', source: 'strip' })
    expect(input).toHaveValue('07:00')
    expect(source).toHaveTextContent('from the strip')
  })

  it('no time anywhere: empty, “not set”', () => {
    const { input, source } = field()
    expect(input).toHaveValue('')
    expect(source).toHaveTextContent('not set')
  })

  it('an own time is “own”, in full colour, with a Reset that removes it', () => {
    const { input, source, onChange } = field({ own: '06:00:00', inherited: '07:00:00', source: 'strip' })
    expect(input).toHaveValue('06:00')
    expect(input).toHaveClass('text-text-primary')
    expect(source).toHaveTextContent('own')
    fireEvent.click(screen.getByTestId('inherited-time-reset'))
    expect(onChange).toHaveBeenCalledWith(null)
  })

  it('typing a different time sets it as own; leaving it as inherited changes nothing', () => {
    const { input, onChange } = field({ inherited: '18:00:00', source: 'day' })
    fireEvent.blur(input!)
    expect(onChange).not.toHaveBeenCalled()
    fireEvent.change(input!, { target: { value: '19:15' } })
    fireEvent.blur(input!)
    expect(onChange).toHaveBeenCalledWith('19:15')
  })

  it('clearing an own time resets it', () => {
    const { input, onChange } = field({ own: '06:00:00', inherited: '07:00:00', source: 'strip' })
    fireEvent.change(input!, { target: { value: '' } })
    fireEvent.blur(input!)
    expect(onChange).toHaveBeenCalledWith(null)
  })

  it('read-only: the value and where it comes from, no field and no Reset', () => {
    const { input, source } = field({ canEdit: false, inherited: '18:00:00', source: 'day' })
    expect(input).toBeNull()
    expect(screen.getByTestId('inherited-time')).toHaveTextContent('18:00')
    expect(source).toHaveTextContent('from the day')
    expect(screen.queryByTestId('inherited-time-reset')).toBeNull()
  })
})
