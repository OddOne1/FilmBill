'use client'

import { Monitor } from 'lucide-react'
import { useT } from '@/components/shared/i18n-provider'

/**
 * A line for the screens that are built for a computer (the document designer,
 * Branding): on a phone they open and can be read, and this says so, so a half
 * usable editor is not a mystery. Shown below 768 px only. Mathias's rule
 * (2026-12-18): every screen works on a phone except the designer-level
 * settings, which only need to open and read.
 */
export function PhoneHint() {
  const t = useT()
  return (
    <p
      data-testid="phone-hint"
      className="flex items-start gap-2 rounded-md border border-border bg-bg-secondary p-3 text-sm text-text-secondary md:hidden"
    >
      <Monitor aria-hidden className="mt-0.5 h-4 w-4 shrink-0 text-text-tertiary" />
      {t('phone.desktopHint')}
    </p>
  )
}
