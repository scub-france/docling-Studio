// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount } from '@vue/test-utils'

import type { AnalysisEditHistoryEntry } from '../types'
import HistoryDrawer from './HistoryDrawer.vue'

function entry(overrides: Partial<AnalysisEditHistoryEntry> = {}): AnalysisEditHistoryEntry {
  return {
    id: 'cmd-1',
    sequence: 1,
    commandVersion: 1,
    commandType: 'replaceText',
    payload: { elementId: 'a1:#/texts/0', text: 'Updated text' },
    commandHash: 'hash-1',
    createdAt: '2026-12-01T10:00:00Z',
    active: true,
    ...overrides,
  }
}

describe('HistoryDrawer', () => {
  it('renders a muted author span only when createdByName is non-empty', () => {
    const wrapper = mount(HistoryDrawer, {
      props: {
        history: [
          entry({
            id: 'cmd-1',
            sequence: 1,
            createdByUserId: 'usr_alice',
            createdByName: 'Alice Admin',
          }),
          entry({
            id: 'cmd-2',
            sequence: 2,
            createdByUserId: null,
            createdByName: null,
          }),
          entry({
            id: 'cmd-3',
            sequence: 3,
            createdByUserId: 'usr_blank',
            createdByName: '   ',
          }),
        ],
        canChange: true,
        labelOf: () => null,
      },
    })

    // Rendered newest first: cmd-3, cmd-2, cmd-1
    const items = wrapper.findAll('.history-entry')
    expect(items).toHaveLength(3)
    expect(items[0].find('[data-e2e="analysis-editor-history-author"]').exists()).toBe(false)
    expect(items[1].find('[data-e2e="analysis-editor-history-author"]').exists()).toBe(false)
    expect(items[2].find('[data-e2e="analysis-editor-history-author"]').text()).toBe('Alice Admin')
  })
})
