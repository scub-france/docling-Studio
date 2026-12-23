// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import type { Document } from '@/shared/types'
import { appLocale } from '@/shared/appConfig'
import { useCollaborationStore } from '../store'
import type { Workspace } from '../types'
import MoveToWorkspaceModal from './MoveToWorkspaceModal.vue'

vi.mock('../api', () => ({
  fetchWorkspaces: vi.fn(),
  updateDocumentAccess: vi.fn(),
}))

import * as api from '../api'

function makeDoc(overrides: Partial<Document> = {}): Document {
  return {
    id: 'doc-1',
    filename: 'contract.pdf',
    contentType: 'application/pdf',
    fileSize: 2048,
    pageCount: 5,
    createdAt: '2026-12-01T10:00:00Z',
    lifecycleState: 'Parsed',
    lifecycleStateAt: null,
    workspaceId: null,
    canManageAccess: true,
    ...overrides,
  }
}

function makeWorkspace(id: string, name: string, extra: Partial<Workspace> = {}): Workspace {
  return {
    id,
    name,
    slug: name.toLowerCase(),
    description: null,
    visibility: 'org',
    createdByUserId: 'system',
    createdAt: '2026-12-01T10:00:00Z',
    documentCount: 0,
    memberRole: 'admin',
    canWrite: true,
    canManage: true,
    ...extra,
  }
}

const q = (selector: string) => document.body.querySelector(selector) as HTMLElement | null

function select(value: string): void {
  const el = q('[data-e2e="move-workspace-select"]') as HTMLSelectElement
  el.value = value
  el.dispatchEvent(new Event('change'))
}

describe('MoveToWorkspaceModal', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    appLocale.value = 'en'
    const collab = useCollaborationStore()
    collab.workspaces = [makeWorkspace('ws-fin', 'Finance'), makeWorkspace('ws-legal', 'Legal')]
    collab.workspacesLoaded = true
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('lists "No workspace" and every workspace, preselecting the current one', async () => {
    const wrapper = mount(MoveToWorkspaceModal, {
      props: { docs: [makeDoc({ workspaceId: 'ws-legal' })] },
      attachTo: document.body,
    })
    await flushPromises()

    const options = [...document.body.querySelectorAll('[data-e2e="move-workspace-select"] option')]
    expect(options.map((o) => o.textContent?.trim())).toEqual(['No workspace', 'Finance', 'Legal'])
    expect((q('[data-e2e="move-workspace-select"]') as HTMLSelectElement).value).toBe('ws-legal')
    // Nothing to do until another target is picked.
    expect((q('[data-e2e="move-workspace-submit"]') as HTMLButtonElement).disabled).toBe(true)
    expect(api.fetchWorkspaces).not.toHaveBeenCalled()
    wrapper.unmount()
  })

  it('moves a document into a workspace and emits the updated document', async () => {
    const moved = makeDoc({ workspaceId: 'ws-fin' })
    vi.mocked(api.updateDocumentAccess).mockResolvedValueOnce(moved)
    const wrapper = mount(MoveToWorkspaceModal, {
      props: { docs: [makeDoc()] },
      attachTo: document.body,
    })
    await flushPromises()

    select('ws-fin')
    await flushPromises()
    q('[data-e2e="move-workspace-submit"]')?.click()
    await flushPromises()

    expect(api.updateDocumentAccess).toHaveBeenCalledWith('doc-1', { workspaceId: 'ws-fin' })
    expect(wrapper.emitted('moved')?.[0][0]).toEqual([moved])
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('takes a document out of its workspace with "No workspace"', async () => {
    vi.mocked(api.updateDocumentAccess).mockResolvedValueOnce(makeDoc({ workspaceId: null }))
    const wrapper = mount(MoveToWorkspaceModal, {
      props: { docs: [makeDoc({ workspaceId: 'ws-fin' })] },
      attachTo: document.body,
    })
    await flushPromises()

    select('')
    await flushPromises()
    q('[data-e2e="move-workspace-submit"]')?.click()
    await flushPromises()

    expect(api.updateDocumentAccess).toHaveBeenCalledWith('doc-1', { workspaceId: null })
    wrapper.unmount()
  })

  it('moves several documents, skipping those already there, and reports a failure by name', async () => {
    vi.mocked(api.updateDocumentAccess)
      .mockResolvedValueOnce(makeDoc({ id: 'a', workspaceId: 'ws-legal' }))
      .mockRejectedValueOnce(new Error('boom'))
    const docs = [
      makeDoc({ id: 'a', filename: 'a.pdf' }),
      makeDoc({ id: 'b', filename: 'b.pdf', workspaceId: 'ws-legal' }),
      makeDoc({ id: 'c', filename: 'c.pdf', workspaceId: 'ws-fin' }),
    ]
    const wrapper = mount(MoveToWorkspaceModal, { props: { docs }, attachTo: document.body })
    await flushPromises()
    expect(q('.collab-modal-subtitle')?.textContent).toContain('3 documents')

    select('ws-legal')
    await flushPromises()
    q('[data-e2e="move-workspace-submit"]')?.click()
    await flushPromises()

    expect(api.updateDocumentAccess).toHaveBeenCalledTimes(2)
    expect(api.updateDocumentAccess).not.toHaveBeenCalledWith('b', expect.anything())
    expect(wrapper.emitted('moved')?.[0][0]).toHaveLength(1)
    expect(q('[data-e2e="move-workspace-error"]')?.textContent).toContain('c.pdf')
    expect(wrapper.emitted('close')).toBeUndefined()
    wrapper.unmount()
  })

  it('speaks French', async () => {
    appLocale.value = 'fr'
    const wrapper = mount(MoveToWorkspaceModal, {
      props: { docs: [makeDoc()] },
      attachTo: document.body,
    })
    await flushPromises()
    expect(q('.collab-modal-title')?.textContent).toBe('Déplacer vers un espace de travail')
    expect(q('[data-e2e="move-workspace-select"] option')?.textContent?.trim()).toBe('Aucun espace')
    wrapper.unmount()
  })
})
