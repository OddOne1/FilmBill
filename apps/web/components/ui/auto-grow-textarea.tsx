'use client'

import * as React from 'react'

/** Grow a textarea to its content: no inner scrolling, no cut-off last line. */
export function fitHeight(el: HTMLTextAreaElement | null): void {
  if (!el) return
  el.style.height = 'auto'
  // scrollHeight is the content's full height; the border is added on top.
  const border = el.offsetHeight - el.clientHeight
  el.style.height = `${el.scrollHeight + (border > 0 ? border : 0)}px`
}

/**
 * A textarea that grows with what is typed (Q2 Part 7: Intro and Closing
 * text). It fits itself on mount, on every input and whenever its width
 * changes — a narrower box wraps into more lines.
 */
export const AutoGrowTextarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function AutoGrowTextarea({ onInput, style, ...props }, forwarded) {
    const inner = React.useRef<HTMLTextAreaElement | null>(null)
    const setRef = (el: HTMLTextAreaElement | null) => {
      inner.current = el
      if (typeof forwarded === 'function') forwarded(el)
      else if (forwarded) forwarded.current = el
    }
    React.useLayoutEffect(() => {
      const el = inner.current
      fitHeight(el)
      if (!el || typeof ResizeObserver === 'undefined') return
      // Only a change of width re-fits: fitting changes the height, and
      // reacting to that would loop.
      let width = el.clientWidth
      const observer = new ResizeObserver(() => {
        if (el.clientWidth === width) return
        width = el.clientWidth
        fitHeight(el)
      })
      observer.observe(el)
      return () => observer.disconnect()
    }, [props.value, props.defaultValue])
    return (
      <textarea
        {...props}
        ref={setRef}
        rows={props.rows ?? 3}
        style={{ ...style, overflow: 'hidden', resize: 'none' }}
        onInput={(e) => {
          fitHeight(e.currentTarget)
          onInput?.(e)
        }}
      />
    )
  },
)
