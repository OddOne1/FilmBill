'use client'

import * as React from 'react'
import { Bell, Clock, FileText, FolderOpen, ListChecks, MailCheck, MessageSquare, ShieldCheck, Tag, Users } from 'lucide-react'
import { useNotificationStore } from '@/stores/notification-store'
import { usePageTitle } from '@/hooks/use-page-title'
import { formatRelativeTime } from '@/lib/utils'
import { Button } from '@/components/ui/button'
import { useLocale, useT } from '@/components/shared/i18n-provider'
import { EmptyState } from '@/components/shared/empty-state'
import { cn } from '@/lib/utils'
import type { Notification, NotificationType } from '@/types'

// Kept in step with NotificationType in apps/api/models/activity.py.
const notificationIcons: Record<NotificationType, React.ElementType> = {
  account: ShieldCheck,
  // R2: "<name> wants to work as crew".
  team: Users,
  // Q3: "the email for quote … was not sent".
  document: FileText,
  // Deleting a category: "3 items need a new category".
  catalog: Tag,
  // TT2: a day recorded above the legal limit.
  project: Clock,
  // N1: somebody mentioned you in a note, or replied to yours.
  note: MessageSquare,
  // N2: a task was assigned to you, or the daily task list.
  task: ListChecks,
  // CL1: a crew member answered a confirm link.
  crew: MailCheck,
  // V2: a document in Documents is about to run out, or has.
  vault: FolderOpen,
}

function NotificationItem({ notification }: { notification: Notification }) {
  const locale = useLocale()
  const { markAsRead } = useNotificationStore()
  const Icon = notificationIcons[notification.type] ?? Bell

  return (
    <button
      onClick={() => {
        // markAsRead rethrows so callers can react; the store has already
        // rolled the dot back, so there is nothing to do here beyond not
        // leaving an unhandled rejection behind.
        if (!notification.read) void markAsRead(notification.id).catch(() => {})
      }}
      className={cn(
        'flex w-full items-start gap-3 rounded-lg px-4 py-3 text-left transition-colors hover:bg-bg-hover',
        !notification.read && 'bg-bg-secondary',
      )}
    >
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-muted text-accent">
        <Icon className="h-4 w-4" />
      </div>

      <div className="flex flex-1 flex-col gap-0.5 min-w-0">
        <p className="text-sm text-text-primary">{notification.title}</p>
        {notification.body && (
          <p className="text-xs text-text-secondary line-clamp-2">{notification.body}</p>
        )}
        <p className="text-xs text-text-tertiary">
          {formatRelativeTime(notification.created_at, locale)}
        </p>
      </div>

      {!notification.read && (
        <span className="mt-1.5 h-2 w-2 shrink-0 rounded-full bg-accent" />
      )}
    </button>
  )
}

export default function NotificationsPage() {
  const t = useT()
  usePageTitle(t('notifications.title'))
  const { notifications, isLoading, fetchNotifications, markAllRead, unreadCount } =
    useNotificationStore()

  React.useEffect(() => {
    fetchNotifications()
  }, [fetchNotifications])

  return (
    <div className="p-6 max-w-3xl space-y-6">
      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-lg font-semibold text-text-primary">{t('notifications.title')}</h1>
          {unreadCount > 0 && (
            <p className="text-sm text-text-secondary mt-0.5">
              {t('notifs.unreadCount', { count: unreadCount })}
            </p>
          )}
        </div>
        {unreadCount > 0 && (
          <Button variant="ghost" size="sm" onClick={() => void markAllRead().catch(() => {})}>
            {t('notifications.markAllRead')}
          </Button>
        )}
      </div>

      {/* Notifications List */}
      {isLoading ? (
        <div className="space-y-1">
          {Array.from({ length: 5 }).map((_, i) => (
            <div
              key={i}
              className="h-16 animate-pulse rounded-lg bg-bg-secondary"
            />
          ))}
        </div>
      ) : notifications.length === 0 ? (
        <EmptyState
          icon={Bell}
          title={t('notifications.noUpdates')}
          description={t('notifications.newActivity')}
        />
      ) : (
        <div className="space-y-0.5">
          {notifications.map((notification) => (
            <NotificationItem
              key={notification.id}
              notification={notification}
            />
          ))}
        </div>
      )}
    </div>
  )
}
