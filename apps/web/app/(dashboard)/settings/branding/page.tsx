import { redirect } from 'next/navigation'

// Branding is a tab of Admin now; this keeps old bookmarks working.
export default function BrandingRedirect() {
  redirect('/settings/admin?tab=branding')
}
