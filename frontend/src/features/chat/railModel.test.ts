import { describe, expect, it } from 'vitest'
import { eventsOf, turnOf } from './fixtures/streams'
import { MAX_BARS, barCount, binBars, buildStaffs } from './railModel'
import { blankTurn } from './turnReducer'

describe('buildStaffs', () => {
  it('has nothing to show before the documents are selected', () => {
    expect(buildStaffs(blankTurn())).toEqual({ kept: [], setAside: [], skipped: [], notShown: 0 })
  })

  it('gives one staff per document kept, in rank order, and sets the others aside', () => {
    const rail = buildStaffs(turnOf('find_library'))
    expect(rail.kept.map((staff) => staff.document.label)).toEqual(['D1', 'D2', 'D3'])
    expect(rail.kept.map((staff) => staff.document.rank)).toEqual([1, 2, 3])
    expect(rail.setAside.map((staff) => staff.document.label)).toEqual([
      'D4',
      'D5',
      'D6',
      'D7',
      'D8',
    ])
    // Set aside by the ranking: the server gives them no reason to be read.
    expect(rail.setAside.every((staff) => staff.document.reason === null)).toBe(true)
    expect(rail.notShown).toBe(3)
  })

  it('goes by the rank of a document, not by the order it is listed in', () => {
    const turn = turnOf('find_library')
    const shuffled = { ...turn, documents: [...turn.documents].reverse() }
    expect(buildStaffs(shuffled).kept.map((staff) => staff.document.label)).toEqual([
      'D1',
      'D2',
      'D3',
    ])
  })

  it('draws one bar per section: read, offered by the ranking, or neither', () => {
    const [manual] = buildStaffs(turnOf('one_document')).kept
    expect(manual.bars.map((bar) => bar.state)).toEqual([
      'read',
      'offered',
      'read',
      'offered',
      'read',
    ])
    expect(manual.bars.map((bar) => bar.position)).toEqual([0, 1, 2, 3, 4])
    expect(manual.bars.filter((bar) => bar.state === 'read').every((bar) => bar.height === 1)).toBe(
      true,
    )
  })

  it('lights the bars as the sections are read, one event at a time', () => {
    const states = (count: number) =>
      buildStaffs(turnOf('one_document', count)).kept[0]?.bars.map((bar) => bar.state)
    expect(states(2)).toEqual(['rest', 'rest', 'rest', 'rest', 'rest'])
    expect(states(3)).toEqual(['offered', 'offered', 'offered', 'offered', 'offered'])
    expect(states(4)).toEqual(['offered', 'offered', 'read', 'offered', 'offered'])
    expect(states(5)).toEqual(['read', 'offered', 'read', 'offered', 'offered'])
  })

  it('lists the sections read of a document in the order they were opened', () => {
    const [manual] = buildStaffs(turnOf('one_document')).kept
    expect(manual.reads.map((read) => [read.order, read.title, read.bar])).toEqual([
      [1, '2 Maintenance', 2],
      [2, 'Heat pump manual', 0],
      [3, '4 Safety', 4],
    ])
    expect(manual.reads[0].snippet).toContain('Replace the water filter')
  })

  it('makes sections share bars past sixty, so a long document stays one line', () => {
    // No document of the golden files is that long: the manual, as if it had 140 sections.
    const turn = turnOf('one_document')
    const at = [98, 7, 139]
    const long = {
      ...turn,
      documents: turn.documents.map((document) => ({ ...document, sectionCount: 140 })),
      candidates: [],
      reads: turn.reads.map((read, index) => ({ ...read, position: at[index] })),
    }
    const [guide] = buildStaffs(long).kept
    expect(guide.bars).toHaveLength(MAX_BARS)
    expect(guide.reads.map((read) => read.bar)).toEqual([42, 3, 59])
    expect(guide.bars[42].state).toBe('read')
    expect(guide.bars[3].state).toBe('read')
    // Each bar names the first section it stands for, and the last bar ends the document.
    expect(guide.bars[0].position).toBe(0)
    expect(guide.bars[59].position).toBeLessThan(140)
    expect(binBars(139, 140)).toBe(59)
  })

  it('puts each citation on the bar of its section, solid or to check', () => {
    const rail = buildStaffs(turnOf('answer_two_documents'))
    expect(rail.kept.map((staff) => staff.cites)).toEqual([
      [{ n: 1, certainty: 'solid', bar: 1, slot: 0 }],
      [{ n: 2, certainty: 'solid', bar: 0, slot: 0 }],
    ])
    const [manual] = buildStaffs(turnOf('mismatch_and_figures')).kept
    expect(manual.cites).toEqual([
      { n: 1, certainty: 'uncertain', bar: 2, slot: 0 },
      { n: 2, certainty: 'uncertain', bar: 2, slot: 1 },
    ])
    expect(manual.reads.map((read) => [read.cites, read.uncertain])).toEqual([
      [[1, 2], 2],
      [[], 0],
      [[], 0],
    ])
  })

  it('never shows a citation less doubtful once its answer is proved', () => {
    const events = eventsOf('mismatch_and_figures')
    const proofAt = events.findIndex((record) => record.event?.event === 'proof.updated')
    const levels = (count: number) =>
      buildStaffs(turnOf('mismatch_and_figures', count)).kept[0].cites.map((c) => c.certainty)
    expect(levels(proofAt)).toEqual(['uncertain', 'uncertain'])
    expect(levels(proofAt + 1)).toEqual(['uncertain', 'uncertain'])
  })

  it('stacks the citations of one section side by side', () => {
    const turn = turnOf('answer_two_documents')
    const twice = { ...turn, citations: [turn.citations[0], { ...turn.citations[0], n: 3 }] }
    expect(buildStaffs(twice).kept[0].cites.map((cite) => [cite.bar, cite.slot])).toEqual([
      [1, 0],
      [1, 1],
    ])
  })

  it('runs the reading line from the first staff read to the last, under each as far as it read', () => {
    const lines = buildStaffs(turnOf('find_library')).kept.map((staff) => staff.line)
    expect(lines).toEqual([
      { above: false, below: true, run: 1 },
      { above: true, below: true, run: 3 },
      { above: true, below: false, run: 0 },
    ])
  })

  it('draws no line while nothing is read, and passes a staff that was not read', () => {
    const none = buildStaffs(turnOf('find_library', 3)).kept.map((staff) => staff.line)
    expect(none.every((line) => !line.above && !line.below && line.run === null)).toBe(true)
    const turn = turnOf('find_library')
    const skipMiddle = { ...turn, reads: turn.reads.filter((read) => read.label !== 'D2') }
    expect(buildStaffs(skipMiddle).kept.map((staff) => staff.line)).toEqual([
      { above: false, below: true, run: 1 },
      { above: true, below: true, run: null },
      { above: true, below: false, run: 0 },
    ])
  })

  it('names the documents that could not be read', () => {
    expect(buildStaffs(turnOf('find_nothing_readable')).skipped).toEqual([
      { documentId: 'doc-blank', title: 'scan.pdf', reason: 'unreadable' },
    ])
  })

  it('still draws a section the turn read past the count of its document', () => {
    const turn = turnOf('one_document')
    const short = {
      ...turn,
      documents: turn.documents.map((document) => ({ ...document, sectionCount: 2 })),
    }
    const [staff] = buildStaffs(short).kept
    expect(staff.bars).toHaveLength(5)
    expect(barCount(0)).toBe(0)
  })
})
