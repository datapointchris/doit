import { readFileSync } from 'node:fs'
import { test, expect } from '@playwright/test'

// The scenarios tab on the stack's invented week. Its life stand-in holds 323
// owned books, 65 of them finished and 16 of those in 2026, so 258 wait on the
// shelf. Each book scenario sets goal read-the-shelf on pursuit read from
// 2027-01-01. Adopting one ends goal read-weekly, which also paces read, so the
// config runs this spec after the others.
const CSRF = { 'X-CSRF': '1' }
const BOOK_SCENARIOS = ['as-2026-went', '20-a-year', 'shelf-in-five-years'] as const

// The service's tests read the same texts, so the smoke and the API suite price one shelf.
function textOf(name: string): string {
  return readFileSync(new URL(`../../api/tests/book-scenarios/${name}.yml`, import.meta.url), 'utf8')
}

test('saves three book scenarios, compares the years their shelf is read by, adopts one, deletes one and reads each on the history tab', async ({
  page,
}) => {
  await page.goto('/scenarios')
  for (const name of BOOK_SCENARIOS) {
    await page.getByTestId('scenario-add').click()
    await page.getByTestId('scenario-new-name').fill(name)
    await page.getByTestId('scenario-text').fill(textOf(name))
    await page.getByTestId('scenario-save').click()
    await expect(page).toHaveURL(new RegExp(`/scenarios/${name}$`))
    await expect(page.getByTestId('notice-saved')).toBeVisible()
  }
  await expect(page.getByTestId('scenario-goal-met-in')).toHaveText('2031')
  const months = page.getByTestId('scenario-months')
  await expect(months.locator('[data-met="true"]')).toHaveCount(1)
  await expect(months.locator('[data-month="2031-12"][data-met="true"]')).toHaveText('258.0')

  // Another writer saves 20-a-year behind the page's back, so the page's next save names a stale version.
  await page.getByTestId('scenario-link-20-a-year').click()
  await expect(page.getByTestId('scenario-heading')).toHaveText('20-a-year')
  const held = await (await page.request.get('/api/v1/scenarios/20-a-year', { headers: CSRF })).json()
  const behind = await page.request.put('/api/v1/scenarios/20-a-year', {
    headers: CSRF,
    data: { text: held.text.replace('note: Read 20 books a year', 'note: Twenty a year'), version: held.version },
  })
  expect(behind.status()).toBe(200)
  await page.getByTestId('scenario-text').fill(textOf('20-a-year').replace('note: Read 20 books a year', 'note: Read twenty a year'))
  await page.getByTestId('scenario-save').click()
  const stored = page.getByTestId('scenario-stored')
  await expect(stored.locator('[data-kind="removed"]')).toHaveText(['- note: Twenty a year'])
  await expect(stored.locator('[data-kind="added"]')).toHaveText(['+ note: Read twenty a year'])
  await page.getByTestId('scenario-take-stored').click()
  await expect(page.getByTestId('saved-version')).toHaveCount(2)

  await page.getByTestId('scenario-compare').click()
  for (const name of BOOK_SCENARIOS) await page.getByTestId(`compare-pick-${name}`).check()
  await expect(page).toHaveURL(/\/compare-scenarios\?scenario=as-2026-went&scenario=20-a-year&scenario=shelf-in-five-years$/)
  const compareAddress = page.url()
  const row = (label: string) => page.locator(`[data-testid="compare-row"][data-group="read-the-shelf"][data-label="${label}"]`)
  await expect(row('a year').getByTestId('compare-cell')).toHaveText(['16', '20', '52'])
  await expect(row('258 books by').getByTestId('compare-cell')).toHaveText(['2043', '2039', '2031'])

  await page.getByTestId('compare-column-shelf-in-five-years').getByRole('link').click()
  const adoption = page.getByTestId('scenario-adoption')
  await expect(adoption.getByTestId('adoption-line').filter({ hasText: 'adds read-the-shelf' })).toHaveCount(1)
  // An end is final, so the service marks its line `ends` and the tab draws it as a warning.
  await expect(adoption.getByTestId('adoption-line').filter({ hasText: 'ends read-weekly, which paces read' })).toHaveClass(
    /scenario-adoption__line--ends/,
  )
  await adoption.getByTestId('scenario-adopt').click()
  await adoption.getByTestId('scenario-adopt-yes').click()
  await expect(page.getByTestId('notice-saved')).toBeVisible()
  await expect(adoption.getByTestId('scenario-adopt')).toBeDisabled()
  await expect(adoption.getByTestId('adoption-line')).toHaveCount(0)
  await page.getByTestId('tab-goals').click()
  await expect(page.getByTestId('goal-link-read-the-shelf')).toBeVisible()
  await expect(page.getByTestId('goal-link-read-weekly')).toHaveText('read-weekly (ended)')

  // Another writer deletes as-2026-went under an edit the page holds, so the edit stays, and its save adds the scenario again.
  await page.getByTestId('tab-scenarios').click()
  await page.getByTestId('scenario-link-as-2026-went').click()
  const edit = textOf('as-2026-went').replace('note: Read at the pace of 2026', 'note: Read at the pace of 2026, again')
  await page.getByTestId('scenario-text').fill(edit)
  const loaded = await (await page.request.get('/api/v1/scenarios/as-2026-went', { headers: CSRF })).json()
  const deleted = await page.request.delete(`/api/v1/scenarios/as-2026-went?version=${loaded.version}`, { headers: CSRF })
  expect(deleted.status()).toBe(200)
  await page.getByTestId('scenario-save').click()
  await expect(page.getByTestId('notice-note')).toBeVisible()
  await expect(page.getByTestId('scenario-text')).toHaveValue(edit)
  await expect(page.getByTestId('scenario-delete')).toHaveCount(0)
  await page.getByTestId('scenario-save').click()
  await expect(page.getByTestId('notice-saved')).toBeVisible()
  await expect(page.getByTestId('scenario-delete')).toBeVisible()

  await page.getByTestId('scenario-delete').click()
  await page.getByTestId('scenario-delete-yes').click()
  await expect(page).toHaveURL(/\/scenarios$/)
  await expect(page.getByTestId('notice-saved')).toBeVisible()
  await expect(page.getByTestId('scenario-link-as-2026-went')).toHaveCount(0)

  // The compare's address still names the deleted scenario, which stays ticked and is left out of the compare.
  await page.goto(compareAddress)
  await expect(page.getByTestId('compare-pick-as-2026-went')).toBeChecked()
  await expect(page.locator('[data-testid^="compare-column-"]')).toHaveCount(2)
  await page.getByTestId('compare-pick-as-2026-went').click()
  await expect(page).toHaveURL(/\/compare-scenarios\?scenario=20-a-year&scenario=shelf-in-five-years$/)

  await page.getByTestId('tab-history').click()
  const scenarioRows = page.locator('[data-testid="history-row"][data-kind="scenario"]')
  await expect(scenarioRows.filter({ hasText: '20-a-year' })).toHaveText([/version 2 saved/, /version 1 saved/])
  await expect(scenarioRows.filter({ hasText: 'as-2026-went' })).toHaveText([/deleted/, /version 3 saved/, /deleted/, /version 1 saved/])
  await scenarioRows.filter({ hasText: 'deleted' }).first().getByRole('link', { name: 'as-2026-went' }).click()
  await expect(page.getByTestId('notice-refusal')).toBeVisible()
  await expect(page.getByTestId('saved-version')).toHaveText([/^v4.*deleted by dev/, /^v3.*by dev/, /^v2.*deleted by dev/, /^v1.*by dev/])
})
