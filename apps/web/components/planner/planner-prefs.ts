'use client'

import * as React from 'react'
import { api } from '@/lib/api'
import { useAuthStore } from '@/stores/auth-store'
import { useCompanyStore } from '@/stores/company-store'
import type { PlannerLayer, User } from '@/types'

/** Where the choice lives inside `user.preferences`: one entry per company. */
export const PREFERENCE_KEY = 'planner'

/** What a person has switched off. Off, not on: a new project shows by itself. */
export interface PlannerChoice {
  hidden: string[]
  off: PlannerLayer[]
}

const NOTHING_OFF: PlannerChoice = { hidden: [], off: [] }

function stored(preferences: unknown, companyId: string): PlannerChoice {
  const all = (preferences as Record<string, unknown> | undefined)?.[PREFERENCE_KEY]
  const mine = (all as Record<string, Partial<PlannerChoice>> | undefined)?.[companyId]
  return {
    hidden: Array.isArray(mine?.hidden) ? mine.hidden : [],
    off: Array.isArray(mine?.off) ? mine.off : [],
  }
}

/**
 * The person's switches for the active company, saved with their account so
 * they are the same on the phone. The screen changes at once; a save that
 * fails only means the choice is not there next time, and says so.
 */
export function usePlannerChoice() {
  const companyId = useCompanyStore((s) => s.activeCompanyId)
  const user = useAuthStore((s) => s.user)
  const setUser = useAuthStore((s) => s.setUser)
  const [local, setLocal] = React.useState<{ companyId: string; choice: PlannerChoice } | null>(null)
  const [failed, setFailed] = React.useState(false)

  const choice = !companyId
    ? NOTHING_OFF
    : local?.companyId === companyId
      ? local.choice
      : stored(user?.preferences, companyId)

  const save = (next: PlannerChoice) => {
    if (!companyId) return
    setLocal({ companyId, choice: next })
    const all = (user?.preferences as Record<string, unknown> | undefined)?.[PREFERENCE_KEY]
    api
      .patch<User>('/auth/me/preferences', {
        [PREFERENCE_KEY]: { ...(all as object | undefined), [companyId]: next },
      })
      .then((updated) => {
        setFailed(false)
        if (updated) setUser(updated)
      })
      .catch(() => setFailed(true))
  }

  return { choice, save, failed }
}
