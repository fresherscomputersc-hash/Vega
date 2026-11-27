/**
 * VEGA — browser smoke test (Playwright, headless Chromium).
 *
 * Rehearses the one story this product tells, end to end, against a running stack:
 *
 *   sign in → replay a recorded exercise → watch a track go stale inside its own gap →
 *   record a finding against the observation on screen → a reviewer approves it →
 *   the report states how much of itself resolves to stored rows → the chain verifies.
 *
 * Usage:  node e2e/smoke.mjs [baseURL]
 * Default baseURL: http://127.0.0.1:8000
 *
 * The console-error and failed-request checks found a real MapLibre worker 404 once. They are
 * the most valuable lines in this file: treat a failure there as a defect, not as flake.
 *
 * Assertions are on DOM text and counts, never on pixels. The expected counts below were
 * derived from the seeded recording, not guessed: EX-ALPHA is a 405s window with a 30s
 * cadence, TRK-A reports 0-330s, TRK-B stops after 180s, and TRK-C has a 135s hole
 * between 135s and 270s.
 */
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'

const BASE = process.argv[2] ?? 'http://127.0.0.1:8000'
const SHOTS = 'e2e/screenshots'
mkdirSync(SHOTS, { recursive: true })

const results = []
const errors = []
const failures = []

// Findings are append-only, so a second run of this file would otherwise try to approve the
// finding the first run already decided. Every statement written here carries this token,
// which makes the run's own finding unambiguous and keeps the suite re-runnable against a
// database that is not reset between runs.
const RUN = process.env.SMOKE_RUN_ID ?? String(Date.now()).slice(-6)
const STATEMENT = `TRK-C stops reporting for 135 seconds mid-track (run ${RUN})`

