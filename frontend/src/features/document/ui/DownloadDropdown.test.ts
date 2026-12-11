// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

vi.mock('../api', () => ({
  downloadExport: vi.fn(),
}))

import { downloadExport } from '../api'
import DownloadDropdown from './DownloadDropdown.vue'

type Props = InstanceType<typeof DownloadDropdown>['$props']

async function openMenu(props: Partial<Props> = {}) {
  const wrapper = mount(DownloadDropdown, {
    props: { docId: 'doc-1', ...props },
    attachTo: document.body,
  })
  await wrapper.get('[data-e2e="download-btn"]').trigger('click')
  await flushPromises()
  return wrapper
}

function itemLabels(wrapper: Awaited<ReturnType<typeof openMenu>>) {
  return wrapper.findAll('[role="menuitem"]').map((item) => item.text())
}

async function clickItem(wrapper: Awaited<ReturnType<typeof openMenu>>, label: string) {
  const item = wrapper.findAll('[role="menuitem"]').find((el) => el.text() === label)
  await item!.trigger('click')
  await flushPromises()
}

describe('DownloadDropdown', () => {
  let clicked: HTMLAnchorElement[]

  beforeEach(() => {
    vi.clearAllMocks()
    clicked = []
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      clicked.push(this)
    })
    window.URL.createObjectURL = vi.fn(() => 'blob:export')
    window.URL.revokeObjectURL = vi.fn()
    vi.spyOn(window, 'alert').mockImplementation(() => {})
  })

  afterEach(() => {
    vi.restoreAllMocks()
    document.body.innerHTML = ''
  })

  // The default locale is French.
  it('offers PDF, Markdown, Docling JSON and DocLang', async () => {
    const wrapper = await openMenu()

    expect(itemLabels(wrapper)).toEqual([
      'Document PDF',
      'Markdown',
      'JSON Docling',
      'DocLang (XML)',
    ])
  })

  it('offers only the PDF in pdf-only mode', async () => {
    const wrapper = await openMenu({ pdfOnly: true })

    expect(itemLabels(wrapper)).toEqual(['Document PDF'])
  })

  it('downloads the edited DocLang of the analysis under the server filename', async () => {
    vi.mocked(downloadExport).mockResolvedValue({
      ok: true,
      blob: new Blob(['<doclang/>']),
      contentDisposition: 'attachment; filename="report.dclg.xml"',
    })
    const wrapper = await openMenu({ analysisId: 'a1', edited: true })

    await clickItem(wrapper, 'DocLang (XML)')

    expect(downloadExport).toHaveBeenCalledWith('doc-1', 'doclang', 'a1', true)
    expect(clicked.map((a) => a.download)).toEqual(['report.dclg.xml'])
  })

  it('falls back to a .dclg.xml name when the server gives none', async () => {
    vi.mocked(downloadExport).mockResolvedValue({
      ok: true,
      blob: new Blob(['<doclang/>']),
      contentDisposition: null,
    })
    const wrapper = await openMenu()

    await clickItem(wrapper, 'DocLang (XML)')

    expect(clicked.map((a) => a.download)).toEqual(['doc-1.dclg.xml'])
  })

  it('asks to reparse when the Docling JSON behind DocLang is missing', async () => {
    vi.mocked(downloadExport).mockResolvedValue({ ok: false, status: 404 })
    const wrapper = await openMenu()

    await clickItem(wrapper, 'DocLang (XML)')

    expect(window.alert).toHaveBeenCalledWith(
      'Le JSON Docling n’est pas disponible. Veuillez relancer le parsing du document.',
    )
    expect(clicked).toEqual([])
  })

  it('reports any other DocLang failure by its format name', async () => {
    vi.mocked(downloadExport).mockResolvedValue({ ok: false, status: 422 })
    const wrapper = await openMenu()

    await clickItem(wrapper, 'DocLang (XML)')

    expect(window.alert).toHaveBeenCalledWith('Échec du téléchargement du format DocLang (XML).')
  })
})
