/**
 * The section strip of a turn: the document as a row of bars, one per
 * section, where the sections read light up. It says at a glance how little
 * of the document was read to answer.
 */
import type { AskCandidate, AskRead } from './types'

export interface StripBar {
  /** 0 to 1 of the strip's height. */
  height: number
  state: 'read' | 'candidate' | 'rest'
  /** The section the bar stands for, when it is one the ranker offered. */
  ref: string | null
}

/** Past this, sections share bars: the strip keeps the width of the panel. */
export const MAX_STRIP_BARS = 48

interface StripInput {
  sectionCount: number
  candidates: readonly AskCandidate[]
  reads: readonly AskRead[]
  /** Pages of the document, to place a section along the strip; guessed from the candidates without it. */
  pageCount?: number
}

/** A steady, uneven skyline: the same bar has the same height at every render. */
function restHeight(index: number): number {
  const noise = ((Math.imul(index + 1, 2654435761) >>> 0) % 1000) / 1000
  return 0.22 + 0.26 * noise
}

/** The free slot nearest to `wanted`, looking after it first. */
function freeSlot(taken: ReadonlySet<number>, wanted: number, count: number): number | null {
  for (let step = 0; step < count; step += 1) {
    for (const slot of [wanted + step, wanted - step]) {
      if (slot >= 0 && slot < count && !taken.has(slot)) return slot
    }
  }
  return null
}

/**
 * The bars of a turn. The backend does not say where a section sits among
 * the others: a section is placed along the strip by the page it starts on,
 * which is close enough for a picture.
 */
export function stripBars(input: StripInput): StripBar[] {
  const { sectionCount, candidates, reads } = input
  const count = Math.min(Math.max(sectionCount, candidates.length, reads.length), MAX_STRIP_BARS)
  if (count <= 0) return []
  const bars: StripBar[] = Array.from({ length: count }, (_, index) => ({
    height: restHeight(index),
    state: 'rest',
    ref: null,
  }))

  const readRefs = new Set(reads.map((read) => read.ref))
  const known = new Set(candidates.map((candidate) => candidate.ref))
  // A section read that the ranker did not list (asked for by hand) still shows.
  const sections = [
    ...candidates.map((candidate) => ({
      ref: candidate.ref,
      pageStart: candidate.pageStart,
      pageEnd: candidate.pageEnd,
      height: 0.45 + 0.55 * Math.min(Math.max(candidate.score, 0), 1),
      read: candidate.read || readRefs.has(candidate.ref),
    })),
    ...reads
      .filter((read) => !known.has(read.ref))
      .map((read) => ({
        ref: read.ref,
        pageStart: read.pageStart,
        pageEnd: read.pageEnd,
        height: 0.8,
        read: true,
      })),
  ].sort((a, b) => a.pageStart - b.pageStart)

  const lastPage = Math.max(input.pageCount ?? 0, ...sections.map((section) => section.pageEnd), 1)
  const taken = new Set<number>()
  for (const section of sections) {
    const along = lastPage > 1 ? (section.pageStart - 1) / (lastPage - 1) : 0
    const wanted = Math.round(Math.min(Math.max(along, 0), 1) * (count - 1))
    const slot = freeSlot(taken, wanted, count)
    if (slot === null) break
    taken.add(slot)
    bars[slot] = {
      height: section.height,
      state: section.read ? 'read' : 'candidate',
      ref: section.ref,
    }
  }
  return bars
}
