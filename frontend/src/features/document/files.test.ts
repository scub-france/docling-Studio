import { describe, expect, it } from 'vitest'

import { isPdf, matchesFilename } from './files'

describe('isPdf', () => {
  it('reads the type, or the name when there is no type', () => {
    expect(isPdf(new File([''], 'scan', { type: 'application/pdf' }))).toBe(true)
    expect(isPdf(new File([''], 'Report.PDF'))).toBe(true)
    expect(isPdf(new File([''], 'notes.txt', { type: 'text/plain' }))).toBe(false)
  })
})

describe('matchesFilename', () => {
  it('matches part of the file name, whatever the case, and everything when empty', () => {
    expect(matchesFilename({ filename: 'Manual_Install.pdf' }, 'manual')).toBe(true)
    expect(matchesFilename({ filename: 'report.pdf' }, 'manual')).toBe(false)
    expect(matchesFilename({ filename: 'report.pdf' }, '  ')).toBe(true)
  })

  it('ignores the spaces around the query', () => {
    expect(matchesFilename({ filename: 'report.pdf' }, ' report ')).toBe(true)
  })
})
