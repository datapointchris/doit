// Each record field's help, read at build from schemas/<kind>-records.schema.json.
// A pursuit's fields carry the same help in `doit pursuits create --help`.
import cycleRecords from '../../../schemas/cycle-records.schema.json'
import pileRecords from '../../../schemas/pile-records.schema.json'
import pursuitRecords from '../../../schemas/pursuit-records.schema.json'
import type { RecordKind } from '../api/records'

interface PropertySchema {
  description?: string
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

export interface FieldHelp {
  // The help for the name a record is kept by.
  name: string
  // Each settings field, in the order the schema declares them, with its help.
  fields: ReadonlyMap<string, string>
}

function helpOf(schema: RecordsSchema): FieldHelp {
  const record = schema.properties.records.items.properties
  const fields = new Map(Object.entries(record.settings.properties).map(([key, field]) => [key, field.description ?? '']))
  return { name: record.name.description ?? '', fields }
}

export const FIELD_HELP: Record<RecordKind, FieldHelp> = {
  pursuits: helpOf(pursuitRecords as RecordsSchema),
  piles: helpOf(pileRecords as RecordsSchema),
  cycles: helpOf(cycleRecords as RecordsSchema),
}
