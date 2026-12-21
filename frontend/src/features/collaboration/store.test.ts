import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import type { Document } from '@/shared/types'
import { useCollaborationStore } from './store'
import type { DocumentShare, OrgMember, Workspace, WorkspaceMember } from './types'

vi.mock('./api', () => ({
  fetchWorkspaces: vi.fn(),
  createWorkspace: vi.fn(),
  updateWorkspace: vi.fn(),
  deleteWorkspace: vi.fn(),
  fetchWorkspaceMembers: vi.fn(),
  addWorkspaceMember: vi.fn(),
  removeWorkspaceMember: vi.fn(),
  fetchDocumentShares: vi.fn(),
  upsertDocumentShare: vi.fn(),
  revokeDocumentShare: vi.fn(),
  updateDocumentAccess: vi.fn(),
  transferDocumentOwner: vi.fn(),
  transferWorkspaceOwner: vi.fn(),
  searchOrgMembers: vi.fn(),
}))

import * as api from './api'

function workspace(id: string, overrides: Partial<Workspace> = {}): Workspace {
  return {
    id,
    name: `Workspace ${id}`,
    slug: `workspace-${id}`,
    description: null,
    visibility: 'org',
    createdByUserId: 'usr_owner',
    createdAt: '2026-12-01T10:00:00Z',
    documentCount: 2,
    memberRole: 'admin',
    canWrite: true,
    canManage: true,
    ...overrides,
  }
}

function member(
  id: string,
  workspaceId: string,
  overrides: Partial<WorkspaceMember> = {},
): WorkspaceMember {
  return {
    id,
    workspaceId,
    userId: `usr_${id}`,
    email: `${id}@example.com`,
    displayName: `User ${id}`,
    role: 'editor',
    addedByUserId: 'usr_owner',
    createdAt: '2026-12-01T10:00:00Z',
    ...overrides,
  }
}

function share(
  id: string,
  documentId: string,
  overrides: Partial<DocumentShare> = {},
): DocumentShare {
  return {
    id,
    documentId,
    userId: `usr_${id}`,
    email: `${id}@example.com`,
    displayName: `User ${id}`,
    role: 'viewer',
    grantedByUserId: 'usr_owner',
    createdAt: '2026-12-01T10:00:00Z',
    ...overrides,
  }
}

