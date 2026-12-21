export type AccessRequestStatus = 'pending' | 'approved' | 'denied'
export type AccessRequestRole = 'viewer' | 'editor'

export interface AccessRequest {
  id: string
  documentId: string
  /** Withheld from the requester until the request is approved. */
  documentFilename: string | null
  requesterUserId: string
  requesterEmail: string | null
  requesterDisplayName: string | null
  message: string | null
  status: AccessRequestStatus
  grantedRole: AccessRequestRole | null
  /** Expiry of the granted share (ISO), `null` when it never expires. */
  grantedExpiresAt: string | null
  decidedAt: string | null
  createdAt: string
}

/**
 * `access: 'none'` is the in-organization "no access" answer. A document of
 * another organization, or an unknown id, answers 404 instead.
 */
export interface DocumentAccessStatus {
  documentId: string
  access: 'granted' | 'none'
  canRequest: boolean
  request: AccessRequest | null
}
