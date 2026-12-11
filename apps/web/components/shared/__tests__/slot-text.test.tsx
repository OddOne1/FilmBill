import { describe, it, expect } from 'vitest'
import { render } from '@testing-library/react'
import { SlotText, SLOT } from '../slot-text'

describe('SlotText', () => {
  it('puts the element where the marker is, keeping the words around it', () => {
    const { container } = render(
      <p>
        <SlotText text={`Currently ${SLOT} for everyone.`} slot={<strong>required</strong>} />
      </p>,
    )
    expect(container.querySelector('p')?.textContent).toBe('Currently required for everyone.')
    expect(container.querySelector('strong')?.textContent).toBe('required')
  })

  it('works when the marker leads the sentence, as in a different word order', () => {
    const { container } = render(
      <p>
        <SlotText text={`${SLOT} gilt für alle.`} slot={<strong>Pflicht</strong>} />
      </p>,
    )
    expect(container.querySelector('p')?.textContent).toBe('Pflicht gilt für alle.')
  })

  it('shows the sentence as written when it has no marker', () => {
    const { container } = render(<p><SlotText text="Nothing to place." slot={<b>x</b>} /></p>)
    expect(container.querySelector('p')?.textContent).toBe('Nothing to place.')
    expect(container.querySelector('b')).toBeNull()
  })
})
