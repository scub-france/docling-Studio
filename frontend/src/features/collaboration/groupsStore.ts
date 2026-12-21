import { defineStore } from 'pinia'
import { ref } from 'vue'

import * as api from './api'
import type { Group, GroupMember } from './types'

function byName(a: Group, b: Group): number {
  return a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
}

/** Org-level groups (teams): listing for every member, management for org admins. */
export const useGroupsStore = defineStore('collaboration-groups', () => {
  const groups = ref<Group[]>([])
  const loaded = ref(false)
  const loading = ref(false)
  const members = ref<Record<string, GroupMember[]>>({})
  const error = ref<string | null>(null)

  function setCount(groupId: string, count: number): void {
    groups.value = groups.value.map((g) => (g.id === groupId ? { ...g, memberCount: count } : g))
  }

  async function load(): Promise<Group[]> {
    loading.value = true
    error.value = null
    try {
      const list = await api.fetchGroups()
      groups.value = Array.isArray(list) ? [...list].sort(byName) : []
      loaded.value = true
      return groups.value
    } catch (e) {
      error.value = (e as Error).message || 'Failed to load groups'
      groups.value = []
      return []
    } finally {
      loading.value = false
    }
  }

  async function create(name: string): Promise<Group> {
    error.value = null
    try {
      const group = await api.createGroup(name.trim())
      groups.value = [...groups.value, group].sort(byName)
      return group
    } catch (e) {
      error.value = (e as Error).message || 'Failed to create group'
      throw e
    }
  }

  async function rename(groupId: string, name: string): Promise<Group> {
    error.value = null
    try {
      const group = await api.renameGroup(groupId, name.trim())
      groups.value = groups.value.map((g) => (g.id === groupId ? group : g)).sort(byName)
      return group
    } catch (e) {
      error.value = (e as Error).message || 'Failed to rename group'
      throw e
    }
  }

  async function remove(groupId: string): Promise<void> {
    error.value = null
    try {
      await api.deleteGroup(groupId)
      groups.value = groups.value.filter((g) => g.id !== groupId)
      const next = { ...members.value }
      delete next[groupId]
      members.value = next
    } catch (e) {
      error.value = (e as Error).message || 'Failed to delete group'
      throw e
    }
  }

  async function loadMembers(groupId: string): Promise<GroupMember[]> {
    error.value = null
    try {
      const list = await api.fetchGroupMembers(groupId)
      members.value = { ...members.value, [groupId]: list }
      return list
    } catch (e) {
      error.value = (e as Error).message || 'Failed to load group members'
      throw e
    }
  }

  async function addMember(groupId: string, userId: string): Promise<GroupMember> {
    error.value = null
    try {
      const member = await api.addGroupMember(groupId, userId)
      const existing = (members.value[groupId] ?? []).filter((m) => m.userId !== member.userId)
      const next = [...existing, member]
      members.value = { ...members.value, [groupId]: next }
      setCount(groupId, next.length)
      return member
    } catch (e) {
      error.value = (e as Error).message || 'Failed to add group member'
      throw e
    }
  }

  async function removeMember(groupId: string, userId: string): Promise<void> {
    error.value = null
    try {
      await api.removeGroupMember(groupId, userId)
      const next = (members.value[groupId] ?? []).filter((m) => m.userId !== userId)
      members.value = { ...members.value, [groupId]: next }
      setCount(groupId, next.length)
    } catch (e) {
      error.value = (e as Error).message || 'Failed to remove group member'
      throw e
    }
  }

  function reset(): void {
    groups.value = []
    loaded.value = false
    loading.value = false
    members.value = {}
    error.value = null
  }

  return {
    groups,
    loaded,
    loading,
    members,
    error,
    load,
    create,
    rename,
    remove,
    loadMembers,
    addMember,
    removeMember,
    reset,
  }
})
