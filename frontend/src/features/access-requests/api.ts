import { apiFetch } from '@/shared/api/http'
import type { AccessRequest, AccessRequestRole, DocumentAccessStatus } from './types'

export function fetchDocumentAccessStatus(documentId: string): Promise<DocumentAccessStatus> {
  return apiFetch<DocumentAccessStatus>(
    `/api/access-requests/documents/${encodeURIComponent(documentId)}/status`,
  )
}

export function createAccessRequest(
  documentId: string,
  message?: string | null,
): Promise<AccessRequest> {
  const trimmed = message?.trim()
  return apiFetch<AccessRequest>('/api/access-requests', {
    method: 'POST',
    body: JSON.stringify({ documentId, message: trimmed ? trimmed : null }),
  })
}

export function fetchMyAccessRequests(): Promise<AccessRequest[]> {
  return apiFetch<AccessRequest[]>('/api/access-requests/mine')
}

export function fetchAccessRequestInbox(): Promise<AccessRequest[]> {
  return apiFetch<AccessRequest[]>('/api/access-requests/inbox')
}

/** `expiresAt` (ISO, strictly in the future) follows share expiry; omit it for a permanent grant. */
export function approveAccessRequest(
  requestId: string,
  role: AccessRequestRole,
  expiresAt?: string | null,
): Promise<AccessRequest> {
  const body: { role: AccessRequestRole; expiresAt?: string } = { role }
  if (expiresAt) body.expiresAt = expiresAt
  return apiFetch<AccessRequest>(`/api/access-requests/${encodeURIComponent(requestId)}/approve`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function denyAccessRequest(requestId: string): Promise<AccessRequest> {
  return apiFetch<AccessRequest>(`/api/access-requests/${encodeURIComponent(requestId)}/deny`, {
    method: 'POST',
  })
}
