import { test, expect } from '@playwright/test'

// The week, goals and history tabs on the stack's invented week. The service's
// clock starts on Saturday 12 Dec 2026 at 19:30. Goal read-weekly asks 8h of
// read a week, holds an hour logged on Friday and Saturday, and its week of
// Mon 30 Nov waits for review. The provider names every login `dev`.
const CSRF = { 'X-CSRF': '1' }

test('reads the week, sets a goal, is refused on a stale set, answers a closed period and reads each change on the history tab', async ({
  page,
}) => {
  await page.goto('/')
  await expect(page).toHaveURL(/\/week$/)
  await expect(page.getByTestId('week-heading')).toHaveText('Week of Mon 07 Dec · read Sat 12 Dec evening')
  const read = page.getByTestId('week-row-read')
  await expect(read.getByTestId('week-row-done')).toHaveText('1h 00m of 8h')
  await expect(read.locator('[data-day="2026-12-10"]')).toHaveText('·')
  await expect(read.locator('[data-day="2026-12-11"]')).toHaveText('■')
  await expect(read.locator('[data-day="2026-12-12"]')).toHaveText('■')
  await expect(page.getByTestId('week-row-chore').getByTestId('week-row-done')).toHaveText('2 of 4')
  await expect(page.getByTestId('fit-line')).toContainText('of 84h')
  await expect(page.getByTestId('week-waiting-line')).toHaveText('1 period closed · review ›')

  await page.getByTestId('tracked-week-hours').fill('80')
  await page.getByTestId('tracked-week-save').click()
  await expect(page.getByTestId('tracked-week').getByTestId('notice-saved')).toContainText('The tracked week is set')
  await expect(page.getByTestId('fit-line')).toContainText('of 80h')

  await page.getByTestId('tab-goals').click()
  await expect(page.getByTestId('long-run-read-weekly')).toBeVisible()
  await page.getByTestId('field-name').fill('study-weekly')
  await page.getByTestId('field-statement').fill('Study eight hours a week')
  await page.getByTestId('field-measure').selectOption('pursuit')
  await page.getByTestId('field-measure_of').fill('study')
  await page.getByTestId('field-pursuit').fill('study')
  await page.getByTestId('field-period').fill('1w')
  await page.getByTestId('field-amount').fill('480')
  await page.getByTestId('goal-save').click()
  await expect(page).toHaveURL(/\/goals\/study-weekly$/)
  await expect(page.getByTestId('notice-saved')).toContainText('study-weekly is set: 8h a week')
  await expect(page.getByTestId('goal-current')).toContainText('0h 00m of 8h')
  await expect(page.getByTestId('saved-version')).toHaveCount(1)

  // Another writer sets the goal behind the page's back, so the page's next set names a stale version.
  const held = (await (await page.request.get('/api/v1/goals/study-weekly', { headers: CSRF })).json()).goal
  const behind = await page.request.put('/api/v1/goals/study-weekly', {
    headers: CSRF,
    data: { settings: { ...held.settings, statement: 'Study a lot' }, version: held.version },
  })
  expect(behind.status()).toBe(200)
  await page.getByTestId('field-amount').fill('420')
  await page.getByTestId('goal-save').click()
  await expect(page.getByTestId('notice-refusal')).toContainText('goal study-weekly moved since this write loaded it')
  const stored = page.getByTestId('goal-stored')
  await expect(stored.locator('[data-kind="removed"]')).toHaveText(['- statement: Study a lot', '- amount: 480'])
  await expect(stored.locator('[data-kind="added"]')).toHaveText(['+ statement: Study eight hours a week', '+ amount: 420'])
  await page.getByTestId('goal-take-stored').click()
  await expect(page.getByTestId('field-statement')).toHaveValue('Study a lot')

  await page.getByTestId('tab-week').click()
  await expect(page.getByTestId('week-row-study').getByRole('link', { name: 'study' })).toBeVisible()
  await page.getByTestId('week-waiting-line').click()
  const review = page.getByTestId('period-review-read-weekly')
  await expect(review).toContainText('4h 30m of 8h · 3h 30m short')
  await review.getByTestId('period-amount').fill('420')
  await review.getByTestId('period-change').click()
  await expect(page.getByTestId('notice-saved')).toContainText('read-weekly: the week of Mon 30 Nov is answered change')
  await expect(page.getByTestId('week-waiting')).toHaveCount(0)
  await expect(read.getByTestId('week-row-done')).toHaveText('1h 00m of 7h')

  await page.getByTestId('tab-history').click()
  const rows = page.getByTestId('history-row')
  await expect(rows.filter({ hasText: 'amount 8h → 7h' })).toContainText('goal read-weekly')
  await expect(rows.filter({ hasText: 'period from 2026-11-30 changed, 4h 30m of 8h' })).toHaveCount(1)
  await expect(rows.filter({ hasText: 'statement Study eight hours a week → Study a lot' })).toContainText('goal study-weekly')
  await expect(rows.filter({ hasText: 'paced by goal study-weekly' })).toContainText('pursuit study')
  await expect(rows.filter({ hasText: 'hours 84 → 80' })).toContainText('tracked week')

  await rows.filter({ hasText: 'paced by goal study-weekly' }).getByRole('link', { name: 'study' }).click()
  await expect(page).toHaveURL(/\/pursuits\/study$/)
  await expect(page.getByTestId('record-covered')).toContainText('Goal study-weekly paces this pursuit and asks 8h a week of it')
})
