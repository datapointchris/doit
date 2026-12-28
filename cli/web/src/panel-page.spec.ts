import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.vue'
import type { Choice, Clock, HabitChip, Lane, LaneRow, Panel, PursuitChip, ShownPick, View } from './panel'

function laneRow(label: string): LaneRow {
  return { label, text: `what ${label} does`, note: 'never run', urgency: 'overdue', handle: `claude /${label}`, key: `review:${label}` }
}

function habit(id: number, name: string): HabitChip {
  return { id, name, done: false, key: `habit:${id}` }
}

function shown(title: string, by: string): Choice {
  return { id: null, title, by, key: null, completes: null }
}

function task(id: string, title: string): Choice {
  return { id, title, by: 'Home', key: `pursuit:tasks:${id}`, completes: { kind: 'pursuit', ref: 'tasks', item_id: id } }
}

function chip(name: string, unit: PursuitChip['unit'], usual: number | null, choices: Choice[] = []): PursuitChip {
  return {
    name,
    description: '',
    unit,
    owed: true,
    usual_minutes: usual,
    key: `pursuit:${name}`,
    completes: { kind: 'pursuit', ref: name, item_id: null },
    choices,
    choices_error: null,
  }
}

function lane(name: string, rows: LaneRow[]): Lane {
  return { name, title: name.toUpperCase(), status: 'ok', reason: null, rows, total: rows.length }
}

const counting: Clock = {
  counted_minutes: 12,
  interval_minutes: 33,
  early: { answer: 'too_late', label: 'too late', key: 'answer:too_late:' },
  answered: null,
}

const books = [shown('The Long Field', 'A. Writer')]

function invented(): View {
  return {
    generated_at: new Date().toISOString(),
    suggestion: {
      pursuit: 'read',
      item_id: null,
      label: 'The Long Field · A. Writer',
      description: 'A book already on the shelf',
      unit: 'minutes',
      writes_through: false,
      usual_minutes: 45,
      key: 'pursuit:read',
      completes: { kind: 'pursuit', ref: 'read', item_id: null },
      choices: structuredClone(books),
      choices_error: null,
    },
    suggestion_reason: null,
    pursuits: {
      status: 'ok',
      reason: null,
      chips: [chip('read', 'minutes', 45, structuredClone(books)), chip('sketch', 'minutes', 20), chip('chore', 'checkoffs', null)],
      tasks: [
        {
          pursuit: 'tasks',
          description: '',
          unit: 'checkoffs',
          owed: true,
          usual_minutes: null,
          choices: [task('532', 'Wash the dog'), task('533', 'Book the tickets')],
          choices_error: null,
        },
      ],
    },
    habits: {
      status: 'ok',
      reason: null,
      chips: [habit(1, 'Brush teeth'), habit(3, 'Drink water'), habit(4, 'Neck stretch')],
      checklists: [
        {
          ...habit(8, 'Workout'),
          items: [{ id: 11, name: 'Squat', target: 5, ticks: 2, done: false, key: 'tick:11', untick_key: 'untick:11' }],
        },
      ],
    },
    lanes: [
      lane('upcoming', [{ label: '', text: 'Lakes trip — March', note: 'in 9w', urgency: 'due', handle: 'life events show 4', key: null }]),
      lane('review', ['prune-images', 'check-disks', 'rotate-keys'].map(laneRow)),
    ],
    problems: [],
  }
}

/**
 * The watch's routes as the page reaches them: a click commits in its own
 * request, and a pick that went through leaves the view at the watch's next
 * read, which ends after the page's first read of the panel. The panel lists
 * picks as the watch's shownPicks does: a done or uncertain one only until a
 * read begins after it ended.
 */
class FakeWatch {
  view = invented()
  readAt = new Date().toISOString()
  staleSince: string | null = null
  picks: ShownPick[] = []
  posted: string[] = []
  minutes: (number | null)[] = []
  notes: (string | undefined)[] = []
  committed: string[] = []
  reads = 0
  drawnReads = 0
  private serial = 0
  private unread = false
  private held: Promise<void> | null = null
  release = () => {}

  /** Holds each pick's answer until release, as a pick whose command runs a while does. */
  holdPicks() {
    this.held = new Promise((resolve) => (this.release = resolve))
  }

  panel(): Panel {
    const panel: Panel = {
      schema_version: 4,
      read_at: this.readAt,
      stale_since: this.staleSince,
      stale_reason: this.staleSince ? { error: 'unreachable', detail: 'no answer from the doit service' } : null,
      view: structuredClone(this.view),
      nudge: null,
      clock: structuredClone(counting),
      picked: [],
      picks: structuredClone(this.listed()),
    }
    if (this.unread) this.readAgain()
    return panel
  }

  private listed(): ShownPick[] {
    const heldUntilRead = (pick: ShownPick) => pick.state === 'done' || pick.state === 'uncertain'
    return this.picks.filter((pick) => !(heldUntilRead(pick) && Date.parse(pick.ended_at!) < Date.parse(this.readAt)))
  }