describe('useCollaborationStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('loads workspaces and defaults gracefully to [] on failure', async () => {
    const store = useCollaborationStore()
    vi.mocked(api.fetchWorkspaces).mockResolvedValueOnce([workspace('ws-1')])

    const list = await store.loadWorkspaces()
    expect(list).toHaveLength(1)
    expect(store.workspaces[0].id).toBe('ws-1')
    expect(store.workspacesLoaded).toBe(true)

    vi.mocked(api.fetchWorkspaces).mockRejectedValueOnce(new Error('offline'))
    const fallback = await store.loadWorkspaces()
    expect(fallback).toEqual([])
    expect(store.workspaces).toEqual([])
    expect(store.loadingWorkspaces).toBe(false)
  })

  it('creates, updates, and deletes workspaces while keeping activeFilter valid', async () => {
    const store = useCollaborationStore()
    const created = workspace('ws-1', { name: 'Legal' })
    vi.mocked(api.createWorkspace).mockResolvedValue(created)

    await store.createWorkspace({ name: 'Legal', visibility: 'org' })
    expect(store.workspaces).toEqual([created])

    store.setActiveWorkspaceFilter('ws-1')
    expect(store.activeWorkspace?.id).toBe('ws-1')

    const updated = workspace('ws-1', { name: 'Legal & Risk', visibility: 'restricted' })
    vi.mocked(api.updateWorkspace).mockResolvedValue(updated)
    await store.updateWorkspace('ws-1', { name: 'Legal & Risk', visibility: 'restricted' })
    expect(store.workspaces[0].name).toBe('Legal & Risk')
    expect(store.workspaces[0].visibility).toBe('restricted')

    vi.mocked(api.deleteWorkspace).mockResolvedValue(undefined)
    await store.deleteWorkspace('ws-1')
    expect(store.workspaces).toEqual([])
    expect(store.activeWorkspaceFilter).toBe('all')
    expect(store.activeWorkspace).toBeNull()
  })

  it('loads, adds/upserts, and removes workspace members', async () => {
    const store = useCollaborationStore()
    const m1 = member('m1', 'ws-1', { role: 'viewer' })
    vi.mocked(api.fetchWorkspaceMembers).mockResolvedValue([m1])

    await store.loadWorkspaceMembers('ws-1')
    expect(store.workspaceMembers['ws-1']).toEqual([m1])

    const m2 = member('m2', 'ws-1', { role: 'editor' })
    vi.mocked(api.addWorkspaceMember).mockResolvedValueOnce(m2)
    await store.addWorkspaceMember('ws-1', { userId: 'usr_m2', role: 'editor' })
    expect(store.workspaceMembers['ws-1']).toHaveLength(2)

    const m2Promoted = member('m2', 'ws-1', { role: 'admin' })
    vi.mocked(api.addWorkspaceMember).mockResolvedValueOnce(m2Promoted)
    await store.addWorkspaceMember('ws-1', { userId: 'usr_m2', role: 'admin' })
    expect(store.workspaceMembers['ws-1']).toHaveLength(2)
    expect(store.workspaceMembers['ws-1'][1].role).toBe('admin')

    vi.mocked(api.removeWorkspaceMember).mockResolvedValue(undefined)
    await store.removeWorkspaceMember('ws-1', 'm1')
    expect(store.workspaceMembers['ws-1'].map((m) => m.id)).toEqual(['m2'])
  })

  it('loads, upserts, and revokes document shares', async () => {
    const store = useCollaborationStore()
    const s1 = share('s1', 'doc-1', { role: 'viewer' })
    vi.mocked(api.fetchDocumentShares).mockResolvedValue([s1])

    await store.loadDocumentShares('doc-1')
    expect(store.documentShares['doc-1']).toEqual([s1])

    const s1Editor = share('s1', 'doc-1', { role: 'editor' })
    vi.mocked(api.upsertDocumentShare).mockResolvedValueOnce(s1Editor)
    await store.upsertDocumentShare('doc-1', { userId: 'usr_s1', role: 'editor' })
    expect(store.documentShares['doc-1']).toHaveLength(1)
    expect(store.documentShares['doc-1'][0].role).toBe('editor')

    const s2 = share('s2', 'doc-1', { userId: null, email: 'guest@example.com', role: 'viewer' })
    vi.mocked(api.upsertDocumentShare).mockResolvedValueOnce(s2)
    await store.upsertDocumentShare('doc-1', { email: 'guest@example.com', role: 'viewer' })
    expect(store.documentShares['doc-1']).toHaveLength(2)

    vi.mocked(api.revokeDocumentShare).mockResolvedValue(undefined)
    await store.revokeDocumentShare('doc-1', 's1')
    expect(store.documentShares['doc-1'].map((s) => s.id)).toEqual(['s2'])
  })

  it('searches org members and updates document visibility/workspace', async () => {
    const store = useCollaborationStore()
    const members: OrgMember[] = [
      {
        userId: 'usr_bob',
        email: 'bob@example.com',
        displayName: 'Bob Builder',
        roles: ['editor'],
        lastSeenAt: '2026-12-01T10:00:00Z',
      },
    ]
    vi.mocked(api.searchOrgMembers).mockResolvedValueOnce(members)

    const found = await store.searchOrgMembers('bob')
    expect(api.searchOrgMembers).toHaveBeenCalledWith('bob')
    expect(found).toEqual(members)
    expect(store.orgMembers).toEqual(members)

    const patchedDoc: Document = {
      id: 'doc-1',
      filename: 'secret.pdf',
      contentType: 'application/pdf',
      fileSize: 1000,
      pageCount: 2,
      createdAt: '2026-12-01T10:00:00Z',
      lifecycleState: 'Uploaded',
      lifecycleStateAt: null,
      visibility: 'private',
      workspaceId: 'ws-2',
    }
    vi.mocked(api.updateDocumentAccess).mockResolvedValue(patchedDoc)

    const result = await store.updateDocumentAccess('doc-1', {
      visibility: 'private',
      workspaceId: 'ws-2',
    })
    expect(api.updateDocumentAccess).toHaveBeenCalledWith('doc-1', {
      visibility: 'private',
      workspaceId: 'ws-2',
    })
    expect(result.visibility).toBe('private')
    expect(result.workspaceId).toBe('ws-2')
  })

  it('transfers document and workspace ownership and updates workspace list', async () => {
    const store = useCollaborationStore()
    store.workspaces = [workspace('ws-1', { createdByUserId: 'usr_alice' })]

    const transferredDoc: Document = {
      id: 'doc-1',
      filename: 'handover.pdf',
      contentType: 'application/pdf',
      fileSize: 512,
      pageCount: 1,
      createdAt: '2026-12-01T10:00:00Z',
      lifecycleState: 'Parsed',
      lifecycleStateAt: null,
      createdByUserId: 'usr_bob',
      canManageAccess: false,
    }
    vi.mocked(api.transferDocumentOwner).mockResolvedValueOnce(transferredDoc)

    const docResult = await store.transferDocumentOwner('doc-1', 'usr_bob')
    expect(api.transferDocumentOwner).toHaveBeenCalledWith('doc-1', { ownerUserId: 'usr_bob' })
    expect(docResult.createdByUserId).toBe('usr_bob')

    const transferredWs = workspace('ws-1', { createdByUserId: 'usr_bob', canManage: false })
    vi.mocked(api.transferWorkspaceOwner).mockResolvedValueOnce(transferredWs)

    const wsResult = await store.transferWorkspaceOwner('ws-1', 'usr_bob')
    expect(api.transferWorkspaceOwner).toHaveBeenCalledWith('ws-1', { ownerUserId: 'usr_bob' })
    expect(wsResult.createdByUserId).toBe('usr_bob')
    expect(store.workspaces[0].createdByUserId).toBe('usr_bob')
  })
})
