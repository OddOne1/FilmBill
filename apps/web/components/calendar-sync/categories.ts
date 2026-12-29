import type { MessageKey } from '@/lib/i18n/keys'
import type { CalendarCategory } from '@/types'

/** The categories in the order the screens show them, with their texts. */
export const CATEGORY_TEXT: Record<CalendarCategory, { label: MessageKey; hint: MessageKey }> = {
  strips: { label: 'cal.cat.strips', hint: 'cal.cat.strips.hint' },
  days: { label: 'cal.cat.days', hint: 'cal.cat.days.hint' },
  my_bookings: { label: 'cal.cat.my_bookings', hint: 'cal.cat.my_bookings.hint' },
  crew: { label: 'cal.cat.crew', hint: 'cal.cat.crew.hint' },
  equipment: { label: 'cal.cat.equipment', hint: 'cal.cat.equipment.hint' },
  entries: { label: 'cal.cat.entries', hint: 'cal.cat.entries.hint' },
  due_dates: { label: 'cal.cat.due_dates', hint: 'cal.cat.due_dates.hint' },
}
