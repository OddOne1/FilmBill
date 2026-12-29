#!/usr/bin/env node
/**
 * Phone guard (PH10): open the main screens at 390 x 844, the width of an
 * iPhone, in a real browser against a real stack, and fail when one of them
 *
 *   - scrolls the page sideways (the page, or the content area inside the shell),
 *   - has a form field whose text is under 16 px (Safari zooms in on it), or
 *   - is not the screen it should be (redirected to the login, or empty).
 *
 * It also counts tap targets under 36 px and writes them to the report. That
 * count is NOT a failure: a hard ceiling needs a baseline and a baseline from
 * somebody else's machine is not a comparison (CLAUDE.md rule 17b), so it is
 * information until a person decides on a number.
 *
 * What it needs: the dev stack up (web :3100, api :8100). It creates what it
 * needs through the API: the first administrator on a fresh install, a
 * company, one contact, one project with a budget, one draft quote, one
 * catalog item. Run on a stack with data it adds a little more.
 *
 *   WEB_URL=http://localhost:3100 API_URL=http://localhost:8100 \
 *   GUARD_EMAIL=guard@example.com GUARD_PASSWORD='…' node phone-guard.mjs
 *
 * `playwright` is resolved from the working directory's node_modules, or from
 * PLAYWRIGHT_MODULE (a path) when it is installed somewhere else.
 *
 * GUARD_ONLY=<text> visits only the routes containing that text (for a single
 * screen while fixing it).
 *
 * Output: `phone-guard-report/report.json` and a screenshot per route (a failed
 * route's screenshot is what a person looks at first).
 */
import { mkdirSync, writeFileSync } from 'node:fs'
import { createRequire } from 'node:module'
import { dirname, join } from 'node:path'

const require = createRequire(join(process.cwd(), 'noop.js'))
const { chromium } = require(process.env.PLAYWRIGHT_MODULE ?? 'playwright')

const WEB = process.env.WEB_URL ?? 'http://localhost:3100'
const API = process.env.API_URL ?? 'http://localhost:8100'
const EMAIL = process.env.GUARD_EMAIL ?? 'phone-guard@example.com'
const PASSWORD = process.env.GUARD_PASSWORD
const OUT = process.env.GUARD_OUT ?? 'phone-guard-report'
const WIDTH = 390
const HEIGHT = 844
/** Fewer routes than this means the list was cut by accident, and a guard
 *  that visited nothing says nothing. */
const MIN_ROUTES = 25

if (!PASSWORD) {
  console.error('GUARD_PASSWORD is required.')
  process.exit(2)
}

