#!/usr/bin/env node
/**
 * PoC 5 frontend baseline: measure P1/P2/P6 first-screen readiness through the
 * real Caddy entry on the running gfpoc stack. Playwright is loaded from the
 * already-installed frontend/node_modules tree; no npm dependency is added.
 */
import { createRequire } from 'node:module'
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const require = createRequire(new URL('../frontend/package.json', import.meta.url))
const { chromium } = require('playwright')

const HERE = path.dirname(fileURLToPath(import.meta.url))
const REPO_ROOT = path.resolve(HERE, '..')
const RESULTS_DIR = path.join(HERE, 'results')
const OUTPUT_PATH = path.join(RESULTS_DIR, 'poc_05_frontend_perf.json')
const POC5_PATH = path.join(RESULTS_DIR, 'poc_05_deploy_recovery_perf.json')
const BASE_URL = (process.env.GF_POC_BASE_URL ?? 'http://127.0.0.1:8080').replace(/\/$/, '')
const PASSWORD = process.env.BOOTSTRAP_PASSWORD ?? ''
const N = Number(process.env.GF_FCP_N ?? 10)
const TARGET_MS = 2000

const PAGES = [
  {
    code: 'P1',
    label: '管理员总览',
    route: '/admin/dashboard',
    ready: '[data-screen="P1"][data-ready="true"]',
    data: '.status-donut__total',
    dataKind: 'asset-total',
  },
  {
    code: 'P2',
    label: '设备台账',
    route: '/admin/assets',
    ready: '[data-screen="P2"][data-ready="true"]',
    data: '.assets__table tbody tr',
    dataKind: 'asset-rows',
  },
  {
    code: 'P6',
    label: '项目列表',
    route: '/projects',
    ready: '[data-screen="P6"][data-ready="true"]',
    data: '.p6__items .item',
    dataKind: 'project-items',
  },
]

function nowShanghai() {
  const parts = new Intl.DateTimeFormat('sv-SE', {
    timeZone: 'Asia/Shanghai',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  }).formatToParts(new Date())
  const get = (type) => parts.find((part) => part.type === type)?.value ?? '00'
  return `${get('year')}-${get('month')}-${get('day')}T${get('hour')}:${get('minute')}:${get('second')}+08:00`
}

function percentile(values, p) {
  if (values.length === 0) return null
  const sorted = [...values].sort((a, b) => a - b)
  if (sorted.length === 1) return sorted[0]
  const rank = ((sorted.length - 1) * p) / 100
  const low = Math.floor(rank)
  const high = Math.ceil(rank)
  if (low === high) return sorted[low]
  return sorted[low] + (sorted[high] - sorted[low]) * (rank - low)
}

function stats(values) {
  const finite = values.filter((value) => Number.isFinite(value))
  if (finite.length === 0) return null
  const sum = finite.reduce((acc, value) => acc + value, 0)
  return {
    n: finite.length,
    min_ms: Number(Math.min(...finite).toFixed(2)),
    p50_ms: Number(percentile(finite, 50).toFixed(2)),
    p95_ms: Number(percentile(finite, 95).toFixed(2)),
    max_ms: Number(Math.max(...finite).toFixed(2)),
    avg_ms: Number((sum / finite.length).toFixed(2)),
  }
}

async function readScaleB() {
  try {
    const parsed = JSON.parse(await readFile(POC5_PATH, 'utf8'))
    const caseC53 = parsed.cases?.find((item) => item.case_id === 'C5-3')
    const data = caseC53?.observations?.scale_b?.data_before
    if (!data) return null
    return {
      assets: data.assets,
      projects: data.projects,
      reservations: data.reservations,
      asset_status: data.asset_status,
      project_status: data.project_status,
      reservation_status: data.reservation_status,
      membership_seed: caseC53?.observations?.frontend_membership_seed ?? null,
      source: 'poc/results/poc_05_deploy_recovery_perf.json#C5-3.scale_b.data_before',
    }
  } catch {
    return null
  }
}

