// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import type { ShareLink } from '../types'
import ShareLinkSection from './ShareLinkSection.vue'

vi.mock('../api', () => ({
  fetchShareLinks: vi.fn(),
  createShareLink: vi.fn(),
  revokeShareLink: vi.fn(),
  shareLinkUrl: vi.fn((token: string) => `http://app.test/share-link#${token}`),
}))

import * as api from '../api'

function makeLink(overrides: Partial<ShareLink> = {}): ShareLink {
  return {
    id: 'lnk-1',
    documentId: 'doc-1',
    role: 'viewer',
    createdByUserId: 'usr_alice',
    createdAt: '2026-12-01T10:00:00Z',
    expiresAt: null,
    revokedAt: null,
    expired: false,
    revoked: false,
    active: true,
    ...overrides,
  }
}

const q = (wrapper: ReturnType<typeof mount>, sel: string) => wrapper.find(`[data-e2e="${sel}"]`)

describe('ShareLinkSection', () => {
  const writeText = vi.fn(async () => {})

  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
  })

  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('lists links with their status and only offers revoke on active ones', async () => {
    vi.mocked(api.fetchShareLinks).mockResolvedValue([
      makeLink({ id: 'a' }),
      makeLink({ id: 'b', expiresAt: '2026-12-31T22:59:59Z' }),
      makeLink({ id: 'c', expired: true, active: false, expiresAt: '2026-11-01T00:00:00Z' }),
      makeLink({ id: 'd', revoked: true, active: false, revokedAt: '2026-12-02T00:00:00Z' }),
    ])
    const wrapper = mount(ShareLinkSection, { props: { docId: 'doc-1' } })
    await flushPromises()

    expect(api.fetchShareLinks).toHaveBeenCalledWith('doc-1')
    const rows = wrapper.findAll('[data-e2e="share-link-row"]')
    expect(rows).toHaveLength(4)
    expect(rows[1]!.find('[data-e2e="share-link-expires"]').exists()).toBe(true)
    expect(rows[2]!.find('[data-e2e="share-link-expired"]').exists()).toBe(true)
    expect(rows[3]!.find('[data-e2e="share-link-revoked"]').exists()).toBe(true)
    expect(wrapper.findAll('[data-e2e="share-link-revoke-btn"]')).toHaveLength(2)
    expect(wrapper.text()).not.toContain('dsl_')
  })

  it('creates a link with an optional expiry and reveals its URL once', async () => {
    vi.mocked(api.fetchShareLinks).mockResolvedValue([])
    vi.mocked(api.createShareLink).mockResolvedValue(makeLink({ id: 'new', token: 'dsl_secret' }))
    const wrapper = mount(ShareLinkSection, { props: { docId: 'doc-1' } })
    await flushPromises()
    expect(q(wrapper, 'share-links-empty').exists()).toBe(true)

    await q(wrapper, 'share-link-expiry-input').setValue('2099-01-15')
    await q(wrapper, 'share-link-create-btn').trigger('click')
    await flushPromises()

    const payload = vi.mocked(api.createShareLink).mock.calls[0]![1]
    expect(new Date(payload.expiresAt!).getTime()).toBe(
      new Date('2099-01-15T23:59:59.999').getTime(),
    )
    const url = q(wrapper, 'share-link-url').element as HTMLInputElement
    expect(url.value).toBe('http://app.test/share-link#dsl_secret')

    await q(wrapper, 'share-link-copy-btn').trigger('click')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('http://app.test/share-link#dsl_secret')

    // Dismissing drops the token for good: the list never shows it.
    await q(wrapper, 'share-link-done-btn').trigger('click')
    expect(q(wrapper, 'share-link-reveal').exists()).toBe(false)
    expect(wrapper.findAll('[data-e2e="share-link-row"]')).toHaveLength(1)
    expect(wrapper.html()).not.toContain('dsl_secret')
  })

  it('creates a link without expiry when no date is picked', async () => {
    vi.mocked(api.fetchShareLinks).mockResolvedValue([])
    vi.mocked(api.createShareLink).mockResolvedValue(makeLink({ token: 'dsl_x' }))
    const wrapper = mount(ShareLinkSection, { props: { docId: 'doc-1' } })
    await flushPromises()
    await q(wrapper, 'share-link-create-btn').trigger('click')
    await flushPromises()
    expect(api.createShareLink).toHaveBeenCalledWith('doc-1', {})
  })

  it('revokes a link and shows an error when the API fails', async () => {
    vi.mocked(api.fetchShareLinks).mockResolvedValue([makeLink()])
    vi.mocked(api.revokeShareLink).mockResolvedValue()
    const wrapper = mount(ShareLinkSection, { props: { docId: 'doc-1' } })
    await flushPromises()

    await q(wrapper, 'share-link-revoke-btn').trigger('click')
    await flushPromises()
    expect(api.revokeShareLink).toHaveBeenCalledWith('doc-1', 'lnk-1')
    expect(q(wrapper, 'share-link-revoked').exists()).toBe(true)
    expect(q(wrapper, 'share-link-revoke-btn').exists()).toBe(false)

    vi.mocked(api.createShareLink).mockRejectedValue(new Error('nope'))
    await q(wrapper, 'share-link-create-btn').trigger('click')
    await flushPromises()
    expect(q(wrapper, 'share-link-error').text()).toBe('nope')
  })
})
