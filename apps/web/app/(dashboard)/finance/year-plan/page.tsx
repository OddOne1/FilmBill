import { YearPlanView } from '@/components/finance/year-plan-view'

/**
 * The company year plan (YP1). The page draws what `GET /year-plan` sends and
 * works out no money (CLAUDE.md rule 2).
 */
export default function YearPlanPage() {
  return <YearPlanView />
}
