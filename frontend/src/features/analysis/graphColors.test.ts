import { describe, expect, it } from 'vitest'

import { ELEMENT_COLORS } from '@/shared/elementColors'
import { GRAPH_NODE_COLORS, graphNodeColor } from './graphColors'
import { LEGEND_CHIPS } from './legendFilters'

describe('graphNodeColor', () => {
  it('colours document, page and chunk nodes by group, whatever their label', () => {
    expect(graphNodeColor({ group: 'document', label: 'Table' })).toBe('#1E293B')
    expect(graphNodeColor({ group: 'page' })).toBe('#94A3B8')
    expect(graphNodeColor({ group: 'chunk' })).toBe('#DC2626')
  })

  it('colours an element by its kind', () => {
    expect(graphNodeColor({ group: 'element', label: 'Table' })).toBe('#8B5CF6')
    expect(graphNodeColor({ group: 'element', label: 'ListItem' })).toBe('#06B6D4')
  })

  it('gives the kinds the graph used to miss their panel colour, not the text fallback', () => {
    expect(graphNodeColor({ group: 'element', label: 'PageHeader' })).toBe('#64748B')
    expect(graphNodeColor({ group: 'element', label: 'PageFooter' })).toBe('#64748B')
    expect(graphNodeColor({ group: 'element', label: 'List' })).toBe('#06B6D4')
    expect(graphNodeColor({ group: 'element', label: 'KeyValueArea' })).toBe('#D946EF')
    expect(graphNodeColor({ group: 'element', label: 'FormArea' })).toBe('#D946EF')
    expect(graphNodeColor({ group: 'element', label: 'DocumentIndex' })).toBe('#0EA5E9')
  })

  it('falls back to the text colour for an unknown or missing kind', () => {
    expect(graphNodeColor({ group: 'element', label: 'Mystery' })).toBe('#3B82F6')
    expect(graphNodeColor({ group: 'element' })).toBe('#3B82F6')
    expect(graphNodeColor({ group: 'element', label: '' })).toBe('#3B82F6')
  })

  it('shares its element hues with the OCR element palette', () => {
    expect(GRAPH_NODE_COLORS.SectionHeader).toBe(ELEMENT_COLORS.section_header)
    expect(GRAPH_NODE_COLORS.Paragraph).toBe(ELEMENT_COLORS.text)
    expect(GRAPH_NODE_COLORS.Figure).toBe(ELEMENT_COLORS.picture)
  })

  it('gives every legend chip the colour of the nodes it filters', () => {
    const sample: Record<string, Parameters<typeof graphNodeColor>[0]> = {
      document: { group: 'document' },
      section: { group: 'element', label: 'SectionHeader' },
      paragraph: { group: 'element', label: 'Paragraph' },
      table: { group: 'element', label: 'Table' },
      figure: { group: 'element', label: 'Figure' },
      page: { group: 'page' },
      chunk: { group: 'chunk' },
    }
    for (const chip of LEGEND_CHIPS) {
      expect(chip.color, chip.key).toBe(graphNodeColor(sample[chip.key]!))
    }
  })
})
