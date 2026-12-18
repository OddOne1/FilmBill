'use client'

import * as React from 'react'
import { cn } from '@/lib/utils'

export interface TabStripItem<K extends string> {
  key: K
  label: string
}

/**
 * One row of tabs that never wraps and never clips (phone rule P4).
 *
 * Wider than its box, it scrolls sideways under a thumb; the selected tab is
 * scrolled into view whenever it changes (a pasted `?tab=` link to the last
 * tab must not open with the tab out of sight), and a soft fade on whichever
 * edge has more behind it says there is more. From `md` up, where the row
 * fits, it looks as it always did.
 *
 * `variant="sub"` is the quieter second row used under a tab that has sub
 * tabs.
 */
export function TabStrip<K extends string>({
  items,
  value,
  onChange,
  label,
  variant = 'main',
  className,
}: {
  items: readonly TabStripItem<K>[]
  value: K
  onChange: (key: K) => void
  label: string
  variant?: 'main' | 'sub'
  className?: string
}) {
  const rail = React.useRef<HTMLDivElement>(null)
  const [more, setMore] = React.useState({ left: false, right: false })

  const measure = React.useCallback(() => {
    const el = rail.current
    if (!el) return
    setMore({
      left: el.scrollLeft > 4,
      right: el.scrollLeft + el.clientWidth < el.scrollWidth - 4,
    })
  }, [])

  React.useEffect(() => {
    measure()
    window.addEventListener('resize', measure)
    return () => window.removeEventListener('resize', measure)
  }, [measure, items.length])

  React.useEffect(() => {
    const active = rail.current?.querySelector<HTMLElement>('[aria-selected="true"]')
    // jsdom has no scrollIntoView; a real browser always does.
    if (active && typeof active.scrollIntoView === 'function') {
      active.scrollIntoView({ inline: 'center', block: 'nearest' })
    }
    measure()
  }, [value, measure])

  // A mask, not an overlay: it fades the tabs themselves, so it works on any
  // background and needs no colour of its own.
  const mask =
    more.left || more.right
      ? `linear-gradient(to right, ${more.left ? 'transparent, #000 28px' : '#000, #000 28px'}, ${
          more.right ? '#000 calc(100% - 28px), transparent' : '#000 calc(100% - 28px), #000'
        })`
      : undefined

  return (
    <div
      ref={rail}
      role="tablist"
      aria-label={label}
      onScroll={measure}
      data-testid={variant === 'sub' ? 'sub-tab-strip' : 'tab-strip'}
      style={mask ? { WebkitMaskImage: mask, maskImage: mask } : undefined}
      className={cn(
        'flex overflow-x-auto overscroll-x-contain whitespace-nowrap [scrollbar-width:none] [&::-webkit-scrollbar]:hidden',
        variant === 'main' ? 'gap-1 border-b border-border' : 'gap-1.5 py-2',
        className,
      )}
    >
      {items.map((item) => {
        const selected = item.key === value
        return (
          <button
            key={item.key}
            type="button"
            role="tab"
            aria-selected={selected}
            onClick={() => onChange(item.key)}
            className={cn(
              'shrink-0 text-sm',
              // 44 px high on a phone (P3); the desktop sizes are unchanged.
              variant === 'main'
                ? cn(
                    'border-b-2 px-3 max-md:py-3 md:py-1.5',
                    selected
                      ? 'border-accent font-medium text-text-primary'
                      : 'border-transparent text-text-secondary hover:text-text-primary',
                  )
                : cn(
                    'rounded-full border px-3 max-md:py-2.5 md:py-1',
                    selected
                      ? 'border-accent bg-accent-muted font-medium text-text-primary'
                      : 'border-border text-text-secondary hover:text-text-primary',
                  ),
            )}
          >
            {item.label}
          </button>
        )
      })}
    </div>
  )
}
