import { test, expect, type Page } from '@playwright/test'

// One roundtrip through the page's own stack: the stand-in provider logs the
// browser in, Caddy serves the page and passes /api on, and the service writes
// a fresh store. The provider names every login `dev`.
const CSRF = { 'X-CSRF': '1' }

const reviewSaying = (cadence: string) => `items:\n  stretch:\n    description: Stretch\n    cadence: ${cadence}\n`
const SOURCES = '# Asked by the page smoke.\nsources: {}\n'

async function saveText(page: Page, text: string) {
  await page.getByTestId('document-text').fill(text)
  await page.getByTestId('document-save').click()
}

async function expectSaved(page: Page) {
  await expect(page.getByTestId('notice-saved')).toBeVisible()
  await expect(page.getByTestId('document-save')).toBeDisabled()
}

test('logs in, edits the review and sources documents, is refused, diffs two versions and logs out', async ({ page }) => {
  // No session yet, so the page's first read sends the browser through the login and back.
  await page.goto('/')
  await expect(page).toHaveURL(/\/documents\/review$/)
  await expect(page.getByTestId('document-loaded')).toContainText('not saved yet')

  await saveText(page, reviewSaying('1w'))
  await expectSaved(page)
  await saveText(page, reviewSaying('2w'))
  await expectSaved(page)
  await expect(page.getByTestId('document-loaded')).toContainText('saved by dev')

  // The service validates the whole document, and its sentence shows where the save was made.
  await saveText(page, '- a list, where a mapping belongs\n')
  await expect(page.getByTestId('notice-refusal')).toContainText('review must be a mapping at the top')

  // Another writer saves behind the page's back, so the page's next save names a stale version.
  const held = await page.request.get('/api/v1/documents/review', { headers: CSRF })
  const behind = await page.request.put('/api/v1/documents/review', {
    headers: CSRF,
    data: { text: reviewSaying('3w'), version: (await held.json()).version },
  })
  expect(behind.status()).toBe(200)
  await saveText(page, reviewSaying('4w'))
  await expect(page.getByTestId('notice-refusal')).toContainText('moved since this edit loaded it')
  await expect(page.getByTestId('document-stored')).toContainText('cadence: 3w')
  await page.getByTestId('document-take-stored').click()
  await expect(page.getByTestId('document-text')).toHaveValue(reviewSaying('3w'))

  await page.getByTestId('document-tab-sources').click()
  await expect(page).toHaveURL(/\/documents\/sources$/)
  await saveText(page, SOURCES)
  await expectSaved(page)

  await page.getByTestId('document-tab-review').click()
  const versions = page.getByTestId('document-version')
  await expect(versions).toHaveCount(3)
  await page.locator('[data-version="1"]').getByTestId('version-compare').check()
  await page.locator('[data-version="2"]').getByTestId('version-compare').check()
  const diff = page.getByTestId('version-diff')
  await expect(diff.locator('[data-kind="removed"]')).toHaveText('- cadence: 1w')
  await expect(diff.locator('[data-kind="added"]')).toHaveText('+ cadence: 2w')

  await page.reload()
  await expect(page.getByTestId('document-text')).toHaveValue(reviewSaying('3w'))

  await page.getByTestId('logout-button').click()
  await expect(page.getByTestId('logged-out')).toBeVisible()
  const afterLogout = await page.request.get('/api/v1/documents', { headers: CSRF })
  expect(afterLogout.status()).toBe(401)
})
