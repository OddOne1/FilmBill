import { redirect } from 'next/navigation'

// Appearance is part of the Profile page now; this keeps old bookmarks working.
export default function AppearanceRedirect() {
  redirect('/settings/profile#appearance')
}
