import type { Document } from '../../shared/types'

/** A PDF by its type, or by its name when the browser gives no type. */
export function isPdf(file: File): boolean {
  return file.type === 'application/pdf' || file.name.toLowerCase().endsWith('.pdf')
}

/** The search of the document lists: part of the file name, whatever the case. */
export function matchesFilename(doc: Pick<Document, 'filename'>, query: string): boolean {
  const q = query.trim().toLowerCase()
  return !q || doc.filename.toLowerCase().includes(q)
}
