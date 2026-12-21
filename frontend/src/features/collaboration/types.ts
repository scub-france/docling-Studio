export type DocumentVisibility = 'org' | 'private'
export type WorkspaceVisibility = 'org' | 'restricted'
export type WorkspaceRole = 'viewer' | 'editor' | 'admin'
export type DocumentShareRole = 'viewer' | 'editor'

export interface OrgMember {
  userId: string
  email: string | null
  displayName: string | null
  roles: string[]
  lastSeenAt: string
}

export interface Workspace {
  id: string
  name: string
  slug: string
  description: string | null
  visibility: WorkspaceVisibility
  createdByUserId: string
  createdAt: string
  documentCount: number
  memberRole: WorkspaceRole | null
  canWrite: boolean
  canManage: boolean
}

export interface CreateWorkspaceInput {
  name: string
  description?: string | null
  visibility: WorkspaceVisibility
}

export interface UpdateWorkspaceInput {
  name?: string
  description?: string | null
  visibility?: WorkspaceVisibility
}

/** Who a share or workspace membership targets: one user (or email invite) or a whole group. */
export type GranteeType = 'user' | 'group'

export interface WorkspaceMember {
  id: string
  workspaceId: string
  userId: string | null
  email: string | null
  displayName: string | null
  role: WorkspaceRole
  addedByUserId: string
  createdAt: string
  granteeType?: GranteeType
  groupId?: string | null
  groupName?: string | null
}

export interface AddWorkspaceMemberInput {
  userId?: string
  email?: string
  groupId?: string
  role: WorkspaceRole
}

export interface DocumentShare {
  id: string
  documentId: string
  userId: string | null
  email: string | null
  displayName: string | null
  role: DocumentShareRole
  grantedByUserId: string
  createdAt: string
  /** ISO 8601 UTC instant the grant stops; `null`/absent = never expires. */
  expiresAt?: string | null
  /** True once `expiresAt` has passed: the grant no longer gives access. */
  expired?: boolean
  granteeType?: GranteeType
  groupId?: string | null
  groupName?: string | null
}

export interface CreateDocumentShareInput {
  userId?: string
  email?: string
  groupId?: string
  role: DocumentShareRole
  /** ISO 8601, in the future. `null` removes the expiry; omitted keeps the current one. */
  expiresAt?: string | null
}

/** View-only link to a document; only signed-in users of the same org can redeem it. */
export interface ShareLink {
  id: string
  documentId: string
  role: 'viewer'
  createdByUserId: string
  createdAt: string
  expiresAt: string | null
  revokedAt: string | null
  expired: boolean
  revoked: boolean
  active: boolean
  /** Plaintext token: present only in the creation response, never again. */
  token?: string | null
}

export interface CreateShareLinkInput {
  /** ISO 8601, in the future; omitted = the link never expires. */
  expiresAt?: string
}

/** Org-level group (team) usable as a share or workspace grantee. */
export interface Group {
  id: string
  name: string
  memberCount: number
  createdAt: string
}

export interface GroupMember {
  groupId: string
  userId: string
  email: string | null
  displayName: string | null
  createdAt: string
}

export interface UpdateDocumentAccessInput {
  visibility?: DocumentVisibility
  workspaceId?: string | null
}

export interface TransferOwnershipInput {
  ownerUserId: string
}

/** Active filter in the library workspace bar: all docs, unassigned docs, or a workspace ID. */
export type WorkspaceFilter = 'all' | 'unassigned' | string
