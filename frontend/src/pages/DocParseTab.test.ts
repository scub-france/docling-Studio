// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { appLocale } from '@/shared/appConfig'
import type { Analysis } from '@/shared/types'
import { fetchDocumentTree } from '../features/document/api'
import DocParseTab from './DocParseTab.vue'

vi.mock('../features/document/api', () => ({
  fetchDocumentTree: vi.fn(),
}))

function sampleAnalysis(id = 'ana-1'): Analysis {
  return {
    id,
    documentId: 'doc-1',
    documentFilename: 'studio-overview.pdf',
    status: 'COMPLETED',
    createdAt: '2026-04-01T10:00:00Z',
    startedAt: '2026-04-01T10:00:00Z',
    completedAt: '2026-04-01T10:00:05Z',
    errorMessage: null,
    progressCurrent: 1,
    progressTotal: 1,
    contentMarkdown: '# Overview',
    contentHtml: '<h1>Overview</h1>',
    pagesJson: JSON.stringify([
      {
        page_number: 1,
        width: 612,
        height: 792,
        image_url: null,
        elements: [
          {
            type: 'title',
            text: 'Docling Studio Overview',
            self_ref: '#/texts/0',
            bbox: { l: 40, t: 40, r: 300, b: 80, coord_origin: 'TOPLEFT' },
          },
        ],
      },
    ]),
    chunksJson: null,
    hasDocumentJson: true,
  }
}

describe('DocParseTab default panel states', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
    vi.clearAllMocks()
    vi.mocked(fetchDocumentTree).mockResolvedValue([
      {
        id: '#/texts/0',
        type: 'title',
        label: 'Docling Studio Overview',
        page: 1,
        children: [],
      },
    ])
  })

  it('starts with Structure, Properties, and Layers bar folded/hidden by default and lets the user open each', async () => {
    const wrapper = mount(DocParseTab, {
      props: {
        docId: 'doc-1',
        analysis: sampleAnalysis(),
      },
      global: {
        stubs: {
          PagePreviewWithOverlay: {
            name: 'PagePreviewWithOverlay',
            template: '<div data-e2e="preview-with-overlay"><slot name="actions" /></div>',
          },
        },
      },
    })
    await flushPromises()

    const structureAside = wrapper.find('[data-e2e="parse-structure"]')
    const propertiesAside = wrapper.find('[data-e2e="properties-drawer"]')
    const structureToggle = wrapper.find('[data-e2e="structure-drawer-toggle"]')
    const propertiesToggle = wrapper.find('[data-e2e="properties-drawer-toggle"]')
    const layersToggle = wrapper.find('[data-e2e="layers-bar-toggle"]')

    expect(structureAside.classes()).toContain('parse-drawer--closed')
    expect(structureToggle.attributes('aria-expanded')).toBe('false')
    expect(propertiesAside.classes()).toContain('properties-drawer--closed')
    expect(propertiesToggle.attributes('aria-expanded')).toBe('false')
    expect(wrapper.find('[data-e2e="layers-bar"]').exists()).toBe(false)
    expect(layersToggle.attributes('aria-expanded')).toBe('false')

    await structureToggle.trigger('click')
    expect(structureAside.classes()).not.toContain('parse-drawer--closed')
    expect(structureToggle.attributes('aria-expanded')).toBe('true')

    await propertiesToggle.trigger('click')
    expect(propertiesAside.classes()).not.toContain('properties-drawer--closed')
    expect(propertiesToggle.attributes('aria-expanded')).toBe('true')

    await layersToggle.trigger('click')
    expect(layersToggle.attributes('aria-expanded')).toBe('true')
    expect(wrapper.find('[data-e2e="layers-bar"]').exists()).toBe(true)

    await wrapper.find('[data-e2e="layers-bar-close"]').trigger('click')
    expect(wrapper.find('[data-e2e="layers-bar"]').exists()).toBe(false)
    expect(layersToggle.attributes('aria-expanded')).toBe('false')
  })
})