async function main() {
  if (!PASSWORD) {
    throw new Error('BOOTSTRAP_PASSWORD must be set')
  }
  await mkdir(RESULTS_DIR, { recursive: true })
  const scaleB = await readScaleB()
  if (scaleB && (scaleB.assets < 80 || scaleB.projects < 20)) {
    throw new Error(
      `frontend measurement requires scale B (80 assets / 20+ projects), got ${JSON.stringify(scaleB)}`,
    )
  }

  const startedAt = nowShanghai()
  const browser = await chromium.launch({ headless: true })
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
    reducedMotion: 'reduce',
  })
  const result = {
    poc_id: 'poc_05_frontend_perf',
    title: 'PoC 5：Playwright 首屏加载基线（P1/P2/P6）',
    started_at: startedAt,
    finished_at: null,
    environment: {
      base_url: BASE_URL,
      node: process.version,
      playwright: require('playwright/package.json').version,
      viewport: { width: 1440, height: 900 },
      reduced_motion: 'reduce',
      login_account: 'manager',
      sampling_n_per_page: N,
      target_p95_ms: TARGET_MS,
      scale_b: scaleB,
    },
    pages: [],
    summary: { total_pages: PAGES.length, passed_pages: 0, failed_pages: 0, all_passed: false },
  }

  try {
    const loginPage = await context.newPage()
    const loginErrors = []
    loginPage.on('console', (message) => {
      if (message.type() === 'error') loginErrors.push(`console: ${message.text()}`)
    })
    loginPage.on('pageerror', (error) => loginErrors.push(`pageerror: ${error.message}`))
    await loginPage.goto(`${BASE_URL}/login`, { waitUntil: 'domcontentloaded', timeout: 30_000 })
    await loginPage.waitForSelector('[data-screen="P0"][data-ready="true"]', { timeout: 20_000 })
    await loginPage.fill('#login-account', 'manager')
    await loginPage.fill('#login-password', PASSWORD)
    await loginPage.click('[data-testid="login-submit"]')
    await loginPage.waitForURL('**/admin/dashboard', { timeout: 20_000 })
    await loginPage.waitForSelector('[data-screen="P1"][data-ready="true"]', { timeout: 30_000 })
    result.environment.login_console_errors = loginErrors
    await loginPage.close()

    for (const pageSpec of PAGES) {
      const runs = []
      const errors = []
      for (let index = 1; index <= N; index += 1) {
        const page = await context.newPage()
        const pageErrors = []
        page.on('console', (message) => {
          if (message.type() === 'error') pageErrors.push(`console: ${message.text()}`)
        })
        page.on('pageerror', (error) => pageErrors.push(`pageerror: ${error.message}`))
        try {
          await page.goto(`${BASE_URL}${pageSpec.route}?_fcp=${index}`, {
            waitUntil: 'domcontentloaded',
            timeout: 30_000,
          })
          await page.waitForSelector(pageSpec.ready, { timeout: 30_000 })
          await page.waitForSelector(pageSpec.data, { timeout: 30_000 })
          const dataCount = await page.locator(pageSpec.data).count()
          if (dataCount < 1) {
            throw new Error(`${pageSpec.code} data selector ${pageSpec.data} rendered no rows`)
          }
          await page.evaluate(async () => {
            await document.fonts.ready
            await new Promise((resolve) =>
              requestAnimationFrame(() => requestAnimationFrame(resolve)),
            )
          })
          const appReadyMs = await page.evaluate(() => performance.now())
          await page.waitForLoadState('load', { timeout: 30_000 })
          const navigation = await page.evaluate(() => {
            const entry = performance.getEntriesByType('navigation')[0]
            return {
              domContentLoadedMs: entry?.domContentLoadedEventEnd ?? null,
              loadEventEndMs: entry?.loadEventEnd ?? null,
              responseEndMs: entry?.responseEnd ?? null,
              transferSize: entry?.transferSize ?? null,
            }
          })
          runs.push({
            run: index,
            domContentLoadedMs: Number(navigation.domContentLoadedMs?.toFixed(2) ?? 0),
            loadEventEndMs: Number(navigation.loadEventEndMs?.toFixed(2) ?? 0),
            appReadyMs: Number(appReadyMs.toFixed(2)),
            responseEndMs: Number(navigation.responseEndMs?.toFixed(2) ?? 0),
            transferSize: navigation.transferSize,
            dataCount,
            console_errors: pageErrors,
            page_errors: [],
          })
        } catch (error) {
          errors.push({
            run: index,
            message: error instanceof Error ? error.message : String(error),
            console_errors: pageErrors,
          })
        } finally {
          await page.close()
        }
      }

      const appReadyStats = stats(runs.map((run) => run.appReadyMs))
      const domStats = stats(runs.map((run) => run.domContentLoadedMs))
      const loadStats = stats(runs.map((run) => run.loadEventEndMs))
      const passed =
        errors.length === 0 &&
        runs.length === N &&
        runs.every((run) => run.console_errors.length === 0) &&
        appReadyStats !== null &&
        appReadyStats.p95_ms <= TARGET_MS
      result.pages.push({
        code: pageSpec.code,
        label: pageSpec.label,
        route: pageSpec.route,
        ready_selector: pageSpec.ready,
        data_selector: pageSpec.data,
        data_kind: pageSpec.dataKind,
        n: runs.length,
        runs,
        errors,
        domContentLoaded: domStats,
        loadEventEnd: loadStats,
        appReady: appReadyStats,
        target_ms: TARGET_MS,
        meets_target: passed,
        passed,
      })
    }
  } finally {
    await context.close()
    await browser.close()
    result.finished_at = nowShanghai()
    const passedPages = result.pages.filter((page) => page.passed).length
    result.summary = {
      total_pages: result.pages.length,
      passed_pages: passedPages,
      failed_pages: result.pages.length - passedPages,
      all_passed: result.pages.length === PAGES.length && passedPages === PAGES.length,
    }
    await writeFile(OUTPUT_PATH, `${JSON.stringify(result, null, 2)}\n`, 'utf8')
  }

  for (const page of result.pages) {
    const mark = page.passed ? 'PASS' : 'FAIL'
    console.log(
      `[${mark}] ${page.code} ${page.label}: appReady P95=${page.appReady?.p95_ms ?? 'n/a'}ms ` +
        `(target ${TARGET_MS}ms), n=${page.n}`,
    )
  }
  console.log(
    `poc_05_frontend_perf: ${result.summary.passed_pages}/${result.summary.total_pages} pages passed; ` +
      `evidence -> ${OUTPUT_PATH}`,
  )
  if (!result.summary.all_passed) process.exitCode = 1
}

main().catch(async (error) => {
  console.error(`Frontend PoC failed: ${error instanceof Error ? error.stack : String(error)}`)
  process.exit(1)
})
