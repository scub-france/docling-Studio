import { apiFetch } from '@/shared/api/http'
import type { PageReviewState } from '@/shared/types'

function base(analysisId: string): string {
  return `/api/analyses/${encodeURIComponent(analysisId)}/page-reviews`
}

/** The verified pages of an analysis, and which changed since (#459). */
export function fetchPageReviews(analysisId: string): Promise<PageReviewState> {
  return apiFetch<PageReviewState>(base(analysisId))
}

/** Mark a page verified, as it reads now with its saved edits. */
export function verifyPage(analysisId: string, pageNumber: number): Promise<PageReviewState> {
  return apiFetch<PageReviewState>(`${base(analysisId)}/${pageNumber}`, { method: 'PUT' })
}

/** Take the verified mark off a page. */
export function unverifyPage(analysisId: string, pageNumber: number): Promise<PageReviewState> {
  return apiFetch<PageReviewState>(`${base(analysisId)}/${pageNumber}`, { method: 'DELETE' })
}
