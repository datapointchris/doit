import { diffLines } from 'diff'

export type LineKind = 'same' | 'added' | 'removed'

export interface DiffLine {
  kind: LineKind
  text: string
}

// The lines that turn `before` into `after`, each kept, removed or added.
export function lineDiff(before: string, after: string): DiffLine[] {
  const lines: DiffLine[] = []
  for (const part of diffLines(before, after)) {
    if (!part.value) continue
    const kind: LineKind = part.added ? 'added' : part.removed ? 'removed' : 'same'
    for (const text of part.value.replace(/\n$/, '').split('\n')) lines.push({ kind, text })
  }
  return lines
}