function check(name, ok, detail = '') {
  results.push({ name, ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${detail ? ` — ${detail}` : ''}`)
}

// Expected authorisation refusals (401/403) are part of the product: a role-restricted
// surface answers with an explanation. They are not defects; genuine JS errors are.
const EXPECTED = /Failed to load resource: the server responded with a status of (401|403)\b/

function watch(page, tag) {
  page.on('console', (m) => {
    if (m.type() === 'error' && !EXPECTED.test(m.text())) errors.push(`[${tag}] ${m.text()}`)
  })
  page.on('pageerror', (e) => errors.push(`[${tag}] ${String(e)}`))
  page.on('response', (r) => {
    if (r.status() >= 400) failures.push(`[${tag}] ${r.status()} ${r.url()}`)
  })
}

async function signIn(page, email) {
  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.fill('#email', email)
  await page.fill('#password', 'Gotham@2026')
  await page.click('button:has-text("Sign In")')
  await page.waitForSelector('.shell', { timeout: 20000 })
}

const browser = await chromium.launch({ args: ['--no-sandbox'] })

try {
  // =========================================================== analyst: replay
  const ctxA = await browser.newContext({ viewport: { width: 1600, height: 1000 } })
  const page = await ctxA.newPage()
  watch(page, 'analyst')

  await page.goto(BASE, { waitUntil: 'networkidle' })
  await page.screenshot({ path: `${SHOTS}/01-login.png` })
  check('login screen renders', await page.locator('text=Welcome to VEGA').isVisible())
  check(
    'brand sub-line describes exercise review',
    /AIRSPACE EXERCISE REVIEW/.test(await page.locator('.brand-sub').first().innerText()),
  )

  await signIn(page, 'analyst@gotham-demo.in')
  await page.waitForTimeout(2500)
  check('authenticated shell loads', await page.locator('.topbar').isVisible())

  // ---- navigation is exactly three surfaces (+ gated administration) ----
  const navLabels = (await page.locator('.nav-item').allInnerTexts()).map((t) => t.trim())
  check(
    'navigation offers three surfaces',
    navLabels.join(',') === 'Exercises,Reviews,Audit',
    navLabels.join(','),
  )
  check(
    'administration is hidden from an analyst',
    !navLabels.includes('Administration'),
  )

  // ---- replay reconstructs the seeded exercise ----
  const heading = (await page.locator('.page-title').innerText()).trim()
  check('replay screen renders', heading === 'Exercise replay', `heading="${heading}"`)

  const kpis = await page.locator('.kpi-value').allInnerTexts()
  check('replay shows the three seeded tracks', kpis[0]?.trim() === '3', `tracks=${kpis[0]}`)
  check('replay shows the observation count', kpis[1]?.trim() === '23', `observations=${kpis[1]}`)

  // Counts render through a chip, which formats thousands ("1,024"). Strip separators.
  const readCounts = async () => {
    const txt = await page.locator('main').innerText()
    const m = txt.match(/([\d,]+)\s+reporting[\s\S]*?([\d,]+)\s+stale[\s\S]*?([\d,]+)\s+not yet seen/)
    return m ? m.slice(1, 4).map((n) => n.replace(/,/g, '')).join('/') : null
  }

  // Move the scrubber and wait for the frame *this* move causes. The input is debounced by
  // 220 ms and the query keeps the previous frame while it refetches, so a fixed sleep can
  // read the frame before the move — which is how this check first failed.
  const scrubTo = async (fraction) => {
    const range = page.locator('input[type=range]').first()
    const max = Number(await range.getAttribute('max'))
    const target = String(Math.round(max * fraction))
    if ((await range.inputValue()) === target) {
      await page.waitForTimeout(300)
      return readCounts()
    }
    await page.waitForLoadState('networkidle')
    const settled = page.waitForResponse(
      (r) => /\/replay\?/.test(r.url()) && r.status() === 200,
      { timeout: 20000 },
    )
    await range.evaluate((el, v) => {
      const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value').set
      setter.call(el, v)
      el.dispatchEvent(new Event('input', { bubbles: true }))
    }, target)
    await settled
    await page.waitForTimeout(350)
    return readCounts()
  }

  const atStart = await scrubTo(0)
  check('replay start shows two tracks not yet seen', atStart === '1/0/2', `counts=${atStart}`)

  // ~42% of 405s = 170s: every track has a fix inside the 45s staleness threshold.
  const atMid = await scrubTo(0.42)
  check('replay shows a complete picture when all report', atMid === '3/0/0', `counts=${atMid}`)

  // ~55% = 223s: TRK-C's last fix was at 135s, so it is 88s old — stale. The replay must
  // say so rather than interpolate across the hole.
  const inGap = await scrubTo(0.55)
  check('replay marks a track stale inside its own gap', inGap === '2/1/0', `counts=${inGap}`)

  const atEnd = await scrubTo(1)
  check('replay end shows the silent tail as stale', atEnd === '1/2/0', `counts=${atEnd}`)

  // Counts must never flash a false zero while a frame is refetching.
  const countsStable = await page.evaluate(async () => {
    const read = () => {
      const t = document.querySelector('main').innerText
      const m = t.match(/([\d,]+)\s+reporting[\s\S]*?([\d,]+)\s+stale[\s\S]*?([\d,]+)\s+not yet seen/)
      return m ? m.slice(1, 4).reduce((a, n) => a + Number(n.replace(/,/g, '')), 0) : -1
    }
    const seen = []
    for (let i = 0; i < 12; i++) {
      seen.push(read())
      await new Promise((r) => setTimeout(r, 120))
    }
    return { alwaysThree: seen.every((n) => n === 3), distinct: [...new Set(seen)] }
  })
  check(
    'replay never flashes an empty picture',
    countsStable.alwaysThree,
    `track totals=${countsStable.distinct}`,
  )

  // ---- the gap must be visible in the track detail ----
  await page.locator('.card button:has-text("TRK-C")').first().click()
  await page.waitForTimeout(1200)
  const detail = await page.locator('main').innerText()
  check('track detail reports the 135s internal gap', /135s/.test(detail))
  check('track detail states the normal cadence', /Normal reporting interval is 30s/.test(detail))
  await page.screenshot({ path: `${SHOTS}/02-replay-gap.png` })

  // ---- map: a canvas and no worker error is what "the map works" means ----
  const canvasCount = await page.locator('.map-shell canvas').count()
  check('maplibre canvas initialised', canvasCount > 0, `${canvasCount} canvas`)

  // ---- record a finding against the observation on screen ----
  // This is the capability the whole product exists for: seeing something and recording it
  // are the same act, in one place, with the citation pinned to the fix under inspection.
  const form = page.locator('.card:has-text("Record a finding")').first()
  check('finding form is available from the replay screen', await form.isVisible())

  const statement = STATEMENT
  await form.locator('textarea').fill(statement)
  await page.waitForTimeout(200)
  const citeLine = await form.innerText()
  check(
    'the citation is pinned to the selected fix before submit',
    /citing TRK-C · \d{2}:\d{2}:\d{2}Z/.test(citeLine),
    citeLine.match(/citing[^\n]*/)?.[0] ?? '',
  )

  await form.locator('button:has-text("Record finding")').click()
  await page.waitForTimeout(1500)
  const afterSubmit = await form.locator('textarea').inputValue()
  const toast = await page.locator('.toast').count()
  check(
    'a finding is recorded from the replay screen',
    afterSubmit === '' || toast > 0,
    `textarea cleared=${afterSubmit === ''} toast=${toast}`,
  )
  await page.screenshot({ path: `${SHOTS}/03-finding-recorded.png` })

  // ---- reviews list ----
  await page.click('.nav-item:has-text("Reviews")')
  await page.waitForURL((u) => u.pathname === '/reviews', { timeout: 15000 })
  await page.waitForTimeout(1200)
  check(
    'reviews list renders',
    (await page.locator('.page-title').innerText()).trim() === 'Reviews',
  )
  check(
    'the seeded review is listed',
    /EX-ALPHA review/.test(await page.locator('main').innerText()),
  )

  await page.locator('tbody tr').first().click()
  await page.waitForURL((u) => /^\/reviews\/[0-9a-f-]{8,}$/.test(u.pathname), { timeout: 15000 })
  const reviewId = page.url().split('/reviews/')[1]
  await page.waitForTimeout(1200)

  const reviewText = await page.locator('main').innerText()
  check('review workspace renders its statements', /TRK-C reporting has an internal gap/.test(reviewText))
  check(
    'a reviewer-only control is hidden from an analyst',
    (await page.locator('button:has-text("needs revision")').count()) === 0,
  )

  // ========================================================== reviewer: decide
  const ctxB = await browser.newContext({ viewport: { width: 1600, height: 1000 } })
  const rpage = await ctxB.newPage()
  watch(rpage, 'reviewer')

  await signIn(rpage, 'reviewer@gotham-demo.in')
  await rpage.goto(`${BASE}/reviews/${reviewId}`, { waitUntil: 'networkidle' })
  await rpage.waitForTimeout(1500)
  check(
    'a reviewer sees the decision controls',
    (await rpage.locator('button:has-text("needs revision")').count()) > 0,
  )

  // Approve the finding this run just recorded. It is guaranteed pending and guaranteed to
  // carry a real citation, so the click exercises the evidence gate instead of finding the
  // button already disabled by a previous run.
  const approve = rpage
    .locator('div[style*="border-bottom"]', { hasText: `run ${RUN}` })
    .first()
    .locator('button', { hasText: /^approved$/ })
  await approve.click()
  await rpage.waitForTimeout(1800)

  const decidedText = await rpage.locator('main').innerText()
  check(
    'the approved finding flips to approved',
    new RegExp(`approved by reviewer@gotham-demo\\.in`).test(decidedText),
  )
  // The gate explains a refusal in a banner, not in prose. Asserting on the whole page would
  // match the seeded assumption's description ("...cannot be approved until evidence is
  // attached"), which is copy, not a refusal.
  check(
    'no gate refusal is shown for a resolving citation',
    (await rpage.locator('.banner[role="alert"]').count()) === 0,
  )
  await rpage.screenshot({ path: `${SHOTS}/04-review-approved.png` })

  // ============================================================ report: compile
  await page.goto(`${BASE}/reviews/${reviewId}/report`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(1800)
  const reportText = await page.locator('.report-doc').innerText()

  check('the report renders as a document', await page.locator('.report-doc').isVisible())
  check(
    'the report states its own traceability',
    /Traceability: \d+ of \d+ statements resolve to stored rows \(\d+%\)/.test(reportText),
    reportText.match(/Traceability: [^\n]*/)?.[0] ?? '',
  )
  check(
    'the approved statement appears with its citation table',
    new RegExp(`run ${RUN}`).test(reportText) && /TRK-C/.test(reportText),
    `statement=${new RegExp(`run ${RUN}`).test(reportText)} track=${/TRK-C/.test(reportText)}`,
  )
  check(
    'the report states its scope fence',
    /makes no claim about intent and offers no engagement recommendation/.test(reportText),
  )
  check(
    'unapproved statements are excluded, not silently dropped',
    /not in the report body/.test(reportText),
  )

  // ---- print path: the deliverable must print without the shell ----
  await page.emulateMedia({ media: 'print' })
  const sidebarDisplay = await page.locator('.sidebar').evaluate(
    (el) => window.getComputedStyle(el).display,
  )
  check('print media hides the navigation chrome', sidebarDisplay === 'none', `display=${sidebarDisplay}`)
  await page.screenshot({ path: `${SHOTS}/05-report-print.png` })
  await page.emulateMedia({ media: 'screen' })

  // ---- the markdown export is authenticated, so it must not be a plain href ----
  const mdStatus = await page.evaluate(async (id) => {
    const token = JSON.parse(localStorage.getItem('vega-session') || '{}')?.state?.token
    const res = await fetch(`/api/v1/reviews/${id}/report.md`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    const body = await res.text()
    return { status: res.status, hasTrace: /Traceability: \d+ of \d+/.test(body) }
  }, reviewId)
  check('the .md export returns a traceable document', mdStatus.status === 200 && mdStatus.hasTrace, JSON.stringify(mdStatus))

  // =============================================================== admin: chain
  const ctxC = await browser.newContext({ viewport: { width: 1600, height: 1000 } })
  const apage = await ctxC.newPage()
  watch(apage, 'admin')

  await signIn(apage, 'admin@gotham-demo.in')
  await apage.waitForTimeout(800)
  const adminNav = (await apage.locator('.nav-item').allInnerTexts()).map((t) => t.trim())
  check('administration is offered to a platform administrator', adminNav.includes('Administration'))

  await apage.click('.nav-item:has-text("Audit")')
  await apage.waitForURL((u) => u.pathname === '/audit', { timeout: 15000 })
  // Wait for the rows themselves. A fixed sleep here raced the query: the log endpoint took
  // 2.6s on a cold start against 120 rows, so the count ran before the table existed and the
  // suite reported "0 rows" for a page that renders fine.
  const auditRows = apage.locator('tbody tr')
  await auditRows.first().waitFor({ state: 'visible', timeout: 20000 })
  check(
    'audit log renders recorded events',
    (await auditRows.count()) > 0,
    `${await auditRows.count()} rows`,
  )

  await apage.click('button:has-text("Verify chain")')
  // Same reasoning: the banner is the assertion, so wait for the banner.
  const verifyBanner = apage.locator('.banner[role="status"]')
  await verifyBanner.waitFor({ state: 'visible', timeout: 30000 })
  const verifyText = await apage.locator('main').innerText()
  check(
    'the hash chain verifies',
    /All \d+ events verify against the chain/.test(verifyText),
    verifyText.match(/All \d+ events verify[^\n]*/)?.[0] ?? '',
  )
  await apage.screenshot({ path: `${SHOTS}/06-audit-verified.png` })

  // ============================================================== sign out
  await page.goto(`${BASE}/`, { waitUntil: 'networkidle' })
  await page.waitForTimeout(800)
  await page.click('.topbar button:has-text("Exercise")')
  await page.waitForTimeout(400)
  await page.click('button:has-text("Sign out")')
  await page.waitForSelector('text=Welcome to VEGA', { timeout: 15000 })
  check('sign-out returns to login', true)

  // ---- global hygiene ----
  check('no uncaught browser errors', errors.length === 0, errors.slice(0, 3).join(' | '))
  const unexpected = failures.filter((f) => !/^(401|403) /.test(f.replace(/^\[[^\]]+\] /, '')))
  check('no unexpected failed requests', unexpected.length === 0, unexpected.slice(0, 3).join(' | '))
  console.log(`\nHTTP responses >=400 (expected authorisation refusals included): ${failures.length}`)
  for (const f of failures.slice(0, 8)) console.log(`  · ${f}`)
} catch (e) {
  check('smoke run completed', false, String(e).slice(0, 300))
} finally {
  await browser.close()
}

const failed = results.filter((r) => !r.ok)
console.log(`\n${results.length - failed.length}/${results.length} checks passed`)
process.exit(failed.length === 0 ? 0 : 1)
