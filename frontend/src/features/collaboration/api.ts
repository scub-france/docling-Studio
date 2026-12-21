import { apiFetch } from '@/shared/api/http'
import type { Document } from '@/shared/types'
import type {
  AddWorkspaceMemberInput,
  CreateDocumentShareInput,
  CreateWorkspaceInput,
  DocumentShare,
  OrgMember,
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
