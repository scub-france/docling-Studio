/**
 * The rail of a turn: one staff per document, one bar per section. The
 * sections offered by the ranking stand out, the sections read light up in
 * the colour of their document, and each citation sits on the section it was
 * taken from. A line runs through the staffs that were read, down the marks
 * of the documents and under each staff as far as its last section read.
 * Everything here is computed from the turn alone.
 */
import type { ChatTurn, DocumentCandidate, SkippedDocument } from './types'

/** Past this, sections share bars: a 400-section manual stays one line. */
export const MAX_BARS = 60

export interface StaffBar {
  /** The first section the bar stands for, by its place in the document. */
  position: number
  state: 'rest' | 'offered' | 'read'
  /** 0 to 1 of the staff's height. */
  height: number
}

export interface StaffRead {
  order: number
  round: number
  ref: string
  title: string
  pageStart: number
  pageEnd: number
  /** The bar of the staff the section lit. */
  bar: number
  /** The citations taken from it, and how many of them are to check. */
  cites: number[]
  uncertain: number
  /** What the ranking saw of it, when it was among the sections offered. */
  snippet: string | null
}

export interface StaffCite {
  n: number
  certainty: 'solid' | 'uncertain'
  bar: number
  /** Its place among the citations of the same bar, from 0. */
  slot: number
}

/** Where the reading line passes on a staff. */
export interface StaffLine {
  /** It comes from a staff above, and goes on to one below. */
  above: boolean
  below: boolean
  /** The bar it runs to under this staff; null when nothing was read here. */
  run: number | null
}

export interface Staff {
  document: DocumentCandidate
  bars: StaffBar[]
  reads: StaffRead[]
  cites: StaffCite[]
  line: StaffLine
}

export interface Rail {
  /** The documents read, in rank order. */
  kept: Staff[]
  /** The documents the ranking listed and set aside. */
  setAside: Staff[]
  skipped: SkippedDocument[]
  /** Documents of the perimeter that are not listed at all. */
  notShown: number
}

/** A steady, uneven skyline: the same bar has the same height at every render. */
function restHeight(index: number): number {
  const noise = ((Math.imul(index + 1, 2654435761) >>> 0) % 1000) / 1000
  return 0.28 + 0.3 * noise
}

/** How many bars a document of `sectionCount` sections is drawn with. */
export function barCount(sectionCount: number): number {
  return Math.min(Math.max(sectionCount, 0), MAX_BARS)
}

/** The bar that stands for the section at `position`, among `sectionCount`. */
export function binBars(position: number, sectionCount: number): number {
  const count = barCount(sectionCount)
  if (count === 0) return 0
  const bar = sectionCount <= MAX_BARS ? position : Math.floor((position * count) / sectionCount)
  return Math.min(Math.max(bar, 0), count - 1)
}

function buildStaff(turn: ChatTurn, document: DocumentCandidate): Staff {
  const mine = <T extends { documentId: string }>(items: readonly T[]): T[] =>
    items.filter((item) => item.documentId === document.documentId)
  const offered = mine(turn.candidates)
  const reads = mine(turn.reads)
  const citations = mine(turn.citations)
  // A turn can read a section past the count its card gave: it still gets a bar.
  const sections = Math.max(
    document.sectionCount,
    ...[...offered, ...reads].map((section) => section.position + 1),
  )
  const count = barCount(sections)
  const barOf = (position: number): number => binBars(position, sections)

  const bars: StaffBar[] = Array.from({ length: count }, (_, index) => ({
    position: sections <= MAX_BARS ? index : Math.ceil((index * sections) / count),
    state: 'rest',
    height: restHeight(index),
  }))
  for (const candidate of offered) {
    const bar = bars[barOf(candidate.position)]
    bar.state = 'offered'
    bar.height = Math.max(bar.height, 0.6 + 0.25 * Math.min(Math.max(candidate.score, 0), 1))
  }
  for (const read of reads) {
    const bar = bars[barOf(read.position)]
    bar.state = 'read'
    bar.height = 1
  }

  const onBar = new Map<number, number>()
  const cites: StaffCite[] = citations.map((citation) => {
    const bar = barOf(citation.sectionPosition)
    const slot = onBar.get(bar) ?? 0
    onBar.set(bar, slot + 1)
    return { n: citation.n, certainty: citation.certainty.level, bar, slot }
  })

  return {
    document,
    bars,
    cites,
    reads: reads.map((read) => {
      const from = citations.filter((citation) => citation.sectionRef === read.ref)
      return {
        order: read.order,
        round: read.round,
        ref: read.ref,
        title: read.title,
        pageStart: read.pageStart,
        pageEnd: read.pageEnd,
        bar: barOf(read.position),
        cites: from.map((citation) => citation.n),
        uncertain: from.filter((citation) => citation.certainty.level === 'uncertain').length,
        snippet: offered.find((candidate) => candidate.ref === read.ref)?.snippet ?? null,
      }
    }),
    line: { above: false, below: false, run: null },
  }
}

/** Draw the reading line through the staffs that were read, from the first to the last. */
function threadLine(staffs: Staff[]): void {
  const read = staffs.flatMap((staff, index) => (staff.reads.length ? [index] : []))
  if (!read.length) return
  const first = read[0]
  const last = read[read.length - 1]
  staffs.forEach((staff, index) => {
    staff.line = {
      above: index > first && index <= last,
      below: index >= first && index < last,
      run: staff.reads.length ? Math.max(...staff.reads.map((item) => item.bar)) : null,
    }
  })
}

/** The rail of a turn. */
export function buildStaffs(turn: ChatTurn): Rail {
  const byRank = [...turn.documents].sort((a, b) => a.rank - b.rank)
  const kept = byRank.filter((document) => document.kept).map((doc) => buildStaff(turn, doc))
  threadLine(kept)
  return {
    kept,
    setAside: byRank.filter((document) => !document.kept).map((doc) => buildStaff(turn, doc)),
    skipped: turn.skipped,
    notShown: turn.notShown,
  }
}
