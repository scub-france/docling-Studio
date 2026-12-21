import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('./api', () => ({
  fetchGroups: vi.fn(),
  createGroup: vi.fn(),
  renameGroup: vi.fn(),
  deleteGroup: vi.fn(),
  fetchGroupMembers: vi.fn(),
  addGroupMember: vi.fn(),
  removeGroupMember: vi.fn(),
}))

import * as api from './api'
import { useGroupsStore } from './groupsStore'
import type { Group } from './types'

const group = (id: string, name: string, memberCount = 0): Group => ({
  id,
  name,
  memberCount,
  createdAt: '2026-12-01T10:00:00Z',
})

describe('useGroupsStore', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('loads groups sorted by name and records load errors', async () => {
    vi.mocked(api.fetchGroups).mockResolvedValueOnce([group('g2', 'ops'), group('g1', 'Legal')])
    const store = useGroupsStore()
    await store.load()
    expect(store.groups.map((g) => g.name)).toEqual(['Legal', 'ops'])
    expect(store.loaded).toBe(true)

    vi.mocked(api.fetchGroups).mockRejectedValueOnce(new Error('boom'))
    await store.load()
    expect(store.groups).toEqual([])
    expect(store.error).toBe('boom')
  })

  it('creates, renames, and deletes groups', async () => {
    const store = useGroupsStore()
    vi.mocked(api.createGroup).mockResolvedValueOnce(group('g1', 'Legal'))
    await store.create('  Legal ')
    expect(api.createGroup).toHaveBeenCalledWith('Legal')

    vi.mocked(api.renameGroup).mockResolvedValueOnce(group('g1', 'Legal Team'))
    await store.rename('g1', 'Legal Team')
    expect(store.groups[0].name).toBe('Legal Team')

    vi.mocked(api.deleteGroup).mockResolvedValueOnce(undefined)
    await store.remove('g1')
    expect(store.groups).toEqual([])

    vi.mocked(api.createGroup).mockRejectedValueOnce(new Error('exists'))
    await expect(store.create('Legal')).rejects.toThrow('exists')
    expect(store.error).toBe('exists')
  })

  it('adds and removes members and keeps the member count in sync', async () => {
    vi.mocked(api.fetchGroups).mockResolvedValueOnce([group('g1', 'Legal')])
    const store = useGroupsStore()
    await store.load()

    vi.mocked(api.addGroupMember).mockResolvedValueOnce({
      groupId: 'g1',
      userId: 'usr_eve',
      email: 'eve@acme.test',
      displayName: 'Eve',
      createdAt: '2026-12-01T10:00:00Z',
    })
    await store.addMember('g1', 'usr_eve')
    expect(store.members.g1.map((m) => m.userId)).toEqual(['usr_eve'])
    expect(store.groups[0].memberCount).toBe(1)

    vi.mocked(api.removeGroupMember).mockResolvedValueOnce(undefined)
    await store.removeMember('g1', 'usr_eve')
    expect(api.removeGroupMember).toHaveBeenCalledWith('g1', 'usr_eve')
    expect(store.members.g1).toEqual([])
    expect(store.groups[0].memberCount).toBe(0)
  })
})
