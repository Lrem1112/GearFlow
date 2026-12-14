import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'
import { createServer as createViteServer } from 'vite'

import { startContractServer } from './contract-server.mjs'

const FRONTEND_ROOT = fileURLToPath(new URL('../..', import.meta.url))
const VITE_CONFIG_PATH = fileURLToPath(new URL('../../vite.config.ts', import.meta.url))

// Minimal valid 1x1 PNG buffer (68 bytes).
const TINY_PNG = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==',
  'base64',
)

async function startVite(overrides = {}) {
  const server = await createViteServer({
    configFile: VITE_CONFIG_PATH,
    root: FRONTEND_ROOT,
    logLevel: 'silent',
    ...overrides,
  })
  await server.listen()
  const resolved = server.resolvedUrls?.local?.[0]
  assert.ok(resolved, 'Vite dev server failed to bind a local URL')
  const baseUrl = resolved.endsWith('/') ? resolved.slice(0, -1) : resolved
  return { server, baseUrl }
}

async function waitForReadyScreen(page, screenCode) {
  const locator = screenCode ? `[data-ready="true"][data-screen="${screenCode}"]` : '[data-ready="true"]'
  await page.waitForSelector(locator, { timeout: 15_000 })
}

async function assertNoHorizontalOverflow(page, label) {
  const dims = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    innerWidth: window.innerWidth,
  }))
  assert.ok(
    dims.scrollWidth <= dims.innerWidth + 1,
    `${label}: horizontal overflow detected (scrollWidth=${dims.scrollWidth}, innerWidth=${dims.innerWidth})`,
  )
}

