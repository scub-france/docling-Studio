// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'
import type { PDFDocumentProxy } from 'pdfjs-dist'
import { apiFetchResponse } from '@/shared/api/http'
import PageRaster from './PageRaster.vue'
import PdfPageCanvas from './PdfPageCanvas.vue'

vi.mock('@/shared/api/http', () => ({
  apiFetch: vi.fn(),
  apiFetchResponse: vi.fn(),
}))

const pdf = {} as PDFDocumentProxy

function mountRaster(props: { document: PDFDocumentProxy | null; failed: boolean }) {
  return shallowMount(PageRaster, {
    props: { documentId: 'doc-1', pageNumber: 3, priority: 'high' as const, ...props },
  })
}

describe('PageRaster', () => {
  beforeEach(() => {
    vi.mocked(apiFetchResponse).mockReset()
    vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:page-3')
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
  })

  it('renders the PDF page and tags its events with the pdf path', () => {
    const wrapper = mountRaster({ document: pdf, failed: false })
    const canvasComponent = wrapper.getComponent(PdfPageCanvas)
    expect(canvasComponent.props('pageNumber')).toBe(3)
    expect(wrapper.find('img').exists()).toBe(false)
    expect(apiFetchResponse).not.toHaveBeenCalled()

    const canvas = document.createElement('canvas')
    canvasComponent.vm.$emit('ready', canvas)
    canvasComponent.vm.$emit('error')

    expect(wrapper.emitted('ready')).toEqual([[canvas, 'pdf']])
    expect(wrapper.emitted('error')).toEqual([['pdf']])
    wrapper.unmount()
  })

  it('falls back to an authorized blob URL for the page image and tags its events', async () => {
    vi.mocked(apiFetchResponse).mockResolvedValue(
      new Response(new Blob(['webp'], { type: 'image/webp' }), { status: 200 }),
    )

    const wrapper = mountRaster({ document: pdf, failed: true })
    await flushPromises()

    expect(wrapper.findComponent(PdfPageCanvas).exists()).toBe(false)
    expect(apiFetchResponse).toHaveBeenCalledWith(
      expect.stringContaining('/api/documents/doc-1/preview?page=3'),
    )
    const img = wrapper.get('img.preview-image')
    expect(img.attributes('src')).toBe('blob:page-3')
    expect(img.attributes('fetchpriority')).toBe('high')

    await img.trigger('load')
    await img.trigger('error')

    expect(wrapper.emitted('ready')).toEqual([[img.element, 'image']])
    expect(wrapper.emitted('error')).toEqual([['image']])
    wrapper.unmount()
  })

  it('emits an image error when the authorized preview fetch fails', async () => {
    vi.mocked(apiFetchResponse).mockResolvedValue(new Response('Unauthorized', { status: 401 }))

    const wrapper = mountRaster({ document: pdf, failed: true })
    await flushPromises()

    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.emitted('error')).toEqual([['image']])
    wrapper.unmount()
  })

  it('renders nothing while the PDF is still loading', () => {
    const wrapper = mountRaster({ document: null, failed: false })
    expect(wrapper.findComponent(PdfPageCanvas).exists()).toBe(false)
    expect(wrapper.find('img').exists()).toBe(false)
    wrapper.unmount()
  })
})
