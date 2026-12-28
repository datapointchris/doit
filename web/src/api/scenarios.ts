import { anyUnsaved } from '../unsaved'
import { Refused, request } from './request'

// One saved scenario as the list names it, as schemas/scenario-list.schema.json describes it.
export interface ScenarioSummary {
  name: string
  note: string | null
  week_hours: number | null
  goals: string[]
  edited_by: string
  valid_from: string
  version: string
}

export interface ScenarioList {
  scenarios: ScenarioSummary[]
  no_scenarios_text: string | null
  // The goals in force and the tracked week as one scenario's text, which a new scenario starts from.
  from_goals_text: string
}

// One goal of a scenario read every way, as `definitions/goal_reading` in schemas/scenario.schema.json describes it.
export interface ScenarioGoal {
  goal: string
  statement: string
  measure_words: string
  pursuit: string | null
  unit: string
  target: number | null
  starts_on: string
  ends_on: string | null
  asks_text: string | null
  cells: string[] | null
  toward_failed: string | null
  finish_text: string
  hours_a_week: number | null
  hours_basis: string | null
  failed: string | null
}

export interface MonthGoal {
  goal: string
  asks: number
  done_by_end: number | null
  target_met: boolean | null
  hours_a_week: number | null
}

export interface Month {
  month: string
  starts_on: string
  ends_on: string
  hours_a_week: number
  goals: MonthGoal[]
}

// What adopting a scenario writes, as `definitions/adoption` in schemas/scenario.schema.json describes it.
// What each line of an adoption's plan does, as the service names it.
export type AdoptionLineKind = 'adds' | 'changes' | 'ends' | 'keeps' | 'week'

export interface Adoption {
  plan_version: string
  refused: string | null
  changes_nothing: boolean
  lines: string[]
  // What each of `lines` does, at the same place. A service older than the field answers none.
  line_kinds?: AdoptionLineKind[]
}

export interface Scenario {
  name: string
  version: string
  edited_by: string
  valid_from: string
  text: string
  read_failed: string | null
  note: string | null
  week_hours: number | null
  taken: Record<string, number> | null
  goals: ScenarioGoal[]
  months: Month[]
  adoption: Adoption | null
}

// One saved version, deletes among them, as schemas/scenario-history.schema.json describes it, oldest first.
export interface ScenarioVersion {
  // Its place among the scenario's versions, deletes counted, as the change history names a save.
  number: number
  text: string
  version: string
  deleted_at: string | null
  edited_by: string
  valid_from: string
  valid_to: string | null
}

export interface ComparedScenario {
  name: string
  note: string | null
  fit: { summary_text: string }
}

// One printed row of the compare, as schemas/scenario-compare.schema.json describes it, already worded.
export interface CompareRow {
  group: string
  label: string
  cells: string[]
  note: string | null
}

export interface Compared {
  scenarios: ComparedScenario[]
  rows: CompareRow[]
}

export interface SavedScenario {
  scenario: { name: string; version: string; edited_by: string; valid_from: string }
  changed: boolean
}

export interface Adopted {
  adoption: Adoption
  changed: boolean
}

const BASE = '/api/v1/scenarios'

function read<T>(path: string): Promise<T> {
  return request<T>(path, { holdsUnsaved: anyUnsaved.value })
}

function scenarioPath(name: string): string {
  return `${BASE}/${encodeURIComponent(name)}`
}

// The service's own 404 carries no code. One with `unknown_route` is a release that serves no such route.
function absent(error: unknown): boolean {
  return error instanceof Refused && error.status === 404 && !error.code
}

export function listScenarios(): Promise<ScenarioList> {
  return read<ScenarioList>(BASE)
}

// The scenario as saved, or null where none by that name is listed, deleted ones among them.
export async function readScenario(name: string): Promise<Scenario | null> {
  try {
    return await read<Scenario>(scenarioPath(name))
  } catch (error) {
    if (absent(error)) return null
    throw error
  }
}

// Every version, or null where no scenario was ever saved by that name.
export async function scenarioVersions(name: string): Promise<ScenarioVersion[] | null> {
  try {
    return (await read<{ versions: ScenarioVersion[] }>(`${scenarioPath(name)}/history`)).versions
  } catch (error) {
    if (absent(error)) return null
    throw error
  }
}

export function compareScenarios(names: string[]): Promise<Compared> {
  const query = new URLSearchParams(names.map((name) => ['scenario', name]))
  return read<Compared>(`${BASE}/compare?${query}`)
}

// A scenario never saved, or deleted, saves on the version "".
export function saveScenario(name: string, text: string, version: string): Promise<SavedScenario> {
  return request<SavedScenario>(scenarioPath(name), { method: 'PUT', body: { text, version } })
}

export function deleteScenario(name: string, version: string): Promise<SavedScenario> {
  return request<SavedScenario>(`${scenarioPath(name)}?${new URLSearchParams({ version })}`, { method: 'DELETE' })
}

export function adoptScenario(name: string, version: string, planVersion: string): Promise<Adopted> {
  return request<Adopted>(`${scenarioPath(name)}/adopt`, { method: 'POST', body: { version, plan_version: planVersion } })
}
