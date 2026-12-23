import type { TranslateFn } from '@/components/shared/i18n-provider'
import { formatRelativeTime } from '@/lib/utils'
import type { CrewLinkChip } from '@/types'

export type ChipTone = 'neutral' | 'good' | 'warn' | 'muted'
export type ChipPart = { text: string; tone: ChipTone }

/**
 * What to say about one person's link: one main sentence, then any extras.
 *
 * Priority, strongest first: wants to change the answer, link expired, said
 * yes or no, asked, not asked. A yes books nobody, so "Not booked yet" sits
 * next to it until the producer books them. "Job changed" and the state of the
 * emails come on top, because a producer must see them next to a yes.
 */
export function chipParts(chip: CrewLinkChip | null, t: TranslateFn, locale: 'en' | 'de'): ChipPart[] {
  const when = (iso: string | null | undefined) => (iso ? formatRelativeTime(iso, locale) : '')
  const parts: ChipPart[] = []

  if (!chip || (!chip.has_link && !chip.asked_at && !chip.answer)) {
    return [{ text: t('cl.chip.notAsked'), tone: 'muted' }]
  }

  if (chip.change_requested) {
    parts.push({ text: t('cl.chip.changeRequested'), tone: 'warn' })
  } else if (chip.expired && !chip.answer) {
    parts.push({ text: t('cl.chip.expired'), tone: 'warn' })
  } else if (chip.answer === 'yes') {
    parts.push({ text: t('cl.chip.yes', { when: when(chip.answered_at) }).trim(), tone: 'good' })
  } else if (chip.answer === 'no') {
    parts.push({ text: t('cl.chip.no', { when: when(chip.answered_at) }).trim(), tone: 'muted' })
  } else if (chip.asked_at) {
    const key = chip.asked_via === 'copied' ? 'cl.chip.askedCopied' : 'cl.chip.askedEmail'
    parts.push({ text: t(key, { when: when(chip.asked_at) }).trim(), tone: 'neutral' })
  } else {
    parts.push({ text: t('cl.chip.notAsked'), tone: 'muted' })
  }

  if (chip.changed) parts.push({ text: t(chip.answer === 'yes' ? 'cl.chip.changedSinceYes' : 'cl.chip.changed'), tone: 'warn' })
  if (chip.told === 'filled') parts.push({ text: t('cl.chip.toldFilled', { when: when(chip.told_at) }).trim(), tone: 'muted' })
  else if (chip.answer === 'yes' && chip.status === 'scheduled') parts.push({ text: t('cl.chip.notBooked'), tone: 'warn' })
  if (chip.told === 'booked') parts.push({ text: t('cl.chip.toldBooked', { when: when(chip.told_at) }).trim(), tone: 'neutral' })
  if (chip.answer === 'yes' && chip.status === 'booked') {
    parts.push({ text: chip.updates_on ? t('cl.chip.updatesOn') : t('cl.chip.updatesOff'), tone: chip.updates_on ? 'neutral' : 'muted' })
  }
  if (chip.status === 'booked' && chip.call_sheet_revision) {
    parts.push(
      chip.call_sheet_acknowledged
        ? { text: t('cl.chip.gotIt', { n: chip.call_sheet_revision }), tone: 'good' }
        : { text: t('cl.chip.notGotIt', { n: chip.call_sheet_revision }), tone: 'muted' },
    )
  }
  if (chip.answer === 'no' && chip.reason) parts.push({ text: t('cl.chip.reason', { reason: chip.reason }), tone: 'muted' })
  return parts
}
