import { PlannerView } from '@/components/planner/planner-view'

/**
 * The Planner (PL1): one calendar over every project a person switches on.
 * The page draws what `GET /planner` and `GET /planner/events` send.
 */
export default function PlannerPage() {
  return <PlannerView />
}
