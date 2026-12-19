// @vitest-environment jsdom
import { defineComponent, h, ref } from 'vue'
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { registerAccessTokenProvider } from '../auth'
import { useAuthorizedObjectUrl } from './useAuthorizedObjectUrl'

describe('useAuthorizedObjectUrl', () => {
  let blobCounter = 0

  beforeEach(() => {
    blobCounter = 0
    vi.restoreAllMocks()
    registerAccessTokenProvider(null)
    vi.spyOn(URL, 'createObjectURL').mockImplementation(() => `blob:mock-${++blobCounter}`)
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  })

  afterEach(() => {
    registerAccessTokenProvider(null)
  })

  function mountHarness(initialUrl?: string) {
    const source = ref<string | undefined>(initialUrl)
    let exposed!: ReturnType<typeof useAuthorizedObjectUrl>
    const Harness = defineComponent({
      setup() {
        exposed = useAuthorizedObjectUrl(source)
        return () => h('div', exposed.objectUrl.value ?? '')
      },
    })
    const wrapper = mount(Harness)
    return { wrapper, source, getState: () => exposed }
  }

  it('fetches with Bearer token, creates an object URL, and revokes on source change and unmount', async () => {
    registerAccessTokenProvider(async () => 'preview-token')
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      return new Response(new Blob(['img-bytes'], { type: 'image/webp' }), { status: 200 })
    })

    const { wrapper, source, getState } = mountHarness('/api/documents/doc-1/preview?page=1')
    await flushPromises()

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/documents/doc-1/preview?page=1',
      expect.objectContaining({
        headers: { Authorization: 'Bearer preview-token' },
      }),
    )
    expect(getState().objectUrl.value).toBe('blob:mock-1')
    expect(getState().failed.value).toBe(false)

    source.value = '/api/documents/doc-1/preview?page=2'
    await flushPromises()

    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:mock-1')
    expect(getState().objectUrl.value).toBe('blob:mock-2')

    wrapper.unmount()
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:mock-2')
  })

  it('marks failed when the API rejects the request', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('Unauthorized', { status: 401 }))

    const { wrapper, getState } = mountHarness('/api/documents/doc-1/preview?page=1')
    await flushPromises()

    expect(getState().objectUrl.value).toBeUndefined()
    expect(getState().failed.value).toBe(true)
    wrapper.unmount()
  })

  it('drops stale responses when the source changes while a fetch is in flight', async () => {
    let resolveFirst!: (res: Response) => void
    const firstPromise = new Promise<Response>((resolve) => {
      resolveFirst = resolve
    })
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementationOnce(() => firstPromise)
      .mockImplementationOnce(async () => new Response(new Blob(['second']), { status: 200 }))

    const { wrapper, source, getState } = mountHarness('/api/documents/doc-1/preview?page=1')
    source.value = '/api/documents/doc-1/preview?page=2'
    await flushPromises()

    expect(fetchSpy).toHaveBeenCalledTimes(2)
    expect(getState().objectUrl.value).toBe('blob:mock-1')

    resolveFirst(new Response(new Blob(['first']), { status: 200 }))
    await flushPromises()

    expect(getState().objectUrl.value).toBe('blob:mock-1')
    expect(URL.createObjectURL).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })
})