async function runSuiteA(browser) {
  console.log('[E2E Suite A] Mock mode desktop (1440x900) & narrow mobile (390x844)')
  const { server: vite, baseUrl } = await startVite({
    server: { host: '127.0.0.1', port: 0, strictPort: false },
  })

  try {
    // 1. Desktop flow (1440x900)
    const desktopCtx = await browser.newContext({ viewport: { width: 1440, height: 900 } })
    const page = await desktopCtx.newPage()
    const errors = []
    page.on('pageerror', (err) => errors.push(err.message))

    await page.goto(`${baseUrl}/login`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P0')
    await page.fill('#login-account', 'u-manager-zhao')
    await page.click('[data-testid="login-submit"]')
    await page.waitForURL('**/admin/dashboard', { timeout: 10_000 })
    await waitForReadyScreen(page, 'P1')
    const nearProjectsText = await page.locator('.proj-grid').innerText().catch(() => '')
    assert.equal(nearProjectsText.includes('PRJ-0003'), false, 'P1 must not link inaccessible draft project PRJ-0003')

    await page.goto(`${baseUrl}/admin/review?project=PRJ-0002`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P3')

    await page.goto(`${baseUrl}/admin/handover?project=PRJ-0001`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P9')

    // P9: swap details collapsed by default, and disabled-looking submit stays clickable to reveal error state.
    const swapOpenDesktop = await page.locator('#p9-panel-swap').evaluate((el) => el.hasAttribute('open'))
    assert.equal(swapOpenDesktop, false, 'P9 emergency swap <details> must start collapsed')
    const checkoutSubmit = page.locator('[data-testid="p9-checkout-submit"]')
    assert.equal(await checkoutSubmit.getAttribute('aria-disabled'), 'true')
    assert.equal(await checkoutSubmit.evaluate((el) => el.hasAttribute('disabled')), false)
    await checkoutSubmit.click({ force: true })
    await page.waitForSelector('.p9__actions-gaps.is-error', { timeout: 3_000 })
    await page.waitForSelector('.p9__error', { timeout: 3_000 })

    // P9: fixing the missing item / proof clears the client-side formError automatically.
    await page.locator('#p9-panel-checkout input[type="checkbox"]:not(:disabled)').first().check()
    await page.waitForSelector('.p9__error', { state: 'detached', timeout: 3_000 })
    await checkoutSubmit.click({ force: true })
    await page.waitForSelector('.p9__error', { timeout: 3_000 })
    await page.click('input[name="p9-proof"][value="location"]')
    await page.fill('#p9-location', 'A 柜-02 格')
    await page.waitForSelector('.p9__error', { state: 'detached', timeout: 3_000 })
    assert.equal(await checkoutSubmit.getAttribute('aria-disabled'), null)

    // Inbox <dialog> open/close check + guarantee body/html overflow stays untouched.
    const initialOverflow = await page.evaluate(() => ({
      html: getComputedStyle(document.documentElement).overflow,
      body: getComputedStyle(document.body).overflow,
    }))
    await page.click('[data-testid="inbox-bell"]')
    await page.waitForSelector('dialog[open]', { timeout: 5_000 })
    const duringDialog = await page.evaluate(() => ({
      html: getComputedStyle(document.documentElement).overflow,
      body: getComputedStyle(document.body).overflow,
      mainLocked: document.getElementById('main')?.classList.contains('is-locked') ?? false,
    }))
    assert.equal(duringDialog.mainLocked, true, '#main must carry .is-locked while dialog is open')
    assert.equal(duringDialog.html, initialOverflow.html, 'html overflow must not change')
    assert.equal(duringDialog.body, initialOverflow.body, 'body overflow must not change')
    await page.keyboard.press('Escape')
    await page.waitForSelector('dialog[open]', { state: 'detached', timeout: 5_000 })

    // P4: default inspect step -> manual switch to receive -> receiving remaining items auto-switches to inspect.
    await page.goto(`${baseUrl}/admin/inspect?project=PRJ-0001`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P4')
    assert.equal(
      await page.locator('[data-testid="p4-step-inspect"]').getAttribute('aria-pressed'),
      'true',
      'P4 must open on step 2 when awaiting_inspection lines exist',
    )
    await page.click('[data-testid="p4-step-receive"]')
    assert.equal(
      await page.locator('[data-testid="p4-step-receive"]').getAttribute('aria-pressed'),
      'true',
    )
    await page.waitForSelector('.ins__receive', { timeout: 3_000 })
    await page.click('.ins__receive button:has-text("全选")')
    await page.fill('.ins__proof input[type="text"]', '库房待验区-02')
    await page.click('[data-testid="p4-receive"]')
    await page.waitForSelector('[data-testid="p4-step-inspect"][aria-pressed="true"]', { timeout: 10_000 })

    assert.deepEqual(errors, [], `Desktop Suite A caught uncaught pageerrors: ${errors.join('; ')}`)
    await desktopCtx.close()

    // 2. Narrow mobile layout check (390x844)
    const mobileCtx = await browser.newContext({ viewport: { width: 390, height: 844 } })
    const mPage = await mobileCtx.newPage()
    const mErrors = []
    mPage.on('pageerror', (err) => mErrors.push(err.message))

    await mPage.goto(`${baseUrl}/login`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(mPage, 'P0')
    await assertNoHorizontalOverflow(mPage, 'P0 @390px')

    await mPage.fill('#login-account', 'u-manager-zhao')
    await mPage.click('[data-testid="login-submit"]')
    await mPage.waitForURL('**/admin/dashboard', { timeout: 10_000 })
    await waitForReadyScreen(mPage, 'P1')

    await mPage.goto(`${baseUrl}/admin/review?project=PRJ-0002`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(mPage, 'P3')
    await assertNoHorizontalOverflow(mPage, 'P3 @390px')

    await mPage.goto(`${baseUrl}/admin/handover?project=PRJ-0001`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(mPage, 'P9')
    assert.equal(
      await mPage.locator('#p9-panel-swap').evaluate((el) => el.hasAttribute('open')),
      false,
    )
    await mPage.click('#p9-panel-swap summary')
    await mPage.waitForSelector('#p9-panel-swap .p9__cards', { timeout: 3_000 })
    assert.equal(await mPage.locator('#p9-panel-swap .p9__table').count(), 0)
    await assertNoHorizontalOverflow(mPage, 'P9 @390px')

    assert.deepEqual(mErrors, [], `Mobile Suite A caught uncaught pageerrors: ${mErrors.join('; ')}`)
    await mobileCtx.close()
  } finally {
    await vite.close()
  }
}

async function runSuiteB(browser) {
  console.log('[E2E Suite B] Real mode against OpenAPI contract-server.mjs')
  const contract = await startContractServer()
  const { server: vite, baseUrl } = await startVite({
    define: {
      'import.meta.env.VITE_API_MODE': JSON.stringify('real'),
      'import.meta.env.VITE_ENABLE_DEMO_TOOLS': JSON.stringify('false'),
    },
    server: {
      host: '127.0.0.1',
      port: 0,
      strictPort: false,
      proxy: {
        '/api': {
          target: contract.baseUrl,
          changeOrigin: true,
        },
      },
    },
  })

  try {
    const context = await browser.newContext({ viewport: { width: 1280, height: 860 } })
    const page = await context.newPage()
    const pageErrors = []
    page.on('pageerror', (err) => pageErrors.push(err.message))

    // 1. Login with password + GET /api/auth/me reload restoration
    await page.goto(`${baseUrl}/login`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P0')
    assert.equal(await page.locator('[data-testid="demo-account-switcher"]').count(), 0)

    await page.fill('#login-account', 'u-manager-zhao')
    await page.fill('#login-password', 'demo-pass')
    await page.click('[data-testid="login-submit"]')
    await page.waitForURL('**/admin/dashboard', { timeout: 10_000 })
    await waitForReadyScreen(page, 'P1')

    const mAfterLogin = contract.getMetrics()
    assert.ok(mAfterLogin.totalRequests > 0, 'Requests must hit contract-server.mjs')
    assert.ok(
      mAfterLogin.loginPasswordsSeen.some((entry) => entry.account === 'u-manager-zhao' && entry.hasPassword),
      'Login must transmit password to /api/auth/login',
    )

    // Reload and verify GET /api/auth/me restores session cleanly without forcing re-login
    await page.reload({ waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P1')
    assert.ok(page.url().includes('/admin/dashboard'), 'Reload must keep session via /api/auth/me')

    // 2. One-shot 403 CSRF_INVALID -> transparent CSRF re-prime & single retry success
    await page.goto(`${baseUrl}/admin/review?project=PRJ-0002`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P3')
    const csrfBefore = contract.getMetrics().csrfRefreshes
    contract.setFault('csrfInvalidOnce', true)

    await page.click('[data-testid="review-batch-review"]')
    await page.waitForSelector('dialog[open]', { timeout: 5_000 })
    await page.click('dialog[open] button.gf-btn--primary')
    await page.waitForSelector('[data-testid="review-feedback"]', { timeout: 10_000 })
    const feedbackAfterCsrfRetry = await page.locator('[data-testid="review-feedback"]').innerText()
    assert.ok(
      feedbackAfterCsrfRetry.includes('已核查 2 行'),
      `Expected transparent CSRF retry success feedback, got: ${feedbackAfterCsrfRetry}`,
    )
    const mAfterReview = contract.getMetrics()
    assert.ok(mAfterReview.csrfRefreshes > csrfBefore, 'CSRF token must have been re-primed after 403')
    assert.ok(
      mAfterReview.idempotencyKeys.some((k) => k.route === '/requests/REQ-0004/batch-review' && k.key.length > 0),
      'Mutating request must carry Idempotency-Key',
    )

    // 3. 409 CONFLICT_VERSION + latest_state auto-refresh
    contract.reset()
    await page.goto(`${baseUrl}/admin/review?project=PRJ-0002`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P3')
    const initialBtnText = await page.locator('[data-testid="review-batch-review"]').innerText()
    assert.ok(initialBtnText.includes('2'), `Expected initial batch review count 2, got: ${initialBtnText}`)

    contract.setFault('conflictOnce', true)
    await page.click('[data-testid="review-batch-review"]')
    await page.waitForSelector('dialog[open]', { timeout: 5_000 })
    await page.click('dialog[open] button.gf-btn--primary')
    await page.waitForSelector('[data-testid="review-feedback"]', { timeout: 10_000 })

    const conflictText = await page.locator('[data-testid="review-feedback"]').innerText()
    assert.ok(
      conflictText.includes('清单已变更') && conflictText.includes('v2'),
      `Expected 409 conflict banner mentioning v2, got: ${conflictText}`,
    )
    const refreshedBtnText = await page.locator('[data-testid="review-batch-review"]').innerText()
    assert.ok(
      refreshedBtnText.includes('1'),
      `Expected batch review count refreshed from latest_state to 1, got: ${refreshedBtnText}`,
    )

    // 4. EvidenceUploader: >5 MB client rejection + one-shot upload 500 retry + /api/files/:id image render
    await page.goto(`${baseUrl}/admin/handover?project=PRJ-0001`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P9')
    const uploadsBeforeOversized = contract.getMetrics().fileUploadsAttempted

    await page.locator('[data-testid="evidence-file-input"]').setInputFiles({
      name: 'too-large.png',
      mimeType: 'image/png',
      buffer: Buffer.alloc(5 * 1024 * 1024 + 128, 0x41),
    })
    await page.waitForSelector('[data-testid="evidence-error"]', { timeout: 5_000 })
    const oversizedMsg = await page.locator('[data-testid="evidence-error"]').innerText()
    assert.ok(oversizedMsg.includes('5 MB'), `Expected 5 MB client validation error, got: ${oversizedMsg}`)
    assert.equal(
      contract.getMetrics().fileUploadsAttempted,
      uploadsBeforeOversized,
      'Oversized upload must be blocked client-side before hitting server',
    )

    contract.setFault('uploadFailOnce', true)
    await page.locator('[data-testid="evidence-file-input"]').setInputFiles({
      name: 'handover.png',
      mimeType: 'image/png',
      buffer: TINY_PNG,
    })
    await page.waitForSelector('[data-testid="evidence-retry-btn"]', { timeout: 5_000 })
    await page.click('[data-testid="evidence-retry-btn"]')
    await page.waitForSelector('.ev__thumb', { timeout: 10_000 })

    const imgState = await page.evaluate(async () => {
      const img = document.querySelector('.ev__thumb')
      if (!img) return null
      if (!img.complete) {
        await new Promise((resolve) => {
          img.addEventListener('load', resolve, { once: true })
          img.addEventListener('error', resolve, { once: true })
          setTimeout(resolve, 3000)
        })
      }
      return {
        src: img.getAttribute('src') || '',
        complete: img.complete,
        naturalWidth: img.naturalWidth,
      }
    })
    assert.ok(imgState, 'Expected uploaded thumbnail <img>')
    assert.ok(imgState.src.startsWith('/api/files/'), `Expected /api/files/ URL, got: ${imgState.src}`)
    assert.ok(imgState.naturalWidth > 0, `Expected loaded PNG (naturalWidth > 0), got: ${imgState.naturalWidth}`)

    // 5. AI suggestion panel: `unknown` row must disable one-click adopt
    await page.goto(`${baseUrl}/projects/new`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P7')
    await page.fill('#apply-description', '需要夜景双机位人物采访拍摄器材')
    await page.click('button:has-text("AI 建议")')
    await page.waitForSelector('dialog[open]', { timeout: 5_000 })
    await page.click('dialog[open] button:has-text("生成清单建议")')
    await page.waitForSelector('dialog[open] .ai__item', { timeout: 10_000 })

    const unknownAdoptDisabled = await page
      .locator('dialog[open] .ai__item', { hasText: '未知转接镜头套装' })
      .locator('button:has-text("采纳")')
      .isDisabled()
    assert.equal(unknownAdoptDisabled, true, 'AI `unknown` suggestion row must disable one-click adopt')
    await page.keyboard.press('Escape')

    // 6. P3 narrow viewport description overflow toggle (<=28 chars can still overflow on 390px)
    const shortOverflowDesc = '社团招新双机位主舞台夜景访谈与室外走位跟拍照明收录器材组'
    assert.ok(shortOverflowDesc.length <= 28)
    const descRoute = '**/api/projects/PRJ-0002'
    await page.route(descRoute, async (route) => {
      const res = await route.fetch()
      const data = await res.json()
      data.project.description = shortOverflowDesc
      await route.fulfill({ response: res, json: data })
    })
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(`${baseUrl}/admin/review?project=PRJ-0002`, { waitUntil: 'networkidle' })
    await waitForReadyScreen(page, 'P3')
    const descDims = await page.locator('.review-meta__desc').evaluate((el) => ({
      scrollWidth: el.scrollWidth,
      clientWidth: el.clientWidth,
      text: (el.textContent ?? '').trim(),
    }))
    assert.ok(
      descDims.scrollWidth > descDims.clientWidth,
      `Expected P3 description to overflow at 390px: ${JSON.stringify(descDims)}`,
    )
    await page.waitForSelector('[data-testid="review-desc-toggle"]', { timeout: 5_000 })
    await page.click('[data-testid="review-desc-toggle"]')
    assert.equal(
      await page.locator('.review-meta__desc').evaluate((el) => el.classList.contains('is-expanded')),
      true,
      'P3 description toggle must expand truncated <=28-char description',
    )
    assert.equal(await page.locator('[data-testid="review-desc-toggle"]').innerText(), '收起')
    await page.click('[data-testid="review-desc-toggle"]')
    assert.equal(
      await page.locator('.review-meta__desc').evaluate((el) => el.classList.contains('is-expanded')),
      false,
    )
    await page.unroute(descRoute)
    await page.setViewportSize({ width: 1280, height: 860 })

    // 7. 401 AUTH_REQUIRED handler redirects to /login
    contract.setFault('force401', true)
    await page.goto(`${baseUrl}/projects`, { waitUntil: 'domcontentloaded' })
    await page.waitForURL('**/login**', { timeout: 10_000 })
    await waitForReadyScreen(page, 'P0')

    assert.deepEqual(pageErrors, [], `Suite B caught uncaught pageerrors: ${pageErrors.join('; ')}`)
    await context.close()
  } finally {
    await vite.close()
    await contract.close()
  }
}

async function main() {
  const browser = await chromium.launch({ headless: true })
  try {
    await runSuiteA(browser)
    await runSuiteB(browser)
    console.log('[E2E] All Playwright Suite A & Suite B assertions passed')
  } finally {
    await browser.close()
  }
}

main().catch((error) => {
  console.error('[E2E] Failed:', error)
  process.exit(1)
})
