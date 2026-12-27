const timeFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

// An instant the service answered, in the browser's own zone and words.
export function when(instant: string): string {
  return timeFormat.format(new Date(instant))
}
