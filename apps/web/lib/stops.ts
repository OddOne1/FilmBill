import type { TranslateFn } from '@/components/shared/i18n-provider'
import type { Project } from '@/types'

/**
 * The word a project uses for its stops (multi-stop projects). A project
 * setting with a choice plus free text: the production decides ("Stop",
 * "Episode", "Drehblock" …), in either language, whatever language the screens
 * are in. The list below is only what the field offers; nothing is enforced.
 */
export const STOP_WORD_CHOICES: readonly { singular: string; plural: string }[] = [
  { singular: 'Stop', plural: 'Stops' },
  { singular: 'Episode', plural: 'Episodes' },
  { singular: 'Event', plural: 'Events' },
  { singular: 'Week', plural: 'Weeks' },
  { singular: 'Leg', plural: 'Legs' },
  { singular: 'Folge', plural: 'Folgen' },
  { singular: 'Veranstaltung', plural: 'Veranstaltungen' },
  { singular: 'Woche', plural: 'Wochen' },
  { singular: 'Etappe', plural: 'Etappen' },
  { singular: 'Drehblock', plural: 'Drehblöcke' },
]

export interface StopWords {
  /** "Stop" */
  word: string
  /** "Stops" */
  words: string
}

/** What this project calls its stops. Falls back to the app's own word. */
export function stopWords(
  project: Pick<Project, 'stop_label' | 'stop_label_plural'>,
  t: TranslateFn,
): StopWords {
  const label = project.stop_label?.trim()
  if (!label) {
    return { word: t('stops.default.word'), words: project.stop_label_plural?.trim() || t('stops.default.words') }
  }
  const known = STOP_WORD_CHOICES.find((c) => c.singular.toLowerCase() === label.toLowerCase())
  // A typed word with no plural reads as itself; wrong grammar is worse than a repeated word.
  return { word: label, words: project.stop_label_plural?.trim() || known?.plural || label }
}

/** `?stop=` in the address: '' every stop, 'none' project level, or a stop id. */
export const STOP_NONE = 'none'

export function matchesStop(filter: string, stopId: string | null | undefined): boolean {
  if (!filter) return true
  if (filter === STOP_NONE) return !stopId
  return stopId === filter
}
