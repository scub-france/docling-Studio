import { apiFetch } from '@/shared/api/http'
import type { Document } from '@/shared/types'
import type {
  AddWorkspaceMemberInput,
  CreateDocumentShareInput,
  CreateShareLinkInput,
  CreateWorkspaceInput,
  DocumentShare,
  Group,
  GroupMember,
  OrgMember,
  ShareLink,
  TransferOwnershipInput,
  UpdateDocumentAccessInput,
  UpdateWorkspaceInput,
  Workspace,
  WorkspaceMember,
} from './types'

export function searchOrgMembers(q?: string): Promise<OrgMember[]> {
  const trimmed = q?.trim()
  const query = trimmed ? `?q=${encodeURIComponent(trimmed)}` : ''
  return apiFetch<OrgMember[]>(`/api/org/members${query}`)
}

export function fetchWorkspaces(): Promise<Workspace[]> {
  return apiFetch<Workspace[]>('/api/workspaces')
}

export function createWorkspace(payload: CreateWorkspaceInput): Promise<Workspace> {
  return apiFetch<Workspace>('/api/workspaces', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function updateWorkspace(id: string, payload: UpdateWorkspaceInput): Promise<Workspace> {
  return apiFetch<Workspace>(`/api/workspaces/${id}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export async function deleteWorkspace(id: string): Promise<void> {
  await apiFetch(`/api/workspaces/${id}`, { method: 'DELETE' })
}

export function fetchWorkspaceMembers(workspaceId: string): Promise<WorkspaceMember[]> {
  return apiFetch<WorkspaceMember[]>(`/api/workspaces/${workspaceId}/members`)
}

export function addWorkspaceMember(
  workspaceId: string,
  payload: AddWorkspaceMemberInput,
): Promise<WorkspaceMember> {
  return apiFetch<WorkspaceMember>(`/api/workspaces/${workspaceId}/members`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function removeWorkspaceMember(workspaceId: string, memberId: string): Promise<void> {
  await apiFetch(`/api/workspaces/${workspaceId}/members/${memberId}`, { method: 'DELETE' })
}

export function fetchDocumentShares(docId: string): Promise<DocumentShare[]> {
  return apiFetch<DocumentShare[]>(`/api/documents/${docId}/shares`)
}

export function upsertDocumentShare(
  docId: string,
  payload: CreateDocumentShareInput,
): Promise<DocumentShare> {
  return apiFetch<DocumentShare>(`/api/documents/${docId}/shares`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function revokeDocumentShare(docId: string, shareId: string): Promise<void> {
  await apiFetch(`/api/documents/${docId}/shares/${shareId}`, { method: 'DELETE' })
}

export function fetchShareLinks(docId: string): Promise<ShareLink[]> {
  return apiFetch<ShareLink[]>(`/api/documents/${docId}/share-links`)
}

export function createShareLink(docId: string, payload: CreateShareLinkInput): Promise<ShareLink> {
  return apiFetch<ShareLink>(`/api/documents/${docId}/share-links`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export async function revokeShareLink(docId: string, linkId: string): Promise<void> {
  await apiFetch(`/api/documents/${docId}/share-links/${linkId}`, { method: 'DELETE' })
}

/** Exchange a link token for viewer access; resolves to the document to open. */
export function redeemShareLink(token: string): Promise<{ documentId: string }> {
  return apiFetch<{ documentId: string }>('/api/share-links/redeem', {
    method: 'POST',
    body: JSON.stringify({ token }),
  })
}

/** The URL to hand out. The token sits in the fragment, so it never reaches a server log. */
export function shareLinkUrl(token: string, origin = window.location.origin): string {
  return `${origin}/share-link#${encodeURIComponent(token)}`
}

export function updateDocumentAccess(
  docId: string,
  payload: UpdateDocumentAccessInput,
): Promise<Document> {
  return apiFetch<Document>(`/api/documents/${docId}`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function transferDocumentOwner(
  docId: string,
  payload: TransferOwnershipInput,
): Promise<Document> {
  return apiFetch<Document>(`/api/documents/${docId}/owner`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function transferWorkspaceOwner(
  workspaceId: string,
  payload: TransferOwnershipInput,
): Promise<Workspace> {
  return apiFetch<Workspace>(`/api/workspaces/${workspaceId}/owner`, {
    method: 'PATCH',
    body: JSON.stringify(payload),
  })
}

export function fetchGroups(): Promise<Group[]> {
  return apiFetch<Group[]>('/api/org/groups')
}

export function createGroup(name: string): Promise<Group> {
  return apiFetch<Group>('/api/org/groups', {
    method: 'POST',
    body: JSON.stringify({ name }),
  })
}

export function renameGroup(groupId: string, name: string): Promise<Group> {
  return apiFetch<Group>(`/api/org/groups/${groupId}`, {
    method: 'PATCH',
    body: JSON.stringify({ name }),
  })
}

export async function deleteGroup(groupId: string): Promise<void> {
  await apiFetch(`/api/org/groups/${groupId}`, { method: 'DELETE' })
}

export function fetchGroupMembers(groupId: string): Promise<GroupMember[]> {
  return apiFetch<GroupMember[]>(`/api/org/groups/${groupId}/members`)
}

export function addGroupMember(groupId: string, userId: string): Promise<GroupMember> {
  return apiFetch<GroupMember>(`/api/org/groups/${groupId}/members`, {
    method: 'POST',
    body: JSON.stringify({ userId }),
  })
}

export async function removeGroupMember(groupId: string, userId: string): Promise<void> {
  await apiFetch(`/api/org/groups/${groupId}/members/${encodeURIComponent(userId)}`, {
    method: 'DELETE',
  })
}
