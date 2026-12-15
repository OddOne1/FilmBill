import { FinanceView } from '@/components/finance/finance-view'

/**
 * Finance (FIN1): what every category, item, person, customer and project
 * earns and costs. The page only draws what `GET /finance` sends; it works
 * out no money (CLAUDE.md rule 2).
 */
export default function FinancePage() {
  return <FinanceView />
}
