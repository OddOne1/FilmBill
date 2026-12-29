import { describe, it, expect } from 'vitest'
import { projectTabHref, resolveProjectTab } from '../project-tabs'

describe('resolveProjectTab', () => {
  it('opens the overview for nothing and for nonsense', () => {
    expect(resolveProjectTab(null, null)).toEqual({ tab: 'overview', sub: null })
    expect(resolveProjectTab('nope', 'nope')).toEqual({ tab: 'overview', sub: null })
  })

  it('reads the two-level address', () => {
    expect(resolveProjectTab('documents', 'quotes')).toEqual({ tab: 'documents', sub: 'quotes' })
    expect(resolveProjectTab('resources', 'gear')).toEqual({ tab: 'resources', sub: 'gear' })
    expect(resolveProjectTab('documents', 'files')).toEqual({ tab: 'documents', sub: 'files' })
  })

  it('takes a sub tab only from the tab that holds it', () => {
    // "quotes" is a Documents sub tab, not a People & gear one.
    expect(resolveProjectTab('resources', 'quotes')).toEqual({ tab: 'resources', sub: null })
    expect(resolveProjectTab('calendar', 'crew')).toEqual({ tab: 'calendar', sub: null })
  })

  it('still understands every address the app produced before the regrouping', () => {
    expect(resolveProjectTab('days', null)).toEqual({ tab: 'calendar', sub: null })
    expect(resolveProjectTab('crew', null)).toEqual({ tab: 'resources', sub: 'crew' })
    expect(resolveProjectTab('gear', null)).toEqual({ tab: 'resources', sub: 'gear' })
    expect(resolveProjectTab('callsheets', null)).toEqual({ tab: 'documents', sub: 'callsheets' })
    expect(resolveProjectTab('quotes', null)).toEqual({ tab: 'documents', sub: 'quotes' })
    expect(resolveProjectTab('invoices', null)).toEqual({ tab: 'documents', sub: 'invoices' })
  })
})

describe('projectTabHref', () => {
  it('writes the new form, and keeps the overview address clean', () => {
    expect(projectTabHref('p1', 'overview')).toBe('/projects/p1')
    expect(projectTabHref('p1', 'documents', 'quotes')).toBe('/projects/p1?tab=documents&sub=quotes')
    expect(projectTabHref('p1', 'budgets')).toBe('/projects/p1?tab=budgets')
  })

  it('round-trips through resolveProjectTab', () => {
    const url = new URL(projectTabHref('p1', 'resources', 'gear'), 'http://x')
    expect(resolveProjectTab(url.searchParams.get('tab'), url.searchParams.get('sub'))).toEqual({
      tab: 'resources',
      sub: 'gear',
    })
  })
})
