// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import DocumentAnalysisPickerModal from './DocumentAnalysisPickerModal.vue'
import type { AnalysisSummary } from '../../../shared/types'

const ANALYSES: AnalysisSummary[] = [
  {
    id: 'an-newest-123456',
    documentId: 'doc-1',
    documentFilename: 'paper.pdf',
    status: 'COMPLETED',
    createdAt: '2026-12-02T12:00:00Z',
  },
  {
    id: 'an-older-789012',
    documentId: 'doc-1',
    documentFilename: 'paper.pdf',
    status: 'FAILED',
    createdAt: '2026-12-01T12:00:00Z',
    errorMessage: 'OOM',
  },
]

describe('DocumentAnalysisPickerModal', () => {
  it('renders nothing when closed', () => {
    const wrapper = mount(DocumentAnalysisPickerModal, {
      props: { open: false, filename: 'paper.pdf', analyses: ANALYSES },
    })

    expect(wrapper.find('[data-e2e="analysis-picker-modal"]').exists()).toBe(false)
  })

  it('lists analyses and emits select when one is clicked', async () => {
    const wrapper = mount(DocumentAnalysisPickerModal, {
      props: { open: true, filename: 'paper.pdf', analyses: ANALYSES },
    })

    const options = wrapper.findAll('[data-e2e="analysis-picker-option"]')
    expect(options).toHaveLength(2)
    expect(wrapper.text()).toContain('paper.pdf')
    expect(wrapper.text()).toContain('COMPLETED')
    expect(wrapper.text()).toContain('FAILED')

    await options[1].trigger('click')
    expect(wrapper.emitted('select')).toEqual([['an-older-789012']])
  })

  it('emits close on Escape or close button click', async () => {
    const wrapper = mount(DocumentAnalysisPickerModal, {
      props: { open: true, filename: 'paper.pdf', analyses: ANALYSES },
    })

    await wrapper.find('[data-e2e="analysis-picker-close"]').trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)

    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }))
    expect(wrapper.emitted('close')).toHaveLength(2)

    wrapper.unmount()
  })
})
