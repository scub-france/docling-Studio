// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount, RouterLinkStub } from '@vue/test-utils'

import type { AnalysisStatus, AnalysisSummary } from '@/shared/types'
import DocumentVersions from './DocumentVersions.vue'

function analysis(
  id: string,
  status: AnalysisStatus = 'COMPLETED',
  extra: Partial<AnalysisSummary> = {},
): AnalysisSummary {
  return {
    id,
    documentId: 'd1',
    documentFilename: 'a.pdf',
    status,
    errorMessage: null,
    progressCurrent: null,
    progressTotal: null,
    startedAt: null,
    completedAt: null,
    createdAt: '2026-12-01T10:00:00Z',
    ...extra,
  }
}

function mountVersions(props: Record<string, unknown>) {
  return mount(DocumentVersions, {
    props: { documentId: 'd1', analyses: null, currentAnalysisId: null, ...props },
    global: { stubs: { RouterLink: RouterLinkStub } },
  })
}

const hook = (name: string) => `[data-e2e="${name}"]`

describe('DocumentVersions', () => {
  it('waits while the analyses load', () => {
    const wrapper = mountVersions({ analyses: null })

    expect(wrapper.find('[role="status"]').exists()).toBe(true)
    expect(wrapper.findAll(hook('doc-version'))).toHaveLength(0)
  })

  it('says when they could not be loaded', () => {
    const wrapper = mountVersions({ analyses: null, failed: true })

    expect(wrapper.find('[role="alert"]').exists()).toBe(true)
  })

  it('says when the document was never analysed', () => {
    const wrapper = mountVersions({ analyses: [] })

    expect(wrapper.find(hook('doc-versions-empty')).exists()).toBe(true)
  })

  it('lists the analyses as given, each a link to itself, the current one marked', () => {
    const wrapper = mountVersions({
      analyses: [analysis('new'), analysis('old')],
      currentAnalysisId: 'old',
    })

    const rows = wrapper.findAll(hook('doc-version'))
    expect(rows.map((row) => row.attributes('data-analysis-id'))).toEqual(['new', 'old'])
    expect(rows.map((row) => row.attributes('data-current'))).toEqual(['false', 'true'])
    // The current one is marked where the others offer "Make active".
    expect(rows[1].find(`.version-actions ${hook('doc-version-current')}`).exists()).toBe(true)
    expect(rows[0].find(hook('doc-version-current')).exists()).toBe(false)
    const links = wrapper.findAllComponents(RouterLinkStub)
    expect(links.map((link) => link.props('to').params.id)).toEqual(['new', 'old'])
  })

  it('offers to make current a completed analysis that is not, and only that', () => {
    const wrapper = mountVersions({
      analyses: [
        analysis('failed', 'FAILED', { errorMessage: 'boom' }),
        analysis('running', 'RUNNING'),
        analysis('done'),
        analysis('current'),
      ],
      currentAnalysisId: 'current',
    })

    const offers = wrapper
      .findAll(hook('doc-version'))
      .filter((row) => row.find(hook('doc-version-make-current')).exists())
      .map((row) => row.attributes('data-analysis-id'))
    expect(offers).toEqual(['done'])
    // A failed run says why.
    expect(wrapper.text()).toContain('boom')
  })

  it('asks to make an analysis current, and to delete one', async () => {
    const wrapper = mountVersions({
      analyses: [analysis('new'), analysis('old')],
      currentAnalysisId: 'new',
    })
    const old = wrapper.findAll(hook('doc-version'))[1]

    await old.get(hook('doc-version-make-current')).trigger('click')
    await old.get(hook('doc-version-delete')).trigger('click')

    expect(wrapper.emitted('make-current')).toEqual([['old']])
    expect(wrapper.emitted('delete')).toEqual([['old']])
  })

  it('holds its buttons while a change is written', () => {
    const wrapper = mountVersions({
      analyses: [analysis('new'), analysis('old')],
      currentAnalysisId: 'new',
      busy: true,
    })

    expect(wrapper.get(hook('doc-version-make-current')).attributes('disabled')).toBeDefined()
    wrapper
      .findAll(hook('doc-version-delete'))
      .forEach((button) => expect(button.attributes('disabled')).toBeDefined())
  })

  it('shows a chip only for an analysis that is not completed', () => {
    const wrapper = mountVersions({
      analyses: [
        analysis('pending', 'PENDING'),
        analysis('running', 'RUNNING', { progressCurrent: 2, progressTotal: 4 }),
        analysis('failed', 'FAILED', { errorMessage: 'boom' }),
        analysis('done'),
      ],
      currentAnalysisId: 'done',
    })

    const chips = wrapper.findAll(hook('doc-version-status'))
    expect(chips.map((chip) => chip.attributes('data-status'))).toEqual([
      'PENDING',
      'RUNNING',
      'FAILED',
    ])
    expect(wrapper.find('[role="progressbar"]').exists()).toBe(false)
  })

  it('shows the verified pages of an analysis that has some', () => {
    const wrapper = mountVersions({
      analyses: [analysis('a', 'COMPLETED', { verifiedPageCount: 7 }), analysis('b')],
    })
    const [first, second] = wrapper.findAll(hook('doc-version'))

    expect(first.find('.version-verified').text()).toContain('7')
    expect(second.find('.version-verified').exists()).toBe(false)
  })

  it('says how many of the document pages an analysis verified', () => {
    const wrapper = mountVersions({
      analyses: [analysis('a', 'COMPLETED', { verifiedPageCount: 3 })],
      pageCount: 4,
    })

    expect(wrapper.get('.version-verified').text()).toBe('3 / 4 pages vérifiées')
  })
})
