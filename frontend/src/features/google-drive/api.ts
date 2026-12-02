import { apiFetch } from '@/shared/api/http'
import type {
  DriveAuthorizeUrlResponse,
  DriveConnectionStatus,
  DriveFolderListing,
  OpenDriveAnalysisResponse,
} from './types'

export function fetchDriveConnection(): Promise<DriveConnectionStatus> {
  return apiFetch<DriveConnectionStatus>('/api/drive/connection')
}

export function connectFakeDrive(payload?: {
  code?: string
  email?: string
  displayName?: string
}): Promise<DriveConnectionStatus> {
  return apiFetch<DriveConnectionStatus>('/api/drive/connect-fake', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload ?? {}),
  })
}

export function createDriveAuthorizeUrl(
  redirectUri: string,
  codeChallenge?: string,
): Promise<DriveAuthorizeUrlResponse> {
  return apiFetch<DriveAuthorizeUrlResponse>('/api/drive/oauth/authorize-url', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      redirectUri,
      ...(codeChallenge ? { codeChallenge } : {}),
    }),
  })
}

export function exchangeDriveOAuthCode(payload: {
  code: string
  redirectUri?: string
  state?: string
  codeVerifier?: string
}): Promise<DriveConnectionStatus> {
  return apiFetch<DriveConnectionStatus>('/api/drive/oauth/exchange', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
}

export function disconnectDrive(): Promise<void> {
  return apiFetch<void>('/api/drive/connection', { method: 'DELETE' })
}

export function fetchDriveNodes(
  folderId = 'root',
  pageToken?: string | null,
): Promise<DriveFolderListing> {
  const qs = new URLSearchParams({ folderId })
  if (pageToken) qs.set('pageToken', pageToken)
  return apiFetch<DriveFolderListing>(`/api/drive/nodes?${qs.toString()}`)
}

export function openDriveAnalysis(
  fileId: string,
  sisterFileId?: string | null,
): Promise<OpenDriveAnalysisResponse> {
  return apiFetch<OpenDriveAnalysisResponse>(
    `/api/drive/files/${encodeURIComponent(fileId)}/open-analysis`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(sisterFileId ? { sisterFileId } : {}),
    },
  )
}

export function getDrivePdfContentUrl(fileId: string): string {
  return `/api/drive/files/${encodeURIComponent(fileId)}/content`
}
