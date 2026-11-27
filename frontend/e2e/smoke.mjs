/**
 * GOTHAM INDIA — browser smoke test (Playwright, headless Chromium).
 *
 * Verifies the real application end to end against a running stack:
 *   sign-in → every primary section renders → exercise replay reconstructs a picture →
 *   the map initialises → assistant answers with citations → search returns hits → sign-out.
 *
 * Usage:  node e2e/smoke.mjs [baseURL]
 * Default baseURL: http://127.0.0.1:8099
 *
 * The selectors here were read off the running app, not assumed. The console-error and
 * failed-request checks are the ones that catch real breakage (a MapLibre worker 404 was
 * found this way), so treat a failure there as a defect rather than test flake.
 */
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'

const BASE = process.argv[2] ?? 'http://127.0.0.1:8099'
const SHOTS = 'e2e/screenshots'
mkdirSync(SHOTS, { recursive: true })

const results = []
const errors = []

function check(name, ok, detail = '') {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ` — ${detail}` : ''}`)
}

const browser = await chromium.launch({ args: ['--no-sandbox'] })
const page = await browser.newPage({ viewport: { width: 1600, height: 1000 }, deviceScaleFactor: 1 })

// Expected authorisation refusals (403/401) are part of the product: role-restricted panels
// surface an explanatory banner. They are not defects; genuine JS errors are.
const EXPECTED = /Failed to load resource: the server responded with a status of (401|403)\b/
const failures = []
page.on('console', (m) => { if (m.type() === 'error' && !EXPECTED.test(m.text())) errors.push(m.text()) })
page.on('pageerror', (e) => errors.push(String(e)))
page.on('response', (r) => { if (r.status() >= 400) failures.push(`${r.status()} ${r.url()}`) })

try {
  // ---- sign in ----
  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.screenshot({ path: `${SHOTS}/01-login.png` })
  check('login screen renders', await page.locator('text=Welcome to VEGA').isVisible())

  await page.fill('#email', 'analyst@gotham-demo.in')
  await page.fill('#password', 'Gotham@2026')
  await page.click('button:has-text("Sign In")')
  await page.waitForSelector('.shell', { timeout: 20000 })
  check('authenticated shell loads', await page.locator('.topbar').isVisible())

  // ---- every primary section renders with its expected heading ----
  const sections = [
    ['Home', '/', 'Home'],
    ['Data', '/data', 'Data Management'],
    ['Ask VEGA', '/ask', 'Ask VEGA & Universal Search'],
    ['Explore', '/explore', 'Geospatial Explorer'],
    ['Replay', '/replay', 'Exercise replay'],
    ['Investigations', '/investigations', 'Investigations & Case Management'],
  ]
  for (const [label, path, expected] of sections) {
    await page.click(`.nav-item:has-text("${label}")`)
    await page.waitForURL((u) => u.pathname === path, { timeout: 15000 })
    await page.waitForTimeout(900)
    const heading = (await page.locator('.page-title').innerText()).trim()
    check(`section ${path} renders`, heading.includes(expected), `heading="${heading}"`)
    if (path === '/explore' || path === '/replay') {
      await page.screenshot({ path: `${SHOTS}/02-${label.toLowerCase().replace(/\s+/g, '-')}.png` })
    }
  }

  // ---- exercise replay: the core PS-1 capability ----
  await page.click('.nav-item:has-text("Replay")')
  await page.waitForURL((u) => u.pathname === '/replay', { timeout: 15000 })
  await page.waitForTimeout(2500)

  const kpis = await page.locator('.kpi-value').allInnerTexts()
  check('replay shows the seeded exercise', kpis.length > 0 && kpis[0].trim() === '3', `tracks=${kpis[0]}`)

  const readCounts = async () => {
    const txt = await page.locator('main').innerText()
    const m = txt.match(/(\d+) reporting[\s\S]*?(\d+) stale[\s\S]*?(\d+) not yet seen/)
    return m ? m.slice(1, 4).join('/') : null
  }

  const scrubTo = async (fraction) => {
    await page.locator('input[type=range]').evaluate((el, f) => {
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
      setter.call(el, String(Math.round(Number(el.max) * f)))
      el.dispatchEvent(new Event('input', { bubbles: true }))
    }, fraction)
    await page.waitForTimeout(900)
  }

  await scrubTo(0)
  const atStart = await readCounts()
  check('replay start shows tracks not yet seen', atStart === '1/0/2', `counts=${atStart}`)

  // ~42% of the window: all three tracks have a fix within the staleness threshold.
  await scrubTo(0.42)
  const atMid = await readCounts()
  check('replay shows a complete picture when every track is reporting', atMid === '3/0/0', `counts=${atMid}`)

  // ~55%: TRK-C sits inside its own 135s gap, so it must read stale rather than be
  // interpolated across the hole. This is the behaviour the feature exists to show.
  await scrubTo(0.55)
  const inGap = await readCounts()
  check('replay marks a track stale while inside its own gap', inGap === '2/1/0', `counts=${inGap}`)

  await scrubTo(1)
  const atEnd = await readCounts()
  check('replay end shows stale tracks', atEnd === '1/2/0', `counts=${atEnd}`)

  // Counts must never flash a false zero while a frame is refetching.
  const countsStable = await page.evaluate(async () => {
    const read = () => {
      const t = document.querySelector('main').innerText
      const m = t.match(/(\d+) reporting[\s\S]*?(\d+) stale[\s\S]*?(\d+) not yet seen/)
      return m ? Number(m[1]) + Number(m[2]) + Number(m[3]) : -1
    }
    const seen = []
    for (let i = 0; i < 12; i++) {
      seen.push(read())
      await new Promise((r) => setTimeout(r, 120))
    }
    return { allPositive: seen.every((n) => n === 3), seen: [...new Set(seen)] }
  })
  check('replay never flashes an empty picture', countsStable.allPositive, `track totals=${countsStable.seen}`)

  // The seeded exercise contains a genuine mid-track gap, which must be shown not hidden.
  await page.locator('.card button[style*="text-align: left"]:has-text("TRK-C")').click()
  await page.waitForTimeout(1000)
  const detail = await page.locator('main').innerText()
  check('track detail reports the internal gap', /135s/.test(detail), detail.match(/\d+s\s/)?.[0] ?? '')
  check('track detail states the normal cadence', /Normal reporting interval is 30s/.test(detail))
  await page.screenshot({ path: `${SHOTS}/03-replay-gap.png` })

  // ---- map: a canvas plus no worker error is what "the map works" means ----
  await page.click('.nav-item:has-text("Explore")')
  await page.waitForURL((u) => u.pathname === '/explore', { timeout: 15000 })
  await page.waitForTimeout(3000)
  const canvasCount = await page.locator('.map-shell canvas').count()
  check('maplibre canvas initialised', canvasCount > 0, `${canvasCount} canvas`)
  const mapText = await page.locator('main').innerText()
  check('map reports features', /\d+\s+features/.test(mapText), mapText.match(/\d+\s+features/)?.[0] ?? '')
  await page.screenshot({ path: `${SHOTS}/04-explore-map.png` })

  // ---- assistant grounded answer ----
  await page.click('.nav-item:has-text("Ask VEGA")')
  await page.waitForURL((u) => u.pathname === '/ask', { timeout: 15000 })
  await page.waitForTimeout(700)
  await page.fill('input[placeholder*="Ask VEGA anything"]', 'Summarise the tactical status of Strategic River Crossing Bridge Mahanadi-03.')
  // Exact text: `has-text("Ask")` also matches the \"Ask VEGA (AI Intelligence Co-Pilot)\" tab,
  // which only switches tabs and never submits the question.
  await page.getByRole('button', { name: 'Ask', exact: true }).click()
  await page.waitForSelector('.assistant-msg', { timeout: 30000 })
  await page.waitForTimeout(1500)
  const answerText = await page.locator('.assistant-msg').first().innerText()
  const cites = await page.locator('.assistant-msg .cite').count()
  check('assistant returns citations', cites > 0, `${cites} citations`)
  check('assistant answer names the cited record', /Mahanadi/.test(answerText))
  await page.screenshot({ path: `${SHOTS}/05-assistant.png` })

  // ---- search ----
  // Universal search is its own tab with its own field; the topbar box is global search.
  await page.click('button:has-text("Advanced Search")')
  await page.waitForTimeout(600)
  await page.fill('input[placeholder*="Search across all entities"]', 'embankment relief')
  await page.getByRole('button', { name: 'Search', exact: true }).click()
  await page.waitForTimeout(2000)
  const searchText = await page.locator('main').innerText()
  const matches = Number(searchText.match(/Advanced Search \((\d+) matches\)/)?.[1] ?? 0)
  check('search returns ranked hits', matches > 0, `${matches} matches`)

  // ---- sign out ----
  await page.click('.topbar button:has-text("Analyst")')
  await page.waitForTimeout(400)
  await page.click('button:has-text("Sign out")')
  await page.waitForSelector('text=Welcome to VEGA', { timeout: 15000 })
  check('sign-out returns to login', true)

  check('no uncaught browser errors', errors.length === 0, errors.slice(0, 3).join(' | '))
  const unexpected = failures.filter((f) => !/^(401|403) /.test(f))
  check('no unexpected failed requests', unexpected.length === 0, unexpected.slice(0, 3).join(' | '))
  console.log(`
HTTP responses >=400 (expected authorisation refusals included): ${failures.length}`)
  for (const f of failures.slice(0, 8)) console.log(`  · ${f}`)
} catch (e) {
  check('smoke run completed', false, String(e).slice(0, 300))
} finally {
  await browser.close()
}

const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length}/${results.length} checks passed`)
process.exit(failed.length === 0 ? 0 : 1)
