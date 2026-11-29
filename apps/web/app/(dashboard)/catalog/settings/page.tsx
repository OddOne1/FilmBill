import { redirect } from 'next/navigation'

/** The Settings tab opens its first page. */
export default function CatalogSettingsIndex() {
  redirect('/catalog/settings/categories')
}
