// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'

vi.mock('../api', () => ({
  fetchGroups: vi.fn(),
  createGroup: vi.fn(),
  renameGroup: vi.fn(),
  deleteGroup: vi.fn(),
  fetchGroupMembers: vi.fn(),
  addGroupMember: vi.fn(),
  removeGroupMember: vi.fn(),
  searchOrgMembers: vi.fn(),
}))

import * as api from '../api'
import GroupsSection from './GroupsSection.vue'

const legal = { id: 'g1', name: 'Legal', memberCount: 1, createdAt: '2026-12-01T10:00:00Z' }
const eve = {
  groupId: 'g1',
  userId: 'usr_eve',
  email: 'eve@acme.test',
  displayName: 'Eve Editor',
  createdAt: '2026-12-01T10:00:00Z',
}

describe('GroupsSection', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(api.fetchGroups).mockResolvedValue([legal])
    vi.mocked(api.fetchGroupMembers).mockResolvedValue([eve])
    vi.mocked(api.searchOrgMembers).mockResolvedValue([
      {
        userId: 'usr_eve',
        email: 'eve@acme.test',
        displayName: 'Eve Editor',
        roles: [],
        lastSeenAt: '2026-12-01T10:00:00Z',
      },
      {
        userId: 'usr_bob',
        email: 'bob@acme.test',
        displayName: 'Bob Viewer',
        roles: [],
        lastSeenAt: '2026-12-01T10:00:00Z',
      },
    ])
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('lists groups, creates one, and deletes after confirmation', async () => {
    vi.mocked(api.createGroup).mockResolvedValueOnce({
      id: 'g2',
      name: 'Ops',
      memberCount: 0,
      createdAt: '2026-12-01T11:00:00Z',
    })
    vi.mocked(api.deleteGroup).mockResolvedValueOnce(undefined)
    const wrapper = mount(GroupsSection, { attachTo: document.body })
    await flushPromises()

    expect(wrapper.findAll('[data-e2e="group-name"]').map((n) => n.text())).toEqual(['Legal'])

    await wrapper.find('[data-e2e="groups-create-input"]').setValue('Ops')
    await wrapper.find('[data-e2e="groups-create-form"]').trigger('submit')
    await flushPromises()
    expect(api.createGroup).toHaveBeenCalledWith('Ops')
    expect(wrapper.findAll('[data-e2e="group-name"]').map((n) => n.text())).toEqual([
      'Legal',
      'Ops',
    ])

    const legalRow = wrapper.find('[data-group-id="g1"]')
    await legalRow.find('[data-e2e="group-delete-btn"]').trigger('click')
    expect(api.deleteGroup).not.toHaveBeenCalled()
    await legalRow.find('[data-e2e="group-delete-confirm"]').trigger('click')
    await flushPromises()
    expect(api.deleteGroup).toHaveBeenCalledWith('g1')
    expect(wrapper.findAll('[data-e2e="group-name"]').map((n) => n.text())).toEqual(['Ops'])
    wrapper.unmount()
  })

  it('renames a group and shows API errors', async () => {
    vi.mocked(api.renameGroup).mockRejectedValueOnce(new Error('A group named Ops already exists'))
    const wrapper = mount(GroupsSection, { attachTo: document.body })
    await flushPromises()

    await wrapper.find('[data-e2e="group-rename-btn"]').trigger('click')
    await wrapper.find('[data-e2e="group-rename-input"]').setValue('Ops')
    await wrapper.find('[data-e2e="group-rename-save"]').trigger('click')
    await flushPromises()
    expect(api.renameGroup).toHaveBeenCalledWith('g1', 'Ops')
    expect(wrapper.find('[data-e2e="groups-error"]').text()).toContain('already exists')
    wrapper.unmount()
  })

  it('expands a group to add and remove members', async () => {
    vi.mocked(api.addGroupMember).mockResolvedValueOnce({ ...eve, userId: 'usr_bob' })
    vi.mocked(api.removeGroupMember).mockResolvedValueOnce(undefined)
    const wrapper = mount(GroupsSection, { attachTo: document.body })
    await flushPromises()

    await wrapper.find('[data-e2e="group-toggle"]').trigger('click')
    await flushPromises()
    expect(api.fetchGroupMembers).toHaveBeenCalledWith('g1')
    expect(wrapper.findAll('[data-e2e="group-member-row"]')).toHaveLength(1)

    await wrapper.find('[data-e2e="group-member-input"]').trigger('focus')
    await flushPromises()
    const options = wrapper.findAll('[data-e2e="group-member-option"]')
    // Eve is already a member: only Bob is offered.
    expect(options.map((o) => o.text())).toEqual(['Bob Viewer'])
    await options[0].trigger('click')
    await flushPromises()
    expect(api.addGroupMember).toHaveBeenCalledWith('g1', 'usr_bob')
    expect(wrapper.findAll('[data-e2e="group-member-row"]')).toHaveLength(2)

    await wrapper.find('[data-user-id="usr_eve"] [data-e2e="group-member-remove"]').trigger('click')
    await flushPromises()
    expect(api.removeGroupMember).toHaveBeenCalledWith('g1', 'usr_eve')
    expect(wrapper.findAll('[data-e2e="group-member-row"]')).toHaveLength(1)
    wrapper.unmount()
  })
})