  /** The watch's next read of the view, which counts each done pick in its parts. */
  readAgain() {
    this.unread = false
    const done = this.picks.filter((pick) => pick.state === 'done').map((pick) => pick.key)
    for (const row of this.view.habits.chips) if (row.key && done.includes(row.key)) Object.assign(row, { done: true, key: null })
    for (const tasks of this.view.pursuits.tasks) tasks.choices = tasks.choices.filter((choice) => !done.includes(choice.key ?? ''))
    for (const shown of this.view.lanes) shown.rows = shown.rows.filter((row) => !done.includes(row.key ?? ''))
    this.readAt = new Date(Date.now() + 1).toISOString()
  }

  fetch = async (input: string | URL | Request, init?: RequestInit): Promise<Response> => {
    const path = String(input)
    const method = init?.method ?? 'GET'
    const json = (status: number, body: unknown) =>
      new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
    if (method === 'GET' && path === '/api/panel') {
      this.reads++
      return json(200, this.panel())
    }
    if (method === 'POST' && path === '/api/panel/reads') {
      this.drawnReads++
      return json(200, this.panel())
    }
    if (method === 'POST' && path === '/api/picks') {
      const { key, minutes, note } = JSON.parse(String(init?.body)) as { key: string; minutes: number | null; note?: string }
      this.posted.push(key)
      this.minutes.push(minutes)
      this.notes.push(note)
      const pick: ShownPick = {
        id: `pick-${++this.serial}`,
        key,
        text: key,
        action: 'complete',
        state: 'committing',
        minutes,
        message: null,
        ended_at: null,
      }
      this.picks.push(pick)
      if (this.held) await this.held
      pick.state = 'done'
      pick.ended_at = new Date().toISOString()
      this.committed.push(key)
      this.unread = true
      return json(200, { schema_version: 4, step: 'done', message: key })
    }
    return json(404, { exit_code: 2, message: `no route ${method} ${path}` })
  }
}

let watch: FakeWatch
let page: VueWrapper

async function open() {
  page = mount(App, { attachTo: document.body })
  await flushPromises()
}

const pickOf = (key: string) => page.get(`[data-key="${key}"]`)
const line = (name: string) => page.get(`[data-line="${name}"]`)
const chipTexts = (name: string) =>
  line(name)
    .findAll('.chip')
    .map((chip) => chip.text())

async function click(key: string) {
  await pickOf(key).trigger('click')
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.setSystemTime(new Date('2026-11-24T17:00:00'))
  watch = new FakeWatch()
  vi.stubGlobal('fetch', watch.fetch)
})

afterEach(() => {
  page?.unmount()
  vi.unstubAllGlobals()
  vi.useRealTimers()
})

