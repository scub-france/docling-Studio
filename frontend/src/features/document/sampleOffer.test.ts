// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'

vi.mock('./api', () => ({
  fetchDocuments: vi.fn(),
  uploadDocument: vi.fn(),
  deleteDocument: vi.fn(),
}))
vi.mock('../feature-flags/api', () => ({ fetchHealth: vi.fn() }))

import * as api from './api'
import { fetchHealth } from '../feature-flags/api'
import { useFeatureFlagStore } from '@/features/feature-flags'
import { STORAGE_KEYS } from '../../shared/storage/keys'
import { useSampleOffer } from './sampleOffer'
import { useDocumentStore } from './store'

async function boot(options: { enabled?: boolean; documents?: unknown[] } = {}) {
  vi.mocked(fetchHealth).mockResolvedValue({
    status: 'ok',
    engine: 'local',
    sampleDocumentEnabled: options.enabled ?? true,
  })
  vi.mocked(api.fetchDocuments).mockResolvedValue((options.documents ?? []) as never)
  await useFeatureFlagStore().load()
  const offer = useSampleOffer()
  return { offer, documents: useDocumentStore() }
}

describe('useSampleOffer', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
    const stored = new Map<string, string>()
    vi.stubGlobal('localStorage', {
      getItem: (key: string) => stored.get(key) ?? null,
      setItem: (key: string, value: string) => void stored.set(key, value),
    })
  })

  it('offers the sample once the library is known to be empty', async () => {
    const { offer, documents } = await boot()
    expect(offer.offered.value).toBe(false)

    await documents.load()

    expect(offer.offered.value).toBe(true)
  })

  it('does not offer it while the library holds a document', async () => {
    const { offer, documents } = await boot({ documents: [{ id: 'd1', filename: 'a.pdf' }] })
    await documents.load()

    expect(offer.offered.value).toBe(false)
  })

  it('does not offer it when the library could not be read', async () => {
    const { offer, documents } = await boot()
    vi.mocked(api.fetchDocuments).mockRejectedValue(new Error('offline'))
    vi.spyOn(console, 'error').mockImplementation(() => {})

    await documents.load()

    expect(offer.offered.value).toBe(false)
  })

  it('does not offer it when the backend ships none', async () => {
    const { offer, documents } = await boot({ enabled: false })
    await documents.load()

    expect(offer.offered.value).toBe(false)
  })

  it('stops offering it once dismissed, on later visits too', async () => {
    const { offer, documents } = await boot()
    await documents.load()

    offer.dismiss()

    expect(offer.offered.value).toBe(false)
    expect(localStorage.getItem(STORAGE_KEYS.sampleDismissed)).toBe('on')
    expect(useSampleOffer().offered.value).toBe(false)
  })

  it('offers it again when the last document is deleted', async () => {
    const { offer, documents } = await boot({ documents: [{ id: 'd1', filename: 'a.pdf' }] })
    await documents.load()
    vi.mocked(api.deleteDocument).mockResolvedValue(undefined as never)

    await documents.remove('d1')

    expect(offer.offered.value).toBe(true)
  })
})
