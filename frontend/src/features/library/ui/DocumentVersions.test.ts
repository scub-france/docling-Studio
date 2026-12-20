// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount, RouterLinkStub } from '@vue/test-utils'

import { useAuthStore } from '@/features/auth'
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
  beforeEach(() => {
    setActivePinia(createPinia())
  })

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
    expect(rows[1].find(hook('doc-version-current')).exists()).toBe(true)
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
    expect(
      wrapper.findAll(hook('doc-version-status')).map((chip) => chip.attributes('data-status')),
    ).toEqual(['FAILED', 'RUNNING', 'COMPLETED', 'COMPLETED'])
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

  it('shows the verified pages of an analysis that has some', () => {
    const wrapper = mountVersions({
      analyses: [analysis('a', 'COMPLETED', { verifiedPageCount: 7 }), analysis('b')],
    })
    const [first, second] = wrapper.findAll(hook('doc-version'))

    expect(first.find('.version-verified').text()).toContain('7')
    expect(second.find('.version-verified').exists()).toBe(false)
  })

  it('hides make-current and delete buttons based on permissions', () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }

    const wrapper = mountVersions({
      analyses: [analysis('new'), analysis('old')],
      currentAnalysisId: 'new',
    })

    expect(wrapper.find(hook('doc-version-make-current')).exists()).toBe(false)
    expect(wrapper.find(hook('doc-version-delete')).exists()).toBe(false)
  })

  it('displays a muted author span only when createdByName is non-empty', () => {
    const wrapper = mountVersions({
      analyses: [
        analysis('with-author', 'COMPLETED', {
          createdByUserId: 'usr_alice',
          createdByName: 'Alice Admin',
        }),
        analysis('without-author', 'COMPLETED', {
          createdByUserId: null,
          createdByName: null,
        }),
        analysis('blank-author', 'COMPLETED', {
          createdByName: '   ',
        }),
      ],
    })

    const rows = wrapper.findAll(hook('doc-version'))
    expect(rows[0].find(hook('doc-version-author')).text()).toBe('Alice Admin')
    expect(rows[1].find(hook('doc-version-author')).exists()).toBe(false)
    expect(rows[2].find(hook('doc-version-author')).exists()).toBe(false)
  })
})
