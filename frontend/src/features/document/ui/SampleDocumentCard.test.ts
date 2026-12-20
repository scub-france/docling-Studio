// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { useAuthStore } from '@/features/auth'

vi.mock('../api', () => ({
  SAMPLE_THUMBNAIL_URL: '/api/sample-document/thumbnail',
  fetchSampleDocument: vi.fn(),
  openSampleDocument: vi.fn(),
}))

import { fetchSampleDocument, openSampleDocument } from '../api'
import SampleDocumentCard from './SampleDocumentCard.vue'

const SAMPLE = {
  filename: 'tetra.pdf',
  title: 'Tetra: Serving Leech-Lattice Quantized LLMs',
  pageCount: 23,
  tableCount: 14,
  pictureCount: 10,
  documentId: null,
}

async function mountCard() {
  const wrapper = mount(SampleDocumentCard)
  await flushPromises()
  return wrapper
}

describe('SampleDocumentCard', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    vi.mocked(fetchSampleDocument).mockResolvedValue(SAMPLE)
  })

  it('shows what the sample is, with its first page', async () => {
    const wrapper = await mountCard()

    expect(wrapper.get('[data-e2e="sample-title"]').text()).toBe(SAMPLE.title)
    const facts = wrapper.get('[data-e2e="sample-facts"]').text()
    expect(facts).toContain('23')
    expect(facts).toContain('14')
    expect(facts).toContain('10')
    expect(wrapper.get('img').attributes('src')).toBe('/api/sample-document/thumbnail')
  })

  it('shows nothing when the sample cannot be described', async () => {
    vi.mocked(fetchSampleDocument).mockRejectedValue(new Error('404'))
    vi.spyOn(console, 'error').mockImplementation(() => {})

    const wrapper = await mountCard()

    expect(wrapper.find('[data-e2e="sample-card"]').exists()).toBe(false)
  })

  it('opens the sample and hands over its analysis', async () => {
    vi.mocked(openSampleDocument).mockResolvedValue({ documentId: 'd1', analysisId: 'a1' })
    const wrapper = await mountCard()

    await wrapper.get('[data-e2e="sample-open"]').trigger('click')
    await flushPromises()

    expect(wrapper.emitted('opened')).toEqual([[{ documentId: 'd1', analysisId: 'a1' }]])
  })

  it('disables its buttons while the sample opens', async () => {
    let release: (value: { documentId: string; analysisId: string }) => void = () => {}
    vi.mocked(openSampleDocument).mockReturnValue(
      new Promise((resolve) => {
        release = resolve
      }),
    )
    const wrapper = await mountCard()

    await wrapper.get('[data-e2e="sample-open"]').trigger('click')

    expect(wrapper.get('[data-e2e="sample-open"]').attributes('disabled')).toBeDefined()
    expect(wrapper.get('[data-e2e="sample-dismiss"]').attributes('disabled')).toBeDefined()
    release({ documentId: 'd1', analysisId: 'a1' })
    await flushPromises()
    expect(wrapper.get('[data-e2e="sample-open"]').attributes('disabled')).toBeUndefined()
  })

  it('says so when the sample cannot be opened, and lets one try again', async () => {
    vi.mocked(openSampleDocument).mockRejectedValue(new Error('500'))
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const wrapper = await mountCard()

    await wrapper.get('[data-e2e="sample-open"]').trigger('click')
    await flushPromises()

    expect(wrapper.get('[data-e2e="sample-error"]').attributes('role')).toBe('alert')
    expect(wrapper.emitted('opened')).toBeUndefined()
    expect(wrapper.get('[data-e2e="sample-open"]').attributes('disabled')).toBeUndefined()
  })

  it('asks to be dismissed', async () => {
    const wrapper = await mountCard()

    await wrapper.get('[data-e2e="sample-dismiss"]').trigger('click')

    expect(wrapper.emitted('dismiss')).toHaveLength(1)
  })

  it('hides the sample card when the principal lacks document:write', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }

    const wrapper = await mountCard()
    expect(wrapper.find('[data-e2e="sample-card"]').exists()).toBe(false)
  })
})
