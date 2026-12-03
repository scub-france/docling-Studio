import type { AnalysisSummary } from '../../shared/types'
import { computeAnalysisProgress } from './progress'

export type DocumentAnalysisAction =
  | { kind: 'none' }
  | { kind: 'direct'; analysis: AnalysisSummary }
  | { kind: 'picker'; analyses: AnalysisSummary[] }

export function parseAnalysisTimestamp(value: string): number {
  return Date.parse(value) || 0
}

/** Sort analyses newest-first by creation timestamp. */
export function sortAnalysesNewestFirst(analyses: readonly AnalysisSummary[]): AnalysisSummary[] {
  return [...analyses].sort(
    (a, b) => parseAnalysisTimestamp(b.createdAt) - parseAnalysisTimestamp(a.createdAt),
  )
}

/** Filter analyses by document filename/id query and sort newest-first. */
export function filterAndSortAnalyses(
  analyses: readonly AnalysisSummary[],
  query: string,
): AnalysisSummary[] {
  const normalized = query.trim().toLocaleLowerCase()
  const filtered = normalized
    ? analyses.filter((analysis) =>
        (analysis.documentFilename || analysis.documentId).toLocaleLowerCase().includes(normalized),
      )
    : analyses
  return sortAnalysesNewestFirst(filtered)
}

/** Group analyses by document ID, sorted newest-first per document. */
export function groupAnalysesByDocument(
  analyses: readonly AnalysisSummary[],
): Map<string, AnalysisSummary[]> {
  const grouped = new Map<string, AnalysisSummary[]>()
  for (const analysis of analyses) {
    const existing = grouped.get(analysis.documentId)
    if (existing) {
      existing.push(analysis)
    } else {
      grouped.set(analysis.documentId, [analysis])
    }
  }
  for (const [docId, list] of grouped.entries()) {
    grouped.set(docId, sortAnalysesNewestFirst(list))
  }
  return grouped
}

/** Decide whether opening a document's analyses navigates directly or opens a picker. */
export function resolveDocumentAnalysisAction(
  analyses: readonly AnalysisSummary[],
): DocumentAnalysisAction {
  if (analyses.length === 0) return { kind: 'none' }
  if (analyses.length === 1) return { kind: 'direct', analysis: analyses[0] }
  return { kind: 'picker', analyses: sortAnalysesNewestFirst(analyses) }
}

/** Format an analysis status pill, including batched page progress when running. */
export function formatAnalysisStatusLabel(
  analysis: AnalysisSummary,
  nowMs: number,
  formatPercent: (percent: number) => string,
): string {
  if (analysis.status !== 'RUNNING') return analysis.status
  const progress = computeAnalysisProgress(analysis, nowMs)
  if (progress.kind !== 'pages') return analysis.status
  return `${analysis.status} · ${formatPercent(progress.percent)}`
}

export function formatAnalysisDate(value: string): string {
  const timestamp = Date.parse(value)
  if (!Number.isFinite(timestamp)) return value
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(timestamp))
}

export function shortenAnalysisText(value: string, length: number): string {
  return value.length > length ? `${value.slice(0, length)}...` : value
}
