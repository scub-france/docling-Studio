import { apiFetch, apiFetchResponse, readApiError } from '@/shared/api/http'
import { analysisIdQuery } from '@/shared/api/query'
import type {
  AnalysisEditRequest,
  AnalysisEditSaveResponse,
  AnalysisEditorResponse,
  AnalysisEditHistoryEntry,
  AnalysisEditActiveChange,
  EditConflictInfo,
} from './types'

export class AnalysisEditConflictError extends Error {
  readonly status = 409 as const
  readonly info: EditConflictInfo

  constructor(info: EditConflictInfo) {
    super(`409: ${info.message}`)
    this.name = 'AnalysisEditConflictError'
    this.info = info
  }
}

function formatIfMatch(expectedHeadEditId: string | null | undefined): string | undefined {
  if (expectedHeadEditId === undefined) return undefined
  return `"${expectedHeadEditId ?? '0'}"`
}

async function readConflictOrApiError(response: Response): Promise<Error> {
  if (response.status === 409) {
    try {
      const contentType = response.headers.get('content-type') ?? ''
      if (contentType.includes('application/json')) {
        const body = await response.json()
        const detail = body?.detail
        if (typeof detail === 'string') {
          return new AnalysisEditConflictError({ message: detail })
        }
        if (detail && typeof detail === 'object') {
          const message =
            typeof detail.message === 'string' && detail.message
              ? detail.message
              : 'Another editor saved a newer revision.'
          return new AnalysisEditConflictError({
            message,
            currentHeadEditId:
              typeof detail.currentHeadEditId === 'string' ? detail.currentHeadEditId : null,
            expectedHeadEditId:
              typeof detail.expectedHeadEditId === 'string' ? detail.expectedHeadEditId : null,
            currentSequence:
              typeof detail.currentSequence === 'number' ? detail.currentSequence : null,
            expectedSequence:
              typeof detail.expectedSequence === 'number' ? detail.expectedSequence : null,
          })
        }
      }
    } catch {
      // Fall through to generic conflict error.
    }
    return new AnalysisEditConflictError({
      message: 'Another editor saved a newer revision.',
    })
  }
  return readApiError(response)
}

export function fetchAnalysisEditor(
  documentId: string,
  signal?: AbortSignal,
  analysisId?: string,
): Promise<AnalysisEditorResponse> {
  const query = analysisIdQuery(analysisId)
  return apiFetch<AnalysisEditorResponse>(`/api/documents/${documentId}/analysis-editor${query}`, {
    signal,
  })
}

export function previewAnalysisEdits(
  documentId: string,
  body: AnalysisEditRequest,
  signal?: AbortSignal,
  analysisId?: string,
): Promise<AnalysisEditorResponse> {
  const query = analysisIdQuery(analysisId)
  return apiFetch<AnalysisEditorResponse>(
    `/api/documents/${documentId}/analysis-edits/preview${query}`,
    { method: 'POST', body: JSON.stringify(body), signal },
  )
}

export async function saveAnalysisEdits(
  documentId: string,
  body: AnalysisEditRequest,
  analysisId?: string,
): Promise<AnalysisEditSaveResponse> {
  const query = analysisIdQuery(analysisId)
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const ifMatch = formatIfMatch(body.expectedHeadEditId)
  if (ifMatch) headers['If-Match'] = ifMatch
  const response = await apiFetchResponse(`/api/documents/${documentId}/analysis-edits${query}`, {
    method: 'POST',
    headers,
    body: JSON.stringify(body),
  })
  if (!response.ok) throw await readConflictOrApiError(response)
  return response.json() as Promise<AnalysisEditSaveResponse>
}

export function fetchAnalysisEditHistory(
  documentId: string,
  analysisId?: string,
): Promise<AnalysisEditHistoryEntry[]> {
  const query = analysisIdQuery(analysisId)
  return apiFetch<AnalysisEditHistoryEntry[]>(
    `/api/documents/${documentId}/analysis-edits/history${query}`,
  )
}

export async function setAnalysisEditActive(
  documentId: string,
  {
    sequence,
    active,
    expectedAppliedThroughSequence,
    expectedHeadEditId,
  }: AnalysisEditActiveChange,
  analysisId?: string,
): Promise<AnalysisEditorResponse> {
  const query = analysisIdQuery(analysisId)
  const headers: Record<string, string> = { 'Content-Type': 'application/json' }
  const ifMatch = formatIfMatch(expectedHeadEditId)
  if (ifMatch) headers['If-Match'] = ifMatch
  const payload: Record<string, unknown> = { active, expectedAppliedThroughSequence }
  if (expectedHeadEditId !== undefined) payload.expectedHeadEditId = expectedHeadEditId
  const response = await apiFetchResponse(
    `/api/documents/${documentId}/analysis-edits/history/${sequence}${query}`,
    {
      method: 'PATCH',
      headers,
      body: JSON.stringify(payload),
    },
  )
  if (!response.ok) throw await readConflictOrApiError(response)
  return response.json() as Promise<AnalysisEditorResponse>
}
