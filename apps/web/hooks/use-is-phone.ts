'use client'

import * as React from 'react'

/** Tailwind's `md` is 768 px; below it the app uses its phone layout. */
const PHONE_QUERY = '(max-width: 767px)'

/**
 * Whether the window is phone-sized.
 *
 * Use this only for what CSS cannot do (which labels to draw, whether to
 * mount a second control). Layout belongs in Tailwind's responsive classes,
 * which are right on the very first paint; this hook answers `false` on the
 * server and on the first client render and corrects itself right after, so
 * anything that hangs on it is allowed to change once.
 */
export function useIsPhone(): boolean {
  const [phone, setPhone] = React.useState(false)
  React.useEffect(() => {
    if (typeof window.matchMedia !== 'function') return
    const query = window.matchMedia(PHONE_QUERY)
    const update = () => setPhone(query.matches)
    update()
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])
  return phone
}
