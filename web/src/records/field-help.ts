// Each record field's help, read at build from schemas/<kind>-records.schema.json.
// A pursuit's fields carry the same help in `doit pursuits create --help`, and
// a goal's in `doit goals set --help`.
import cycleRecords from '../../../schemas/cycle-records.schema.json'
import goalRecords from '../../../schemas/goal-records.schema.json'
import pileRecords from '../../../schemas/pile-records.schema.json'
import pursuitRecords from '../../../schemas/pursuit-records.schema.json'
import type { FormKind } from './forms'

interface PropertySchema {
  description?: string
  enum?: unknown[]
  examples?: unknown[]
  readOnly?: boolean
}

interface RecordsSchema {
  properties: {
    records: {
      items: {
        properties: {
          name: PropertySchema
          settings: { properties: Record<string, PropertySchema> }
        }
      }
    }
  }
}

interface GoalsSchema {
  definitions: {
    goal: { properties: { name: PropertySchema } }
    settings: { properties: Record<string, PropertySchema> }
  }
}

export interface FieldHelp {
  // The help for the name a record is kept by.
  name: string
  // Each settings field, in the order the schema declares them, with its help.
  fields: ReadonlyMap<string, string>
  // The values a field's schema names, as its enum or its examples, for a `choice` control.
  choices: ReadonlyMap<string, readonly string[]>
  // The settings the schema marks readOnly, which the service fills itself.
  filled: readonly string[]
}

function helpOf(name: PropertySchema, settings: Record<string, PropertySchema>): FieldHelp {
  const fields = new Map(Object.entries(settings).map(([key, field]) => [key, field.description ?? '']))
  const choices = new Map(
    Object.entries(settings)
      .map(([key, field]) => [key, (field.enum ?? field.examples ?? []).map(String)] as const)
      .filter(([, values]) => values.length > 0),
  )
  const filled = Object.entries(settings)
    .filter(([, field]) => field.readOnly === true)
    .map(([key]) => key)
  return { name: name.description ?? '', fields, choices, filled }
}

function recordsHelp(schema: RecordsSchema): FieldHelp {
  const record = schema.properties.records.items.properties
  return helpOf(record.name, record.settings.properties)
}

const goals = (goalRecords as GoalsSchema).definitions

export const FIELD_HELP: Record<FormKind, FieldHelp> = {
  pursuits: recordsHelp(pursuitRecords as RecordsSchema),
  piles: recordsHelp(pileRecords as RecordsSchema),
  cycles: recordsHelp(cycleRecords as RecordsSchema),
  goals: helpOf(goals.goal.properties.name, goals.settings.properties),
}