async function call(method, path, { token, company, body } = {}) {
  const response = await fetch(`${API}${path}`, {
    method,
    headers: {
      'content-type': 'application/json',
      ...(token ? { authorization: `Bearer ${token}` } : {}),
      ...(company ? { 'x-company-id': company } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
  })
  const text = await response.text()
  let json = null
  try {
    json = text ? JSON.parse(text) : null
  } catch {
    // not JSON: leave it to the status check
  }
  if (!response.ok) throw new Error(`${method} ${path} -> ${response.status} ${text.slice(0, 200)}`)
  return json
}

async function prepare() {
  const status = await call('GET', '/setup/status')
  if (status?.needs_setup) {
    await call('POST', '/setup/create-superadmin', {
      body: { email: EMAIL, first_name: 'Phone', last_name: 'Guard', password: PASSWORD },
    })
  }
  const login = await call('POST', '/auth/login', { body: { email: EMAIL, password: PASSWORD } })
  const token = login.access_token
  let companies = await call('GET', '/companies', { token })
  if (!companies?.length) {
    await call('POST', '/companies', { token, body: { legal_name: 'Phone Guard Productions' } })
    companies = await call('GET', '/companies', { token })
  }
  const company = companies[0].id
  const stamp = Date.now()
  const party = await call('POST', '/parties', { token, company, body: { type: 'organisation', name: `Guard Client ${stamp}`, is_customer: true } })
  const project = await call('POST', '/projects', {
    token,
    company,
    body: { name: `Guard Project ${stamp}`, start_date: '2027-01-12', client_party_id: party.id },
  })
  const budget = await call('POST', `/projects/${project.id}/budgets`, { token, company, body: { name: 'Guard budget' } })
  const quote = await call('POST', '/quotes', { token, company, body: { party_id: party.id, title: 'Guard quote' } })
  const item = await call('POST', '/catalog/items', { token, company, body: { name_en: `Guard role ${stamp}`, kind: 'labor' } })
  return {
    token,
    refresh: login.refresh_token,
    ids: { party: party.id, project: project.id, budget: budget.id, quote: quote.id, item: item.id },
  }
}

const ROUTES = (ids) => [
  '/',
  '/projects',
  `/projects/${ids.project}`,
  ...['calendar', 'resources', 'time', 'locations', 'budgets', 'documents', 'deliverables', 'settings'].map(
    (tab) => `/projects/${ids.project}?tab=${tab}`,
  ),
  `/projects/${ids.project}?tab=documents&sub=quotes`,
  `/projects/${ids.project}?tab=documents&sub=files`,
  `/projects/${ids.project}?tab=documents&sub=receipts`,
  '/documents',
  '/planner',
  '/planner?view=month',
  '/planner?view=timeline',
  '/settings/documents',
  `/projects/${ids.project}/budgets/${ids.budget}`,
  '/quotes',
  `/quotes/${ids.quote}`,
  '/invoices',
  '/finance',
  '/finance/year-plan',
  '/receipts',
  '/receipts/new',
  '/catalog/equipment',
  '/catalog/crew',
  `/catalog/${ids.item}`,
  '/catalog/settings/categories',
  '/catalog/settings/units',
  '/catalog/settings/rental-factors',
  '/contacts',
  '/contacts?tab=crew',
  `/contacts/${ids.party}`,
  `/contacts/${ids.party}?tab=documents`,
  '/my/schedule',
  '/notifications',
  '/archive',
  '/settings/profile',
  '/settings/notifications',
  '/settings/company',
  '/settings/company/members',
  '/settings/company/document-texts',
  '/settings/admin',
  '/settings/design',
]

function measure() {
  const vw = window.innerWidth
  const visible = (el) => {
    const style = getComputedStyle(el)
    const box = el.getBoundingClientRect()
    return style.visibility !== 'hidden' && style.display !== 'none' && box.width > 0 && box.height > 0
  }
  const main = document.querySelector('main')
  const content = main ? main.querySelector(':scope > div:last-child') : null
  const fields = [...document.querySelectorAll('input:not([type=hidden]):not([type=checkbox]):not([type=radio]):not([type=range]):not([type=color]):not([type=file]), select, textarea')].filter(visible)
  const small = fields.filter((el) => parseFloat(getComputedStyle(el).fontSize) < 16)
  const taps = [...document.querySelectorAll('a[href], button, [role=button], [role=tab], [role=menuitem], select, input:not([type=hidden]):not([type=checkbox]):not([type=radio])')].filter(visible)
  const smallTaps = taps.filter((el) => {
    const box = el.getBoundingClientRect()
    return Math.min(box.width, box.height) < 36 && box.height < 36
  })
  const describe = (el) => `${el.tagName.toLowerCase()}${el.getAttribute('aria-label') ? `[${el.getAttribute('aria-label')}]` : ''} ${(el.textContent || '').trim().slice(0, 24)}`
  return {
    path: location.pathname + location.search,
    pathname: location.pathname,
    hasMain: Boolean(main),
    textLength: document.body.innerText.length,
    bodyText: document.body.innerText.replace(/\s+/g, ' ').trim().slice(0, 100),
    docOverflow: document.documentElement.scrollWidth - vw,
    contentOverflow: content ? content.scrollWidth - content.clientWidth : null,
    smallFonts: small.length,
    smallFontSample: small.slice(0, 3).map(describe),
    smallTaps: smallTaps.length,
    tapTargets: taps.length,
  }
}

const { token, refresh, ids } = await prepare()
const only = process.env.GUARD_ONLY
const routes = ROUTES(ids).filter((route) => !only || route.includes(only))
if (!only && routes.length < MIN_ROUTES) {
  console.error(`only ${routes.length} routes; at least ${MIN_ROUTES} expected`)
  process.exit(2)
}

mkdirSync(OUT, { recursive: true })
const browser = await chromium.launch()
const context = await browser.newContext({
  viewport: { width: WIDTH, height: HEIGHT },
  deviceScaleFactor: 1,
  isMobile: true,
  hasTouch: true,
  userAgent:
    'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1',
})
await context.addCookies([
  { name: 'fb_access_token', value: token, url: WEB },
  { name: 'fb_refresh_token', value: refresh, url: WEB },
  { name: 'fb_setup_done', value: '1', url: WEB },
])
await context.addInitScript(
  ([a, r]) => {
    localStorage.setItem('fb_access_token', a)
    localStorage.setItem('fb_refresh_token', r)
  },
  [token, refresh],
)

const results = []
for (const route of routes) {
  const page = await context.newPage()
  const problems = []
  let m = null
  try {
    await page.goto(WEB + route, { waitUntil: 'networkidle', timeout: 90_000 })
    await page.waitForTimeout(1200)
    m = await page.evaluate(measure)
    const wanted = new URL(route, WEB).pathname
    if (m.pathname !== wanted) problems.push(`opened ${m.pathname} instead of ${wanted}`)
    if (!m.hasMain || m.textLength < 40) problems.push(`the screen is empty (it says: "${m.bodyText}")`)
    if (m.docOverflow > 1) problems.push(`the page scrolls sideways by ${m.docOverflow}px`)
    if (m.contentOverflow !== null && m.contentOverflow > 1) problems.push(`the content is ${m.contentOverflow}px wider than the screen`)
    if (m.smallFonts > 0) problems.push(`${m.smallFonts} field(s) under 16px: ${m.smallFontSample.join('; ')}`)
  } catch (error) {
    problems.push(`did not load: ${String(error).slice(0, 160)}`)
  }
  const file = (route.replace(/[^a-z0-9]+/gi, '_').slice(0, 60) || 'root') + '.png'
  await page.screenshot({ path: join(OUT, file) }).catch(() => {})
  results.push({ route, problems, ...(m ?? {}) })
  console.log(`${problems.length ? 'FAIL' : 'ok  '} ${route}${m ? `  taps<36: ${m.smallTaps}/${m.tapTargets}` : ''}`)
  for (const problem of problems) console.log(`       ${problem}`)
  await page.close()
}
await browser.close()

const failed = results.filter((r) => r.problems.length)
writeFileSync(join(OUT, 'report.json'), JSON.stringify({ width: WIDTH, routes: results }, null, 1))
console.log(`\n${results.length - failed.length} of ${results.length} screens pass at ${WIDTH}px.`)
if (failed.length) {
  console.log(`FAILED: ${failed.map((r) => r.route).join(', ')}`)
  process.exit(1)
}
