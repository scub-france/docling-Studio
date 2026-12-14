import { describe, expect, it } from 'vitest'
import { LIBRARY, buildMenuRows, samePerimeter, sameSaid, sizeOfPerimeter } from './perimeter'
import type { PerimeterOffer } from './types'

const OFFER: PerimeterOffer = {
  library: { size: 206, preparing: 2 },
  tags: [
    { key: 'contrats', label: 'Contrats', size: 27 },
    { key: 'securite', label: 'Sécurité', size: 19 },
  ],
  documents: [
    {
      documentId: 'doc-1',
      title: 'Contrat de maintenance',
      filename: 'contrat.pdf',
      pageCount: 12,
    },
  ],
}

describe('buildMenuRows', () => {
  it('lists the library first, then the tags; documents come once something is typed', () => {
    const rows = buildMenuRows(OFFER, '', 'Whole library', LIBRARY)
    expect(rows.map((row) => [row.id, row.group, row.count])).toEqual([
      ['library', 'library', null],
      ['tag:contrats', 'tag', 27],
      ['tag:securite', 'tag', 19],
    ])
    expect(rows[0].choice).toEqual({ perimeter: { kind: 'library' }, label: '', size: 206 })
  })

  it('adds the documents the server found for the text typed, each one document large', () => {
    const rows = buildMenuRows(OFFER, 'contr', 'Whole library', LIBRARY)
    expect(rows.map((row) => row.id)).toEqual(['tag:contrats', 'tag:securite', 'doc:doc-1'])
    expect(rows[2].choice).toEqual({
      perimeter: { kind: 'document', documentId: 'doc-1' },
      label: 'Contrat de maintenance',
      size: 1,
    })
    expect(rows[2].count).toBe(12)
  })

  it('keeps the library while what is typed can still mean it, whatever the case and accents', () => {
    const named = (typed: string) =>
      buildMenuRows(OFFER, typed, 'Toute la bibliothèque', LIBRARY).some(
        (row) => row.group === 'library',
      )
    expect(named('BIBLIOTHEQUE')).toBe(true)
    expect(named('  toute ')).toBe(true)
    expect(named('contrat')).toBe(false)
  })

  it('marks the perimeter the conversation has', () => {
    const current = (perimeter: Parameters<typeof buildMenuRows>[3]) =>
      buildMenuRows(OFFER, 'c', 'Whole library', perimeter)
        .filter((row) => row.current)
        .map((row) => row.id)
    expect(current({ kind: 'tag', tag: 'securite', documentId: null })).toEqual(['tag:securite'])
    expect(current({ kind: 'document', documentId: 'doc-1' })).toEqual(['doc:doc-1'])
    expect(buildMenuRows(OFFER, '', 'Whole library', LIBRARY)[0].current).toBe(true)
  })
})

describe('comparing perimeters', () => {
  it('takes a missing key and a null one for the same', () => {
    expect(
      samePerimeter({ kind: 'library' }, { kind: 'library', tag: null, documentId: null }),
    ).toBe(true)
    expect(samePerimeter({ kind: 'tag', tag: 'a' }, { kind: 'tag', tag: 'b' })).toBe(false)
    expect(samePerimeter({ kind: 'tag', tag: 'a' }, { kind: 'document', documentId: 'a' })).toBe(
      false,
    )
  })

  it('compares what a turn recorded by kind and label; the library has one name', () => {
    expect(sameSaid({ kind: 'tag', label: 'A' }, { kind: 'tag', label: 'A' })).toBe(true)
    expect(sameSaid({ kind: 'tag', label: 'A' }, { kind: 'tag', label: 'B' })).toBe(false)
    expect(sameSaid({ kind: 'tag', label: 'A' }, { kind: 'document', label: 'A' })).toBe(false)
    expect(sameSaid({ kind: 'library', label: '' }, { kind: 'library', label: 'x' })).toBe(true)
  })
})

describe('sizeOfPerimeter', () => {
  const turns = [
    { perimeter: { kind: 'tag', label: 'Contrats', size: 25 } },
    { perimeter: { kind: 'library', label: '', size: 200 } },
    { perimeter: { kind: 'tag', label: 'Contrats', size: 27 } },
  ]
  const none = { library: null, chosen: null, turns: [] }

  it('is one for a document, and unknown when nothing said', () => {
    expect(sizeOfPerimeter({ kind: 'document', label: 'a.pdf' }, none)).toBe(1)
    expect(sizeOfPerimeter({ kind: 'tag', label: 'Contrats' }, none)).toBeNull()
    expect(sizeOfPerimeter({ kind: 'library', label: '' }, none)).toBeNull()
  })

  it('counts the library afresh, else as chosen, else as its last turn found it', () => {
    const said = { kind: 'library', label: '' }
    expect(sizeOfPerimeter(said, { library: 206, chosen: 204, turns })).toBe(206)
    expect(sizeOfPerimeter(said, { library: null, chosen: 204, turns })).toBe(204)
    expect(sizeOfPerimeter(said, { library: null, chosen: null, turns })).toBe(200)
  })

  it('takes a tag as large as when it was chosen, else as the last turn over it', () => {
    const said = { kind: 'tag', label: 'Contrats' }
    expect(sizeOfPerimeter(said, { library: 206, chosen: 30, turns })).toBe(30)
    expect(sizeOfPerimeter(said, { library: 206, chosen: null, turns })).toBe(27)
  })
})
