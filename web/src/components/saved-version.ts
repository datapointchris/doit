// One version in a SavedVersions panel: the text it held, who saved it and since when.
export interface SavedVersion {
  text: string
  edited_by: string | null
  valid_from: string
  // What the version did where it was no save, such as `deleted`.
  label?: string
  // The number the service gives it. Where it gives none, a version is numbered by its place.
  number?: number
}
