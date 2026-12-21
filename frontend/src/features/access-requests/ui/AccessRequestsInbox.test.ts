// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { appLocale } from '@/shared/appConfig'
import type { AccessRequest } from '../types'
import AccessRequestsInbox from './AccessRequestsInbox.vue'

vi.mock('../api', () => ({
  fetchDocumentAccessStatus: vi.fn(),
  createAccessRequest: vi.fn(),
  fetchMyAccessRequests: vi.fn(),
  fetchAccessRequestInbox: vi.fn(),
  approveAccessRequest: vi.fn(),
  denyAccessRequest: vi.fn(),
}))

vi.mock('vue-router', () => ({
  RouterLink: {
    props: ['to'],
    template: '<a :data-to="JSON.stringify(to)"><slot /></a>',
  },
}))

import * as api from '../api'

function req(overrides: Partial<AccessRequest> = {}): AccessRequest {
  return {
    id: 'req-1',
    documentId: 'doc-1',
    documentFilename: 'secret-plan.pdf',
    requesterUserId: 'usr_bob',
    requesterEmail: 'bob@alpha.example',
    requesterDisplayName: 'Bob Viewer',
    message: 'Need it for the audit',
    status: 'pending',
    grantedRole: null,
    grantedExpiresAt: null,
    decidedAt: null,
    createdAt: '2026-12-21T10:00:00Z',
    ...overrides,
  }
}

describe('AccessRequestsInbox', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    appLocale.value = 'en'
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('shows a count badge and lists pending requests with approve/deny', async () => {
    vi.mocked(api.fetchAccessRequestInbox).mockResolvedValue([req(), req({ id: 'req-2' })])
    vi.mocked(api.fetchMyAccessRequests).mockResolvedValue([])
    vi.mocked(api.approveAccessRequest).mockResolvedValue(
      req({ status: 'approved', grantedRole: 'editor' }),
    )

    const wrapper = mount(AccessRequestsInbox, { attachTo: document.body })
    await flushPromises()
    expect(wrapper.get('[data-e2e="access-requests-badge"]').text()).toBe('2')

    await wrapper.get('[data-e2e="access-requests-toggle"]').trigger('click')
    await flushPromises()
    const items = wrapper.findAll('[data-e2e="access-request-item"]')
    expect(items).toHaveLength(2)
    expect(items[0]!.text()).toContain('Bob Viewer')
    expect(items[0]!.text()).toContain('secret-plan.pdf')
    expect(items[0]!.text()).toContain('Need it for the audit')

    await items[0]!.get('[data-e2e="access-request-role"]').setValue('editor')
    await items[0]!.get('[data-e2e="access-request-approve"]').trigger('click')
    await flushPromises()
    expect(api.approveAccessRequest).toHaveBeenCalledWith('req-1', 'editor', null)
    expect(wrapper.findAll('[data-e2e="access-request-item"]')).toHaveLength(1)
    expect(wrapper.get('[data-e2e="access-requests-badge"]').text()).toBe('1')
    wrapper.unmount()
  })

  it('sends the end of the picked day as the share expiry', async () => {
    vi.mocked(api.fetchAccessRequestInbox).mockResolvedValue([req()])
    vi.mocked(api.fetchMyAccessRequests).mockResolvedValue([])
    vi.mocked(api.approveAccessRequest).mockResolvedValue(
      req({ status: 'approved', grantedRole: 'viewer' }),
    )

    const wrapper = mount(AccessRequestsInbox, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('[data-e2e="access-requests-toggle"]').trigger('click')
    await flushPromises()
    const picker = wrapper.get('[data-e2e="access-request-expiry"]')
    expect(picker.attributes('type')).toBe('date')
    expect(picker.attributes('min')).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    await picker.setValue('2099-01-31')
    await wrapper.get('[data-e2e="access-request-approve"]').trigger('click')
    await flushPromises()

    expect(api.approveAccessRequest).toHaveBeenCalledWith(
      'req-1',
      'viewer',
      new Date('2099-01-31T23:59:59.999').toISOString(),
    )
    wrapper.unmount()
  })

  it('denies without creating a share and hides the badge when the inbox is empty', async () => {
    vi.mocked(api.fetchAccessRequestInbox).mockResolvedValue([req()])
    vi.mocked(api.fetchMyAccessRequests).mockResolvedValue([])
    vi.mocked(api.denyAccessRequest).mockResolvedValue(req({ status: 'denied' }))

    const wrapper = mount(AccessRequestsInbox, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('[data-e2e="access-requests-toggle"]').trigger('click')
    await flushPromises()
    await wrapper.get('[data-e2e="access-request-deny"]').trigger('click')
    await flushPromises()

    expect(api.denyAccessRequest).toHaveBeenCalledWith('req-1')
    expect(api.approveAccessRequest).not.toHaveBeenCalled()
    expect(wrapper.find('[data-e2e="access-requests-badge"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="access-requests-empty"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it("shows the requester's own requests with a status line", async () => {
    vi.mocked(api.fetchAccessRequestInbox).mockResolvedValue([])
    vi.mocked(api.fetchMyAccessRequests).mockResolvedValue([
      req({ id: 'm1', documentFilename: null, status: 'pending' }),
      req({
        id: 'm2',
        status: 'approved',
        grantedRole: 'viewer',
        grantedExpiresAt: '2099-01-31T22:59:59.999Z',
      }),
    ])
    appLocale.value = 'fr'

    const wrapper = mount(AccessRequestsInbox, { attachTo: document.body })
    await flushPromises()
    await wrapper.get('[data-e2e="access-requests-toggle"]').trigger('click')
    await flushPromises()

    const mine = wrapper.findAll('[data-e2e="access-request-mine"]')
    expect(mine.map((m) => m.text())).toEqual([
      expect.stringContaining('En attente'),
      expect.stringContaining('Approuvée'),
    ])
    expect(mine[1]!.text()).toContain('secret-plan.pdf')
    expect(mine[1]!.find('[data-e2e="access-request-mine-expiry"]').text()).toContain('Expire le')
    expect(mine[0]!.find('[data-e2e="access-request-mine-expiry"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
