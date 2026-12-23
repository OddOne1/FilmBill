import { describe, it, expect, afterEach, vi } from 'vitest'
import * as React from 'react'
import { createRoot, type Root } from 'react-dom/client'
import { fireEvent } from '@testing-library/react'

vi.mock('next/navigation', () => ({ useRouter: () => ({ push: () => {}, replace: () => {} }) }))
vi.mock('@/lib/api', () => ({ api: { get: vi.fn(async () => null), post: vi.fn(), patch: vi.fn() }, ApiError: class extends Error {} }))

import { api } from '@/lib/api'
import { ProjectDetailsForm } from '../[id]/details-form'

const env = globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }
const before = env.IS_REACT_ACT_ENVIRONMENT
let root: Root | null = null

afterEach(() => {
  root?.unmount()
  env.IS_REACT_ACT_ENVIRONMENT = before
  document.body.innerHTML = ''
})

// The page draws the form when its fetch arrives: after mount, outside act.
function Late() {
  const [on, setOn] = React.useState(false)
  React.useEffect(() => {
    setTimeout(() => setOn(true), 20)
  }, [])
  const project = { id: 'p1', updated_at: 'x', status: 'draft', project_type: 'commercial' }
  return on ? (
    <ProjectDetailsForm
      project={project as never}
      canEdit
      canViewParties={false}
      onSaved={() => {}}
      words={{ word: 'Stop', words: 'Stops' } as never}
    />
  ) : null
}

describe('ProjectDetailsForm', () => {
  it('keeps what is typed the moment the field is drawn', async () => {
    env.IS_REACT_ACT_ENVIRONMENT = false
    const box = document.body.appendChild(document.createElement('div'))
    const find = (id: string) => box.querySelector<HTMLInputElement>(`[data-testid="${id}"]`)
    // A MutationObserver runs right after the commit, before passive effects.
    const drawn = new Promise<void>((resolve) => {
      const seen = new MutationObserver(() => {
        if (!find('stop-label-singular')) return
        seen.disconnect()
        resolve()
      })
      seen.observe(box, { childList: true, subtree: true })
    })
    root = createRoot(box)
    root.render(<Late />)
    await drawn
    fireEvent.change(find('stop-label-singular')!, { target: { value: 'Drehblock' } })
    await new Promise((resolve) => setTimeout(resolve, 100))
    expect(find('stop-label-singular')!.value).toBe('Drehblock')
    expect(find('stop-label-plural')!.value).toBe('Drehblöcke')
  })

  it('saves the project’s main language, and clears it again', async () => {
    env.IS_REACT_ACT_ENVIRONMENT = false
    const project = { id: 'p1', updated_at: 'x', status: 'draft', project_type: 'commercial', language: 'de' }
    vi.mocked(api.patch).mockResolvedValue(project as never)
    const box = document.body.appendChild(document.createElement('div'))
    root = createRoot(box)
    root.render(
      <ProjectDetailsForm project={project as never} canEdit canViewParties={false} onSaved={() => {}} words={{ word: 'Stop', words: 'Stops' } as never} />,
    )
    const select = () => box.querySelector<HTMLSelectElement>('select[aria-label="Main language"]')!
    const save = () => Array.from(box.querySelectorAll('button')).find((b) => /save/i.test(b.textContent ?? ''))!
    await vi.waitFor(() => expect(select().value).toBe('de'))
    for (const [picked, sent] of [['en', 'en'], ['', null]] as const) {
      vi.mocked(api.patch).mockClear()
      fireEvent.change(select(), { target: { value: picked } })
      await vi.waitFor(() => expect(save().disabled).toBe(false))
      fireEvent.click(save())
      await vi.waitFor(() => expect(api.patch).toHaveBeenCalledWith('/projects/p1', { language: sent }))
    }
  })
})
