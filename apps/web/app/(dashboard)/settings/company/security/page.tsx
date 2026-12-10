import { redirect } from 'next/navigation'

// Security moved into Admin; this keeps old bookmarks working.
export default function CompanySecurityRedirect() {
  redirect('/settings/admin?tab=security')
}
