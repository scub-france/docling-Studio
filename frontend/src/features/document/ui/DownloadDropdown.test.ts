// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { registerAccessTokenProvider } from '@/shared/auth'
import DownloadDropdown from './DownloadDropdown.vue'

describe('DownloadDropdown', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    registerAccessTokenProvider(null)
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:export-url')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  })

  afterEach(() => {
    registerAccessTokenProvider(null)
  })

  it('fetches exports with the Bearer token, preserves Content-Disposition filename, and revokes blob URL', async () => {
    registerAccessTokenProvider(async () => 'export-jwt')
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue(
      new Response(new Blob(['# Title'], { type: 'text/markdown' }), {
        status: 200,
        headers: {
          'content-disposition': "attachment; filename*=utf-8''report%20final.md",
        },
      }),
    )

    const appendSpy = vi.spyOn(document.body, 'appendChild')
    const wrapper = mount(DownloadDropdown, {
      props: { docId: 'doc-42', analysisId: 'ana-7', edited: true },
    })

    await wrapper.get('[data-e2e="download-btn"]').trigger('click')
    const items = wrapper.findAll('[role="menuitem"]')
    expect(items).toHaveLength(3)

    await items[1]!.trigger('click')
    await flushPromises()

    expect(fetchSpy).toHaveBeenCalledWith(
      '/api/documents/doc-42/export?format=md&analysisId=ana-7&edited=true',
      expect.objectContaining({
        headers: { Authorization: 'Bearer export-jwt' },
      }),
    )
    const clickedAnchor = appendSpy.mock.calls.find(
      ([node]) => node instanceof HTMLAnchorElement,
    )?.[0] as HTMLAnchorElement | undefined
    expect(clickedAnchor).toBeDefined()
    expect(clickedAnchor?.href).toBe('blob:export-url')
    expect(clickedAnchor?.download).toBe('report final.md')
    expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:export-url')
    wrapper.unmount()
  })

  it('alerts on failed download without creating an object URL', async () => {
    const alertSpy = vi.spyOn(window, 'alert').mockImplementation(() => {})
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response('Unauthorized', { status: 401 }))

    const wrapper = mount(DownloadDropdown, {
      props: { docId: 'doc-42' },
    })

    await wrapper.get('[data-e2e="download-btn"]').trigger('click')
    await wrapper.findAll('[role="menuitem"]')[0]!.trigger('click')
    await flushPromises()

    expect(alertSpy).toHaveBeenCalledTimes(1)
    expect(URL.createObjectURL).not.toHaveBeenCalled()
    wrapper.unmount()
  })
})
