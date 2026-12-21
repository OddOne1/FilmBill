import type * as React from 'react'
import { Bell, CalendarDays, CalendarRange, CheckSquare, ListChecks, PiggyBank } from 'lucide-react'
import type { MessageKey } from '@/lib/i18n/keys'
import { BudgetOverviewWidget } from '@/components/dashboard/widgets/budget-overview'
import { CalendarWidget } from '@/components/dashboard/widgets/calendar'
import { MyScheduleWidget } from '@/components/dashboard/widgets/my-schedule'
import { MyTasksWidget } from '@/components/dashboard/widgets/my-tasks'
import { NotificationsWidget } from '@/components/dashboard/widgets/notifications'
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
  my_tasks: {
    title: 'tk.widgetTitle',
    description: 'tk.widgetText',
    icon: CheckSquare,
    Component: MyTasksWidget,
  },
  notifications: {
    title: 'dashboard.widgetNotifications',
    description: 'dashboard.widgetNotificationsText',
    icon: Bell,
    Component: NotificationsWidget,
  },
  calendar: {
    title: 'dashboard.widgetCalendar',
    description: 'dashboard.widgetCalendarText',
    icon: CalendarRange,
    Component: CalendarWidget,
  },
  budget_overview: {
    title: 'dashboard.widgetBudget',
    description: 'dashboard.widgetBudgetText',
    icon: PiggyBank,
    Component: BudgetOverviewWidget,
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
  days: 'dashboard.settingDays',
  due: 'dashboard.settingDue',
  calendar: 'dashboard.settingCalendar',
  names: 'dashboard.settingNames',
}

/** Option names of settings that are a choice between words. A number is its
 *  own name and needs none. */
export const CHOICE_LABELS: Record<string, MessageKey> = {
  on: 'dashboard.choiceOn',
  off: 'dashboard.choiceOff',
  company: 'dashboard.choiceCompany',
  projects: 'dashboard.choiceProjects',
  people: 'dashboard.choicePeople',
  equipment: 'dashboard.choiceEquipment',
  mine: 'dashboard.choiceMine',
  names: 'dashboard.choiceNames',
  titles: 'dashboard.choiceTitles',
}

/** The heading of a Calendar widget set to something other than the default
 *  "Projects & info" (which keeps the plain widget title). */
export const CALENDAR_TITLES: Record<string, MessageKey> = {
  company: 'dashboard.calTitleCompany',
  people: 'dashboard.calTitlePeople',
  equipment: 'dashboard.calTitleEquipment',
  mine: 'dashboard.calTitleMine',
}