describe('the panel page against a fake watch', () => {
  it('a click shows its chip committing until the watch answers, and a chip whose pick runs ignores a second click', async () => {
    await open()
    watch.holdPicks()

    await click('habit:1')
    expect(pickOf('habit:1').classes()).toContain('committing')
    await click('habit:1')
    expect(watch.posted).toEqual(['habit:1'])

    watch.release()
    await flushPromises()
    expect(watch.committed).toEqual(['habit:1'])
    expect(page.findAll('[data-line="habits"] .chip.done').map((done) => done.text())).toEqual(['Brush teeth'])
  })

  it('an open reads the view with a draw, offers too late before the nudge, and names each review row in its title', async () => {
    await open()
    expect(watch.drawnReads).toBe(1)
    expect(line('nudge').get('.nudge-label').text()).toBe('in 21m')

    await click('answer:too_late:')
    expect(watch.posted).toEqual(['answer:too_late:'])
    expect(pickOf('review:prune-images').attributes('title')).toBe('what prune-images does · never run · claude /prune-images')
    expect(line('upcoming').get('.lane-text').attributes('title')).toBe('life events show 4')
  })

  it("the suggestion's amounts each log at once, with the note typed beside them", async () => {
    await open()
    expect(chipTexts('up next')).toEqual(['15m', '30m', '45m', '1h'])
    expect(line('up next').get('.chip.default').text()).toBe('45m')
    await line('up next').get('input').setValue(' chapter two ')
    await line('up next').findAll('.chip')[1]!.trigger('click')
    await flushPromises()
    expect([watch.posted, watch.minutes, watch.notes]).toEqual([['pursuit:read'], [30], ['chapter two']])
    expect((line('up next').get('input').element as HTMLInputElement).value).toBe('')
  })

  it('a counted chip logs at once with the note typed in the log line, which clears once the log goes through', async () => {
    await open()
    const field = page.get('input[aria-label="what the next log was"]')
    await field.setValue('  vacuumed the house ')
    await click('pursuit:chore')
    expect([watch.posted, watch.minutes, watch.notes]).toEqual([['pursuit:chore'], [null], ['vacuumed the house']])
    expect((field.element as HTMLInputElement).value).toBe('')
  })

  it('a timed chip opens its amounts with its usual one among them, and one logs those minutes with the note', async () => {
    await open()
    await page.get('[data-chip="sketch"]').trigger('click')
    const entry = () => page.get('[data-entry="sketch"]')
    expect(
      entry()
        .findAll('.chip')
        .map((amount) => amount.text()),
    ).toEqual(['15m', '20m', '30m', '45m', '1h'])
    await page.get('input[aria-label="what the next log was"]').setValue('charcoal study')
    await entry().findAll('.chip')[1]!.trigger('click')
    await flushPromises()
    expect([watch.posted, watch.minutes, watch.notes]).toEqual([['pursuit:sketch'], [20], ['charcoal study']])
    expect(page.find('[data-entry="sketch"]').exists()).toBe(false)
  })

  it('while a log with a note still runs, another chip sends no note, and an entry opened since stays open with its note', async () => {
    await open()
    watch.holdPicks()
    const field = page.get('input[aria-label="what the next log was"]')
    await field.setValue('charcoal study')
    await page.get('[data-chip="sketch"]').trigger('click')
    await page.get('[data-entry="sketch"]').findAll('.chip')[1]!.trigger('click')
    await flushPromises()
    await click('pursuit:chore')
    expect([watch.posted, watch.notes]).toEqual([
      ['pursuit:sketch', 'pursuit:chore'],
      ['charcoal study', undefined],
    ])

    await page.get('[data-chip="read"]').trigger('click')
    await field.setValue('chapter five')
    watch.release()
    await flushPromises()
    expect(page.find('[data-entry="read"]').exists()).toBe(true)
    expect((field.element as HTMLInputElement).value).toBe('chapter five')
  })

  it('a chip whose choices could not be read says why on the line, and a counted one still logs on its click', async () => {
    watch.view.pursuits.chips[2]!.choices_error = 'learning answered 502'
    await open()
    const chore = page.get('[data-chip="chore"]')
    expect([chore.classes(), chore.attributes('title')]).toEqual([expect.arrayContaining(['unread']), 'learning answered 502'])
    await click('pursuit:chore')
    expect(watch.posted).toEqual(['pursuit:chore'])
  })

  it("a chip's ▾ shows the book behind it", async () => {
    await open()
    expect(page.get('[data-chip="read"]').text()).toContain('▾')
    expect(page.find('[data-entry="read"]').exists()).toBe(false)
    await page.get('[data-chip="read"]').trigger('click')
    expect(page.get('[data-entry="read"] .shown-choice').text().replace(/\s+/g, ' ')).toBe('The Long Field · A. Writer')
  })

  it('a task row and a review row done on this page keep their place, drawn done', async () => {
    await open()
    const before = [chipTexts('tasks'), chipTexts('review')]

    await click('pursuit:tasks:532')
    await vi.advanceTimersByTimeAsync(5_000)
    await click('review:check-disks')
    expect(watch.committed).toEqual(['pursuit:tasks:532', 'review:check-disks'])

    await vi.advanceTimersByTimeAsync(5_000)
    expect(watch.view.lanes[1]!.rows.map((shown) => shown.label)).not.toContain('check-disks')
    expect(watch.view.pursuits.tasks[0]!.choices.map((choice) => choice.title)).not.toContain('Wash the dog')
    expect([chipTexts('tasks'), chipTexts('review')]).toEqual(before)
    expect(pickOf('pursuit:tasks:532').classes()).toContain('done')
    expect(pickOf('review:check-disks').classes()).toContain('done')
  })

  it('each set is its own circle: an empty one ticks a set and a filled one takes the latest back', async () => {
    await open()
    const circles = () => line('Workout').findAll('.circle')
    expect(circles().map((circle) => circle.classes('filled'))).toEqual([true, true, false, false, false])

    await circles()[3]!.trigger('click')
    await flushPromises()
    await circles()[0]!.trigger('click')
    await flushPromises()
    expect(watch.posted).toEqual(['tick:11', 'untick:11'])
  })

  it('a desk whose watch has not read the view says why, and reads again', async () => {
    const detail = 'not configured: config.toml sets no api; run `doit auth login <url>`'
    vi.spyOn(watch, 'panel').mockImplementation(() => ({
      schema_version: 4,
      read_at: null,
      stale_since: new Date().toISOString(),
      stale_reason: { error: 'login', detail },
      view: null,
      nudge: null,
      clock: counting,
      picked: [],
      picks: [],
    }))
    await open()
    expect(page.get('.empty-board').text()).toContain(detail)
    const reads = watch.reads
    await vi.advanceTimersByTimeAsync(5_000)
    expect(watch.reads).toBeGreaterThan(reads)
  })

  it('a failed lane draws its reason', async () => {
    watch.view.lanes.push({ ...lane('practice', []), status: 'unavailable', reason: 'practice timed out after 10s' })
    await open()
    expect(page.get('[data-lane="practice"]').text()).toContain('practice timed out after 10s')
  })

  it('a return reloads, and a stale part is marked', async () => {
    await open()
    const reads = watch.reads
    expect(page.get('.topline .read').classes()).not.toContain('stale')

    watch.staleSince = new Date().toISOString()
    document.dispatchEvent(new Event('visibilitychange'))
    await flushPromises()
    expect(watch.reads).toBe(reads + 1)
    expect(page.get('.topline .read').classes()).toContain('stale')
    expect(page.get('.topline .read').attributes('title')).toBe('no answer from the doit service')
  })
})
