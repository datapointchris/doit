import { anyUnsaved } from '../unsaved'
import { request } from './request'

// One row of the week view, as schemas/week.schema.json describes it.
export interface WeekRow {
  name: string
  kind: 'goal' | 'pursuit'
  goal: string | null
  pursuit: string | null
  unit: 'minutes' | 'count'
  starts_on: string
  ends_on: string
  span_text: string
  period_text: string | null
  amount: number
  done: number | null
  left: number | null
  days_behind: number | null
  share_done: number | null
  even_pace: number
  done_text: string | null
  left_text: string | null
  count_text: string | null
  count_failed: string | null
  days_done: string[] | null
  days_failed: string | null
  failed: string | null
}

export interface Week {
  week_starts_on: string
  week_text: string
  read_text: string
  today: string
  days: string[]
  even_pace: number
  goals: WeekRow[]
  pursuits: WeekRow[]
  no_goals_text: string | null
}

// One group and one row of the fit, as schemas/week-fit.schema.json describes them.
export interface FitGroup {
  group: 'taken' | 'goal' | 'pursuit' | 'habit'
  title: string
  rows: number
  priced: number
  hours: number | null
  hours_text: string
  running_hours: number
  running_text: string
  note: string | null
  failed: string | null
}

export interface FitRow {
  name: string
  kind: 'taken' | 'inside fleet' | 'goal' | 'pursuit' | 'habit'
  group: FitGroup['group']
  hours: number | null
  hours_text: string
  basis: string
  unpriced: string | null
  failed: string | null
  source: string | null
  pursuit: string | null
  goal: string | null
  habit_id: string | null
}

export interface Fit {
  week_text: string
  stated_hours: number | null
  priced_hours: number
  free_hours: number | null
  over_hours: number | null
  failed_sources: string[]
  summary_text: string
  no_hours_text: string | null
  groups: FitGroup[]
  rows: FitRow[]
}

// The tracked week, as schemas/tracked-week.schema.json describes it.
export interface TrackedWeek {
  hours: number | null
  taken: Record<string, number>
  habits_inside: Record<string, string>
  habits_inside_missing_pursuit: string[]
  budget_minutes: number | null
  forecast_day_minutes: number
  forecast_day_text: string
  edited_by: string | null
  valid_from: string | null
  version: string
}

// What a set of the tracked week sends: every field, replaced whole.
export interface TrackedWeekValues {
  hours: number | null
  taken: Record<string, number>
  habits_inside: Record<string, string>
  budget_minutes: number | null
}

const BASE = '/api/v1'

function read<T>(path: string): Promise<T> {
  return request<T>(path, { holdsUnsaved: anyUnsaved.value })
}

export function readWeek(): Promise<Week> {
  return read<Week>(`${BASE}/week`)
}

export function readFit(): Promise<Fit> {
  return read<Fit>(`${BASE}/fit`)
}

export function readTrackedWeek(): Promise<TrackedWeek> {
  return read<TrackedWeek>(`${BASE}/tracked-week`)
}

export function setTrackedWeek(values: TrackedWeekValues, version: string): Promise<{ tracked_week: TrackedWeek; changed: boolean }> {
  return request(`${BASE}/tracked-week`, { method: 'PUT', body: { ...values, version } })
}
