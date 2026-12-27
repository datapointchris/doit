// The watch serves the panel document at /api/panel, in the shape that
// schemas/desk-nudge-panel.schema.json and schemas/desk-panel-view.schema.json
// describe. The page names only what it draws. Each vocabulary below is held
// to its schema enum by schema-vocabularies.spec.ts.

export const PICK_STATES = ['committing', 'done', 'skipped', 'refused', 'uncertain'] as const
export type PickState = (typeof PICK_STATES)[number]
export const PICK_ACTIONS = ['complete', 'tick', 'untick'] as const
export const UNITS = ['minutes', 'checkoffs'] as const
// A pile's suggestion counts rows waiting, which no pursuit row does.
export const SUGGESTION_UNITS = ['minutes', 'checkoffs', 'rows'] as const
export const COMPLETION_KINDS = ['pursuit', 'habit', 'review', 'practice', 'pile'] as const
export const URGENCIES = ['none', 'due', 'overdue'] as const
export const PART_STATUSES = ['ok', 'unavailable'] as const

export interface ShownPick {
  id: string
  key: string
  text: string
  action: (typeof PICK_ACTIONS)[number]
  state: PickState
  minutes: number | null
  message: string | null
  ended_at: string | null
}

export interface Completes {
  kind: (typeof COMPLETION_KINDS)[number]
  ref: string
  item_id: string | null
}

export interface Choice {
  id: string | null
  title: string
  by: string
  key: string | null
  completes: Completes | null
}

export type Unit = (typeof UNITS)[number]
export type PartStatus = (typeof PART_STATUSES)[number]

export interface Suggestion {
  pursuit: string
  item_id: string | null
  label: string
  description: string
  unit: (typeof SUGGESTION_UNITS)[number]
  writes_through: boolean
  usual_minutes: number | null
  key: string | null
  completes: Completes | null
  choices: Choice[]
  choices_error: string | null
  /** A pile's command, which the page shows in place of its amounts. Only a pile's suggestion carries it. */
  command?: string | null
}

/** A pursuit whose own log a pick makes, drawn as one chip. */
export interface PursuitChip {
  name: string
  description: string
  unit: Unit
  owed: boolean
  usual_minutes: number | null
  key: string | null
  completes: Completes | null
  /** What the chip's ▾ shows, such as a course's next chapters. None carries a key. */
  choices: Choice[]
  choices_error: string | null
}

/** A pursuit whose log completes one of its choices in another app, drawn as a line of its task rows. */
export interface TaskRows {
  pursuit: string
  description: string
  unit: Unit
  owed: boolean
  usual_minutes: number | null
  choices: Choice[]
  choices_error: string | null
}

export interface ChecklistItem {
  id: number
  name: string
  target: number
  ticks: number
  done: boolean
  key: string | null
  untick_key: string | null
}

export interface HabitChip {
  id: number | null
  name: string
  done: boolean
  key: string | null
}

export interface ChecklistHabit extends HabitChip {
  items: ChecklistItem[]
}

export interface LaneRow {
  label: string
  text: string
  note: string
  urgency: (typeof URGENCIES)[number]
  /** What to type to act on the row, such as a review entry's command. Empty where the lane names none. */
  handle: string
  key: string | null
}

export interface Lane {
  name: string
  title: string
  status: PartStatus
  reason: string | null
  rows: LaneRow[]
  total: number
}

/** The desk panel view at version 2: only what enters a mark, condensed, with no goal or figure. */
export interface View {
  generated_at: string
  suggestion: Suggestion | null
  suggestion_reason: string | null
  pursuits: { status: PartStatus; reason: string | null; chips: PursuitChip[]; tasks: TaskRows[] }
  habits: { status: PartStatus; reason: string | null; chips: HabitChip[]; checklists: ChecklistHabit[] }
  lanes: Lane[]
  problems: string[]
}

export interface NudgeAnswer {
  answer: string
  label: string
  key: string
}

/**
 * Where the nudge's clock stands. While no nudge is ready it offers the newest
 * nudge's timing answer to change, else the too late that calls a nudge now.
 */
