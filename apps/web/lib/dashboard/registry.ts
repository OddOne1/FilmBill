import type * as React from 'react'
import { Bell, CalendarDays, LayoutGrid, ListChecks } from 'lucide-react'
import type { MessageKey } from '@/lib/i18n/keys'
import { MyScheduleWidget } from '@/components/dashboard/widgets/my-schedule'
import { NotificationsWidget } from '@/components/dashboard/widgets/notifications'
import { ShortcutsWidget } from '@/components/dashboard/widgets/shortcuts'
import { TodosWidget } from '@/components/dashboard/widgets/todos'

export interface WidgetView {
  /** The title and the one-sentence description are catalogue keys: the
   *  stored layout holds only the type, never words. */
  title: MessageKey
  description: MessageKey
  icon: React.ElementType
  Component: React.ComponentType<{ settings: Record<string, string | number> }>
}

/**
 * What the screen knows about each widget type. The server decides which types
 * exist and who may use them (`services/dashboard_service.py`); a type the
 * server sends that is missing here is skipped, so an old page never draws a
 * box it cannot fill.
 */
export const WIDGET_VIEWS: Record<string, WidgetView> = {
  todos: {
    title: 'dashboard.widgetTodos',
    description: 'dashboard.widgetTodosText',
    icon: ListChecks,
    Component: TodosWidget,
  },
  shortcuts: {
    title: 'dashboard.widgetShortcuts',
    description: 'dashboard.widgetShortcutsText',
    icon: LayoutGrid,
    Component: ShortcutsWidget,
  },
  notifications: {
    title: 'dashboard.widgetNotifications',
    description: 'dashboard.widgetNotificationsText',
    icon: Bell,
    Component: NotificationsWidget,
  },
  my_schedule: {
    title: 'dashboard.widgetMySchedule',
    description: 'dashboard.widgetMyScheduleText',
    icon: CalendarDays,
    Component: MyScheduleWidget,
  },
}

/** Setting keys the edit controls know how to name. */
export const SETTING_LABELS: Record<string, MessageKey> = {
  rows: 'dashboard.settingRows',
  project: 'dashboard.settingProject',
}
