import { test, expect, type Page } from '@playwright/test'

// The pursuits tab through the page's own stack, on the service's invented week.
// The provider names every login `dev`.
const CSRF = { 'X-CSRF': '1' }

async function expectSaved(page: Page) {
  await expect(page.getByTestId('notice-saved')).toBeVisible()
  await expect(page.getByTestId('record-save')).toBeDisabled()
}

test('adds a pursuit, changes its pace, is refused on a stale save, saves again, diffs two versions and removes it', async ({ page }) => {
  await page.goto('/pursuits')
  await page.getByTestId('field-name').fill('socialize')
  await page.getByTestId('field-description').fill('See or call someone')
  await page.getByTestId('field-cadence').fill('7')
  await page.getByTestId('field-delay_cost').fill('2')
  await page.getByTestId('record-save').click()
  await expect(page).toHaveURL(/\/pursuits\/socialize$/)
  await expect(page.getByTestId('notice-saved')).toContainText('socialize is added')

  await page.getByTestId('pace-weekly_minutes').check()
  await page.getByTestId('field-weekly_minutes').fill('90')
  await page.getByTestId('record-save').click()
  await expectSaved(page)

  // Another writer sets the pursuit behind the page's back, so the page's next save names a stale version.
  const held = await page.request.get('/api/v1/pursuits', { headers: CSRF })
  const record = (await held.json()).records.find((found: { name: string }) => found.name === 'socialize')
  const behind = await page.request.put('/api/v1/pursuits/socialize', {
    headers: CSRF,
    data: { settings: { ...record.settings, description: 'Call someone' }, version: record.version },
  })
  expect(behind.status()).toBe(200)
  await page.getByTestId('field-delay_cost').fill('3')
  await page.getByTestId('record-save').click()
  await expect(page.getByTestId('notice-refusal')).toContainText('moved since this write loaded it')
  // The other writer changed the description and the page changed the delay cost, so only those two lines differ.
  const storedDiff = page.getByTestId('record-stored')
  await expect(storedDiff.locator('[data-kind="removed"]')).toHaveText(['- description: Call someone', '- delay_cost: 2'])
  await expect(storedDiff.locator('[data-kind="added"]')).toHaveText(['+ description: See or call someone', '+ delay_cost: 3'])
  await page.getByTestId('record-keep-edit').click()
  await page.getByTestId('record-save').click()
  await expectSaved(page)

  const versions = page.getByTestId('saved-version')
  await expect(versions).toHaveCount(4)
  await page.locator('[data-version="1"]').getByTestId('version-compare').check()
  await page.locator('[data-version="2"]').getByTestId('version-compare').check()
  const diff = page.getByTestId('version-diff')
  await expect(diff.locator('[data-kind="removed"]')).toHaveText('- cadence: 7d')
  await expect(diff.locator('[data-kind="added"]')).toHaveText('+ weekly_minutes: 90')

  await page.getByTestId('record-remove').click()
  await page.getByTestId('record-remove-yes').click()
  await expect(page).toHaveURL(/\/pursuits$/)
  await expect(page.getByTestId('notice-saved')).toContainText('socialize is removed')
  await expect(page.getByTestId('record-link-socialize')).toHaveCount(0)
})
