import type { TranslateFn } from '@/components/shared/i18n-provider'
import type { MessageKey } from '@/lib/i18n/keys'

/**
 * The words for things the API's design catalogue names (palette colours,
 * text styles, block types). The API sends them in English; the screen says
 * them in the display language. A name the catalogue has no words for yet
 * (a block type added later) shows the API's own label rather than nothing.
 */
const PALETTE = new Set([
  'primary', 'accent', 'text', 'muted', 'border', 'header_background', 'header_text', 'page_background',
])
const STYLES = new Set(['caption'])
const BLOCKS = new Set([
  'header', 'free_text', 'contacts_table', 'container', 'crew_table', 'key_times', 'schedule',
  'locations', 'hotels', 'emergency', 'custom_table', 'weather',
])

export function paletteLabel(name: string, label: string, t: TranslateFn): string {
  return PALETTE.has(name) ? t(`dz.palette.${name}` as MessageKey) : label
}

export function styleLabel(name: string, label: string, t: TranslateFn): string {
  return STYLES.has(name) ? t(`dz.style.${name}` as MessageKey) : label
}

export function blockLabel(type: string, label: string, t: TranslateFn): string {
  return BLOCKS.has(type) ? t(`dz.block.${type}` as MessageKey) : label
}

export function blockDescription(type: string, description: string, t: TranslateFn): string {
  return BLOCKS.has(type) ? t(`dz.blockDesc.${type}` as MessageKey) : description
}

const LETTER_BLOCKS = new Set([
  'letterhead', 'document_title', 'correction_note', 'billing_line', 'intro_text', 'items_table', 'totals',
  'legal_notes', 'payment_block', 'closing_text', 'signature', 'footer_columns', 'custom_text',
])

export function letterBlockLabel(type: string, label: string, t: TranslateFn): string {
  return LETTER_BLOCKS.has(type) ? t(`dz.lb.${type}` as MessageKey) : label
}
