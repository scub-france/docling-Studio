// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'
import { parseConfidence } from '../confidence'
import ConfidenceChip from './ConfidenceChip.vue'

const page = (n: number, mean: number, grade: string) => ({
  page_number: n,
  mean,
  grade,
  parse: 1,
  layout: mean,
  ocr: null,
  table: null,
  blocks: [],
})
const confidence = parseConfidence(
  JSON.stringify({
    mean: 0.8857,
    grade: 'good',
    parse: 1,
    layout: 0.7,
    ocr: null,
    table: null,
    pages: [page(1, 0.92, 'excellent'), page(2, 0.7, 'fair'), page(3, 0.4, 'poor')],
  }),
)!

describe('ConfidenceChip', () => {
  it('shows the score of the document and fills up to it', () => {
    const wrapper = mount(ConfidenceChip, { props: { confidence, open: false } })

    expect(wrapper.get('[data-e2e="confidence-chip-score"]').text()).toBe('0,89')
    expect(wrapper.attributes('style')).toContain('--fill: 88.6%')
    expect(wrapper.classes()).toContain('conf-chip--ok')
    expect(wrapper.find('[data-e2e="confidence-strip-mini"]').exists()).toBe(false)
    expect(wrapper.attributes('aria-label')).toContain('0,89')
    expect(wrapper.attributes('aria-label')).toContain('Bonne')
  })

  it('fills in the colour of a poor score', () => {
    const poor = { ...confidence, mean: 0.31, grade: 'poor' as const }
    const wrapper = mount(ConfidenceChip, { props: { confidence: poor, open: false } })

    expect(wrapper.attributes('style')).toContain('--fill: 31%')
    expect(wrapper.classes()).toContain('conf-chip--poor')
  })

  it('says whether its panel is open, and asks to toggle it', async () => {
    const wrapper = mount(ConfidenceChip, { props: { confidence, open: true } })

    expect(wrapper.attributes('aria-expanded')).toBe('true')
    await wrapper.trigger('click')
    expect(wrapper.emitted('toggle')).toHaveLength(1)
  })
})
