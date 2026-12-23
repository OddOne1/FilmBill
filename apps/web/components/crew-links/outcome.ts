import type { CrewAssignment, CrewLinkChip } from '@/types'

export type Outcome = 'booked' | 'filled'

/**
 * What there is to tell this person that they have not been told: "you're
 * booked", "not this time", or nothing. A person who said no themselves is
 * never told "not this time", and someone never asked is not either.
 */
export function outcomeFor(assignment: CrewAssignment, chip: CrewLinkChip | null): Outcome | null {
  if (assignment.status === 'booked') return chip?.told === 'booked' ? null : 'booked'
  if (assignment.status !== 'scheduled' || !chip || chip.told === 'filled' || chip.answer === 'no') return null
  return chip.answer === 'yes' || chip.asked_at ? 'filled' : null
}
