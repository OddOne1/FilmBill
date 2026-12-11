import * as React from 'react'

/** Marker a translated sentence carries where a piece of markup belongs. */
export const SLOT = '\u0001'

/**
 * A translated sentence with one element inside it, such as a bold name.
 *
 * Pass the sentence with the marker in place of the value
 * (`t('key', { name: SLOT })`) and the element as `slot`. The sentence is
 * split at the marker rather than built from pieces, so each language keeps
 * its own word order.
 */
export function SlotText({ text, slot }: { text: string; slot: React.ReactNode }) {
  const at = text.indexOf(SLOT)
  if (at < 0) return <>{text}</>
  return (
    <>
      {text.slice(0, at)}
      {slot}
      {text.slice(at + 1)}
    </>
  )
}
