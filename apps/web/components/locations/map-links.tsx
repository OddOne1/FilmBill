'use client'

import { ExternalLink } from 'lucide-react'
import { useT } from '@/components/shared/i18n-provider'

/**
 * The two map links of a place (D375): OpenStreetMap, which FilmBill itself
 * uses, and Google Maps, which crews navigate with. Both addresses are the
 * API's; nothing here builds one. `testId` sits on the OpenStreetMap link,
 * `${testId}-google` on the other.
 */
export function MapLinks({
  osm,
  google,
  testId,
}: {
  osm?: string | null
  google?: string | null
  testId?: string
}) {
  const t = useT()
  const links = [
    { href: osm, label: t('maps.osm'), id: testId },
    { href: google, label: t('maps.google'), id: testId && `${testId}-google` },
  ]
  return (
    <>
      {links.map(
        (link) =>
          link.href && (
            <a
              key={link.label}
              data-testid={link.id}
              href={link.href}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-0.5 whitespace-nowrap text-accent hover:underline"
            >
              {link.label} <ExternalLink className="h-3 w-3" aria-hidden="true" />
            </a>
          ),
      )}
    </>
  )
}
