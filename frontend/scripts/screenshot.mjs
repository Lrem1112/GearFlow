#!/usr/bin/env node
/**
 * Build-phase screenshot helper (NOT the final artifact pipeline).
 * Waits for [data-ready="true"], sets the demo session per screen, and hides the
 * dev panel with ?clean=1 unless --keep-panel is passed.
 *
 *   pnpm preview --port 4173          # in another terminal
 *   node scripts/screenshot.mjs       # writes artifacts/screens/*.png
 *   node scripts/screenshot.mjs --only P3
 *
 * Final deliverable screenshots still wait for the §3.4 upstream gate.
 */
import { mkdir } from 'node:fs/promises'
import path from 'node:path'

import { chromium } from 'playwright'

const BASE = process.env.GF_BASE_URL ?? 'http://localhost:4173'
const OUT_DIR = process.env.GF_SHOT_DIR ?? 'artifacts/screens'
const KEEP_PANEL = process.argv.includes('--keep-panel')
const onlyIndex = process.argv.indexOf('--only')
const ONLY = onlyIndex >= 0 ? process.argv[onlyIndex + 1] : ''

const SCREENS = [
  { id: 'P0-login', route: '/login', user: null },
  { id: 'P1-dashboard', route: '/admin/dashboard', user: 'u-manager-li' },
  { id: 'P2-assets', route: '/admin/assets', user: 'u-manager-li' },
  { id: 'P3-review', route: '/admin/review?project=PRJ-0001', user: 'u-manager-zhao' },
  { id: 'P4-inspect', route: '/admin/inspect?project=PRJ-0001', user: 'u-manager-zhao' },
  { id: 'P5-asset-history', route: '/admin/assets/CAM-0001', user: 'u-manager-li' },
  { id: 'P6-projects', route: '/projects?id=PRJ-0001', user: 'u-manager-li' },
  { id: 'P7-apply', route: '/projects/new?project=PRJ-0003&mode=create', user: 'u-member-wu' },
  { id: 'P8-confirm', route: '/projects?id=PRJ-0001&confirm=LINE-0008', user: 'u-manager-li' },
  { id: 'P9-handover', route: '/admin/handover?project=PRJ-0001', user: 'u-manager-zhao' },
  { id: 'P10-users', route: '/admin/users', user: 'u-admin' },
]

const NARROW = [{ id: 'P9-handover-390', route: '/admin/handover?project=PRJ-0001', user: 'u-manager-zhao' }]

const withClean = (route) => (KEEP_PANEL ? route : `${route}${route.includes('?') ? '&' : '?'}clean=1`)

const browser = await chromium.launch()
// Reduced motion keeps entrance animations out of the capture.
const context = await browser.newContext({
  viewport: { width: 1440, height: 900 },
  reducedMotion: 'reduce',
})
const page = await context.newPage()
const errors = []
page.on('console', (message) => {
  if (message.type() === 'error') errors.push(message.text())
})
page.on('pageerror', (error) => errors.push(String(error)))

await mkdir(OUT_DIR, { recursive: true })

/**
 * Park the pointer at the viewport origin and let fonts + entrance motion settle.
 * Playwright keeps the virtual mouse where the previous action left it, so a
 * leftover hover on the top-bar 「重置演示」 button used to alter the P10 capture.
 * A neutral pointer plus a settled layout makes repeated shots byte-identical.
 */
async function settle() {
  await page.mouse.move(0, 0)
  await page.waitForSelector('[data-ready="true"]', { timeout: 20000 })
  await page.evaluate(async () => {
    await document.fonts.ready
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  })
  await page.waitForTimeout(200)
  // The pointer can re-enter a control after layout settles; park it again.
  await page.mouse.move(0, 0)
}

async function capture(screen, viewport) {
  await page.setViewportSize(viewport)
  await page.addInitScript(
    ([key, value]) => {
      if (value) localStorage.setItem(key, value)
      else localStorage.removeItem(key)
    },
    ['gf.currentUser', screen.user],
  )
  await page.goto(`${BASE}${withClean(screen.route)}`, { waitUntil: 'domcontentloaded' })
  await settle()
  if (screen.tab) {
    await page.getByRole('tab', { name: new RegExp(screen.tab) }).click()
    await page.waitForTimeout(300)
    await page.mouse.move(0, 0)
  }
  const file = path.join(OUT_DIR, `${screen.id}.png`)
  await page.screenshot({ path: file })
  console.log(`saved ${file}`)
}

const selected = (list) => (ONLY ? list.filter((screen) => screen.id.startsWith(ONLY)) : list)

for (const screen of selected(SCREENS)) {
  await capture(screen, { width: 1440, height: 900 })
}
for (const screen of selected(NARROW)) {
  await capture(screen, { width: 390, height: 844 })
}

await browser.close()

if (errors.length > 0) {
  console.error(`\n${errors.length} console error(s):`)
  for (const error of errors) console.error(`- ${error}`)
  process.exitCode = 1
} else {
  console.log('\nno console errors')
}
