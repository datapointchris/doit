// One version in a SavedVersions panel: the text it held, who saved it and since when.
export interface SavedVersion {
  text: string
  edited_by: string | null
  valid_from: string
}