export interface Clock {
  counted_minutes: number
  interval_minutes: number
  early: NudgeAnswer | null
  answered: { nudge_id: string; label: string; changes: NudgeAnswer[] } | null
}

export interface Panel {
  schema_version: number
  read_at: string | null
  stale_since: string | null
  stale_reason: { error: string; detail: string } | null
  view: View | null
  nudge: { nudge_id: string; answers: NudgeAnswer[] } | null
  clock: Clock
  picked: { key: string; at: string }[]
  picks: ShownPick[]
}

export type Look = 'idle' | 'committing' | 'done' | 'uncertain'

/**
 * How a row looks under its pick, and what the pick said where the row shows
 * it. A refused pick frees its row, so it looks idle and says why. A skipped
 * one found the habit done already.
 */
export function lookOf(pick: ShownPick | null, done: boolean): { look: Look; said: string | null } {
  switch (pick?.state) {
    case 'committing':
    case 'done':
    case 'uncertain':
      return { look: pick.state, said: pick.state === 'uncertain' ? pick.message : null }
    case 'skipped':
      return { look: 'done', said: pick.message }
    case 'refused':
      return { look: done ? 'done' : 'idle', said: pick.message }
  }
  return { look: done ? 'done' : 'idle', said: null }
}

/** A pick still running. */
export function underWay(pick: ShownPick): boolean {
  return pick.state === 'committing'
}

/** The pick a row of key shows: the one under way, else the latest that ended. */
export function pickOf(picks: ShownPick[], key: string | null): ShownPick | null {
  if (key === null) return null
  const ofKey = picks.filter((pick) => pick.key === key)
  return ofKey.find(underWay) ?? ofKey.at(-1) ?? null
}

/**
 * A checklist item's sets as this page counts them: the ticks the view read,
 * and each tick or untick that went through since. A read that begins after a
 * pick ended counts it in the view and drops it from the picks, so none is counted twice.
 */
export function setsCounted(item: ChecklistItem, picks: ShownPick[]): number {
  let sets = item.ticks
  for (const pick of picks) {
    if (pick.state !== 'done') continue
    if (pick.key === item.key) sets += 1
    if (pick.key === item.untick_key) sets -= 1
  }
  return Math.max(sets, 0)
}

/** The fixed amounts a timed pursuit's log offers, each a click that logs it. */
export const AMOUNTS = [15, 30, 45, 60] as const

/** Where a log starts on a timed pursuit with no usual amount. */
const UNUSUAL_START = 30

/** A timed pursuit's amounts: the fixed ones, with its usual amount among them where it has one. */
export function amountsFor(usual: number | null): number[] {
  const amounts = new Set<number>(AMOUNTS)
  if (usual && usual > 0) amounts.add(Math.round(usual))
  return [...amounts].sort((a, b) => a - b)
}

/** The amount a timed pursuit's log starts on, which Enter in its note logs: its usual amount, else 30. */
export function startingAmount(usual: number | null): number {
  return usual && usual > 0 ? Math.round(usual) : UNUSUAL_START
}

/** Minutes as `45m` or `1h 30m`. */
export function minutesText(minutes: number): string {
  const whole = Math.round(minutes)
  if (whole < 60) return `${whole}m`
  const hours = Math.floor(whole / 60)
  const left = whole % 60
  return left ? `${hours}h ${left}m` : `${hours}h`
}

/** The desk's day on its own clock, as YYYY-MM-DD. */
export function dayOf(moment: Date): string {
  const month = String(moment.getMonth() + 1).padStart(2, '0')
  const day = String(moment.getDate()).padStart(2, '0')
  return `${moment.getFullYear()}-${month}-${day}`
}

/** How long ago an instant was, as `just now`, `4m ago` or `2h ago`. */
export function ageText(instant: string, now: Date): string {
  const seconds = Math.max(0, (now.getTime() - Date.parse(instant)) / 1000)
  if (seconds < 60) return 'just now'
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`
  return `${Math.floor(seconds / 3600)}h ago`
}

/** A clock time on the desk, as 14:05. */
export function clockText(instant: string): string {
  return new Date(instant).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
}
