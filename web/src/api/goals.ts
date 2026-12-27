import { anyUnsaved } from '../unsaved'
import { Refused, request } from './request'

// A goal's settings, as schemas/goal-records.schema.json describes each.
export type GoalSettings = Record<string, unknown>

// Where a goal stands in the period holding today.
export interface Position {
  starts_on: string
  ends_on: string
  span_text: string
  amount: number
  done: number | null
  left: number | null
  even_pace: number | null
  days_behind: number | null
  done_text: string | null
  error: string | null
}

// One closed period, as schemas/goal-periods.schema.json describes it.
export interface Period {
  goal: string
  starts_on: string
  ends_on: string
  span_text: string
  amount: number
  unit: string
  done: number | null
  frozen: boolean
  review: 'pending' | 'renewed' | 'recalculated' | 'changed' | 'ended' | 'renewed_unreviewed'
  reviewed_at: string | null
  note: string | null
  error: string | null
  done_text: string | null
  proposed_amount: number | null
  finish_on: string | null
  choices_text: string | null
}

// A period the periods list names as waiting, with the version of its goal that an answer sends.
export interface WaitingPeriod extends Period {
  goal_version: string
}

export interface Goal {
  name: string
  settings: GoalSettings
  unit: string
  measure_words: string
  asks_text: string
  in_force: boolean
  ended_at: string | null
  end_reason: string | null
  set_by: string
  valid_from: string
  version: string
  current: Position | null
  waiting: Period | null
}

// One goal's long run, as `definitions/long_run` in the goal schema describes it.
export interface LongRun {
  goal: string
  basis: 'app_total' | 'target' | 'rate'
  unit: string
  total: number | null
  done: number | null
  text: string | null
  done_words: string | null
  by_year: { year: number; done: number }[]
  pace_text: string | null
  weeks: number[] | null
  started_by_state: Record<string, number> | null
  pursuit_minutes: number | null
  error: string | null
}

export interface GoalList {
  goals: Goal[]
  waiting: number
  long_run: LongRun[]
}

export interface Reading {
  label: string
  amount: number
  in_force: boolean
  cells: string[]
}

// One goal read both ways, as schemas/goal-readings.schema.json describes it.
export interface GoalReadings {
  goal: Goal
  readings: Reading[]
  readings_errors: string[]
  rate_line: string | null
  periods: Period[]
}

export interface GoalVersion {
  name: string
  settings: GoalSettings
  ended_at: string | null
  end_reason: string | null
  edited_by: string | null
  valid_from: string
  valid_to: string | null
}

export type PeriodAnswerKind = 'renew' | 'recalculate' | 'change' | 'end'

export interface PeriodAnswer {
  answer: PeriodAnswerKind
  amount?: number
  note?: string
}

const BASE = '/api/v1/goals'

function read<T>(path: string): Promise<T> {
  return request<T>(path, { holdsUnsaved: anyUnsaved.value })
}

function goalPath(name: string): string {
  return `${BASE}/${encodeURIComponent(name)}`
}

export function listGoals(): Promise<GoalList> {
  return read<GoalList>(BASE)
}

// One goal both ways, or null where the service holds none by that name.
export async function readGoal(name: string): Promise<GoalReadings | null> {
  try {
    return await read<GoalReadings>(goalPath(name))
  } catch (error) {
    if (error instanceof Refused && error.status === 404 && !error.code) return null
    throw error
  }
}

export function setGoal(name: string, settings: GoalSettings, version: string): Promise<{ goal: Goal; changed: boolean }> {
  return request(goalPath(name), { method: 'PUT', body: { settings, version } })
}

export function endGoal(name: string, reason: string, version: string): Promise<{ goal: Goal; changed: boolean }> {
  return request(`${goalPath(name)}/end`, { method: 'POST', body: { reason, version } })
}

export function waitingPeriods(): Promise<{ periods: WaitingPeriod[] }> {
  return read<{ periods: WaitingPeriod[] }>(`${BASE}/periods`)
}

export function answerPeriod(name: string, startsOn: string, answer: PeriodAnswer, version: string): Promise<{ changed: boolean }> {
  return request(`${goalPath(name)}/periods/${encodeURIComponent(startsOn)}`, { method: 'POST', body: { ...answer, version } })
}

export function goalVersions(name: string): Promise<GoalVersion[]> {
  return read<GoalVersion[]>(`${goalPath(name)}/versions`)
}
