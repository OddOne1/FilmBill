'use client'

import { useRouter } from 'next/navigation'
import { TabStrip } from '@/components/shared/tab-strip'
import { useT } from '@/components/shared/i18n-provider'
import { usePermissions } from '@/hooks/use-permissions'
import { financePagesFor, type FinancePage } from '@/lib/finance-pages'

/**
 * The tabs at the top of the Finance section's pages. Drawn only when there is
 * something to switch to: a person with one of the pages sees no lone tab.
 */
export function FinanceTabs({ current }: { current: FinancePage['key'] }) {
  const t = useT()
  const router = useRouter()
  const { can, loaded } = usePermissions()
  const pages = loaded ? financePagesFor(can) : []
  // A person on a page they may not open still needs the way to the others.
  if (pages.length === 0 || (pages.length === 1 && pages[0].key === current)) return null
  return (
    <TabStrip
      label={t('nav.finance')}
      items={pages.map((page) => ({ key: page.key, label: t(page.label) }))}
      value={current}
      onChange={(key) => {
        const page = pages.find((p) => p.key === key)
        if (page && key !== current) router.push(page.href)
      }}
    />
  )
}
