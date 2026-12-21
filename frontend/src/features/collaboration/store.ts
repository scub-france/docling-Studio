import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import type { Document } from '@/shared/types'
import * as api from './api'
import type {
  AddWorkspaceMemberInput,
  CreateDocumentShareInput,
  CreateWorkspaceInput,
  DocumentShare,
  OrgMember,
  UpdateDocumentAccessInput,
  UpdateWorkspaceInput,
  Workspace,
  WorkspaceFilter,
  WorkspaceMember,
} from './types'

export const useCollaborationStore = defineStore('collaboration', () => {
  const workspaces = ref<Workspace[]>([])
  const workspacesLoaded = ref(false)
  const loadingWorkspaces = ref(false)
  const activeWorkspaceFilter = ref<WorkspaceFilter>('all')

  const workspaceMembers = ref<Record<string, WorkspaceMember[]>>({})
  const documentShares = ref<Record<string, DocumentShare[]>>({})
  const orgMembers = ref<OrgMember[]>([])
  const searchingOrgMembers = ref(false)
  const error = ref<string | null>(null)

  const workspaceById = computed(() => new Map(workspaces.value.map((ws) => [ws.id, ws])))

  const activeWorkspace = computed<Workspace | null>(() => {
    const filter = activeWorkspaceFilter.value
    if (filter === 'all' || filter === 'unassigned') return null
    return workspaceById.value.get(filter) ?? null
  })

  const writableWorkspaces = computed(() => workspaces.value.filter((ws) => ws.canWrite))

  function setActiveWorkspaceFilter(filter: WorkspaceFilter): void {
    activeWorkspaceFilter.value = filter
  }

  /**
   * Load visible workspaces for the current principal.
   * Gracefully degrades to `[]` if the endpoint is unavailable so screens and
   * existing tests that do not mock `/api/workspaces` keep working cleanly.
   */
  async function loadWorkspaces(): Promise<Workspace[]> {
    loadingWorkspaces.value = true
    try {
      const list = await api.fetchWorkspaces()
      workspaces.value = Array.isArray(list) ? list : []
      workspacesLoaded.value = true
      if (
        activeWorkspaceFilter.value !== 'all' &&
        activeWorkspaceFilter.value !== 'unassigned' &&
        !workspaces.value.some((ws) => ws.id === activeWorkspaceFilter.value)
      ) {
        activeWorkspaceFilter.value = 'all'
      }
      return workspaces.value
    } catch {
      workspaces.value = []
      workspacesLoaded.value = true
      return []
    } finally {
      loadingWorkspaces.value = false
    }
  }

  async function createWorkspace(payload: CreateWorkspaceInput): Promise<Workspace> {
    error.value = null
    try {
      const created = await api.createWorkspace(payload)
      workspaces.value = [...workspaces.value.filter((ws) => ws.id !== created.id), created]
      return created
    } catch (e) {
      error.value = (e as Error).message || 'Failed to create workspace'
      throw e
    }
  }

  async function updateWorkspace(id: string, payload: UpdateWorkspaceInput): Promise<Workspace> {
    error.value = null
    try {
      const updated = await api.updateWorkspace(id, payload)
      const index = workspaces.value.findIndex((ws) => ws.id === id)
      if (index >= 0) {
        const next = [...workspaces.value]
        next[index] = updated
        workspaces.value = next
      } else {
        workspaces.value = [...workspaces.value, updated]
      }
      return updated
    } catch (e) {
      error.value = (e as Error).message || 'Failed to update workspace'
      throw e
    }
  }

  async function deleteWorkspace(id: string): Promise<void> {
    error.value = null
    try {
      await api.deleteWorkspace(id)
      workspaces.value = workspaces.value.filter((ws) => ws.id !== id)
      const nextMembers = { ...workspaceMembers.value }
      delete nextMembers[id]
      workspaceMembers.value = nextMembers
      if (activeWorkspaceFilter.value === id) {
        activeWorkspaceFilter.value = 'all'
      }
    } catch (e) {
      error.value = (e as Error).message || 'Failed to delete workspace'
      throw e
    }
  }

  async function loadWorkspaceMembers(workspaceId: string): Promise<WorkspaceMember[]> {
    error.value = null
    try {
      const members = await api.fetchWorkspaceMembers(workspaceId)
      workspaceMembers.value = { ...workspaceMembers.value, [workspaceId]: members }
      return members
    } catch (e) {
      error.value = (e as Error).message || 'Failed to load workspace members'
      throw e
    }
  }

  async function addWorkspaceMember(
    workspaceId: string,
    payload: AddWorkspaceMemberInput,
  ): Promise<WorkspaceMember> {
    error.value = null
    try {
      const member = await api.addWorkspaceMember(workspaceId, payload)
      const existing = workspaceMembers.value[workspaceId] ?? []
      const idx = existing.findIndex((m) => m.id === member.id)
      const next =
        idx >= 0 ? existing.map((m, i) => (i === idx ? member : m)) : [...existing, member]
      workspaceMembers.value = { ...workspaceMembers.value, [workspaceId]: next }
      return member
    } catch (e) {
      error.value = (e as Error).message || 'Failed to add workspace member'
      throw e
    }
  }

  async function removeWorkspaceMember(workspaceId: string, memberId: string): Promise<void> {
    error.value = null
    try {
      await api.removeWorkspaceMember(workspaceId, memberId)
      const existing = workspaceMembers.value[workspaceId] ?? []
      workspaceMembers.value = {
        ...workspaceMembers.value,
        [workspaceId]: existing.filter((m) => m.id !== memberId),
      }
    } catch (e) {
      error.value = (e as Error).message || 'Failed to remove workspace member'
      throw e
    }
  }

  async function loadDocumentShares(docId: string): Promise<DocumentShare[]> {
    error.value = null
    try {
      const shares = await api.fetchDocumentShares(docId)
      documentShares.value = { ...documentShares.value, [docId]: shares }
      return shares
    } catch (e) {
      error.value = (e as Error).message || 'Failed to load document shares'
      throw e
    }
  }

  async function upsertDocumentShare(
    docId: string,
    payload: CreateDocumentShareInput,
  ): Promise<DocumentShare> {
    error.value = null
    try {
      const share = await api.upsertDocumentShare(docId, payload)
      const existing = documentShares.value[docId] ?? []
      const idx = existing.findIndex((s) => s.id === share.id)
      const next = idx >= 0 ? existing.map((s, i) => (i === idx ? share : s)) : [...existing, share]
      documentShares.value = { ...documentShares.value, [docId]: next }
      return share
    } catch (e) {
      error.value = (e as Error).message || 'Failed to update document share'
      throw e
    }
  }

  async function revokeDocumentShare(docId: string, shareId: string): Promise<void> {
    error.value = null
    try {
      await api.revokeDocumentShare(docId, shareId)
      const existing = documentShares.value[docId] ?? []
      documentShares.value = {
        ...documentShares.value,
        [docId]: existing.filter((s) => s.id !== shareId),
      }
    } catch (e) {
      error.value = (e as Error).message || 'Failed to revoke document share'
      throw e
    }
  }

  async function updateDocumentAccess(
    docId: string,
    payload: UpdateDocumentAccessInput,
  ): Promise<Document> {
    error.value = null
    try {
      return await api.updateDocumentAccess(docId, payload)
    } catch (e) {
      error.value = (e as Error).message || 'Failed to update document access'
      throw e
    }
  }

  async function transferDocumentOwner(docId: string, ownerUserId: string): Promise<Document> {
    error.value = null
    try {
      return await api.transferDocumentOwner(docId, { ownerUserId })
    } catch (e) {
      error.value = (e as Error).message || 'Failed to transfer document ownership'
      throw e
    }
  }

  async function transferWorkspaceOwner(
    workspaceId: string,
    ownerUserId: string,
  ): Promise<Workspace> {
    error.value = null
    try {
      const updated = await api.transferWorkspaceOwner(workspaceId, { ownerUserId })
      const index = workspaces.value.findIndex((ws) => ws.id === workspaceId)
      if (index >= 0) {
        const next = [...workspaces.value]
        next[index] = updated
        workspaces.value = next
      } else {
        workspaces.value = [...workspaces.value, updated]
      }
      return updated
    } catch (e) {
      error.value = (e as Error).message || 'Failed to transfer workspace ownership'
      throw e
    }
  }

  async function searchOrgMembers(q?: string): Promise<OrgMember[]> {
    searchingOrgMembers.value = true
    try {
      const list = await api.searchOrgMembers(q)
      orgMembers.value = Array.isArray(list) ? list : []
      return orgMembers.value
    } catch {
      orgMembers.value = []
      return []
    } finally {
      searchingOrgMembers.value = false
    }
  }

  function reset(): void {
    workspaces.value = []
    workspacesLoaded.value = false
    loadingWorkspaces.value = false
    activeWorkspaceFilter.value = 'all'
    workspaceMembers.value = {}
    documentShares.value = {}
    orgMembers.value = []
    searchingOrgMembers.value = false
    error.value = null
  }

  return {
    workspaces,
    workspacesLoaded,
    loadingWorkspaces,
    activeWorkspaceFilter,
    workspaceMembers,
    documentShares,
    orgMembers,
    searchingOrgMembers,
    error,
    workspaceById,
    activeWorkspace,
    writableWorkspaces,
    setActiveWorkspaceFilter,
    loadWorkspaces,
    createWorkspace,
    updateWorkspace,
    deleteWorkspace,
    loadWorkspaceMembers,
    addWorkspaceMember,
    removeWorkspaceMember,
    loadDocumentShares,
    upsertDocumentShare,
    revokeDocumentShare,
    updateDocumentAccess,
    transferDocumentOwner,
    transferWorkspaceOwner,
    searchOrgMembers,
    reset,
  }
})
