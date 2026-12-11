import * as React from 'react'

/**
 * A translated sentence with `code` spans: text between backticks becomes a
 * <code> element, so a message can name a column or a character without the
 * translator having to know about markup. An unmatched backtick stays as it is.
 */
export function CodeText({ text }: { text: string }) {
  const parts = text.split('`')
  // An odd number of backticks leaves a dangling opener: print it literally.
  if (parts.length % 2 === 0) return <>{text}</>
  return (
    <>
      {parts.map((part, index) =>
        index % 2 === 1 ? <code key={index}>{part}</code> : <React.Fragment key={index}>{part}</React.Fragment>,
      )}
    </>
  )
}
