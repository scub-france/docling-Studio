// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import AnalysisActionsMenu from './AnalysisActionsMenu.vue'

vi.mock('../../document/api', () => ({ downloadExport: vi.fn() }))

const trigger = '[data-e2e="analysis-actions-trigger"]'
const focused = () => (document.activeElement as HTMLElement | null)?.dataset.e2e

function mountMenu(props: Record<string, unknown> = {}): VueWrapper {
  return mount(AnalysisActionsMenu, {
    props: {
      documentId: 'doc-1',
      analysisId: 'analysis-1',
      edited: true,
      historyCount: 2,
      historyOpen: false,
      ...props,
    },
    attachTo: document.body,
  })
}

describe('AnalysisActionsMenu', () => {
  afterEach(() => {
    document.body.innerHTML = ''
  })

  it('ticks History while its drawer is open and counts its edits; no History on a read-only analysis', async () => {
    const wrapper = mountMenu({ historyOpen: true })
    await wrapper.get(trigger).trigger('click')
    const history = wrapper.get('[data-e2e="analysis-editor-history"]')
    expect(history.attributes('aria-checked')).toBe('true')
    expect(history.text()).toContain('2')
    wrapper.unmount()

    const readOnly = mountMenu({ historyCount: null })
    await readOnly.get(trigger).trigger('click')
    expect(readOnly.find('[data-e2e="analysis-editor-history"]').exists()).toBe(false)
    readOnly.unmount()
  })

  it('opens on its first entry and walks the entries with the arrows, round at either end', async () => {
    const wrapper = mountMenu()
    await wrapper.get(trigger).trigger('click')
    await flushPromises()
    expect(focused()).toBe('analysis-open-document')

    const menu = wrapper.get('[role="menu"]')
    await menu.trigger('keydown', { key: 'ArrowDown' })
    expect(focused()).toBe('analysis-editor-history')
    await menu.trigger('keydown', { key: 'ArrowUp' })
    await menu.trigger('keydown', { key: 'ArrowUp' })
    expect(focused()).toBe('analysis-delete')
    await menu.trigger('keydown', { key: 'Home' })
    expect(focused()).toBe('analysis-open-document')
    await menu.trigger('keydown', { key: 'End' })
    expect(focused()).toBe('analysis-delete')
    wrapper.unmount()
  })

  it('opens from the keyboard on the last entry with ArrowUp', async () => {
    const wrapper = mountMenu()
    await wrapper.get(trigger).trigger('keydown', { key: 'ArrowUp' })
    await flushPromises()
    expect(focused()).toBe('analysis-delete')
    wrapper.unmount()
  })

  it('closes with Escape, from the menu or its button, and gives the focus back', async () => {
    const wrapper = mountMenu()
    await wrapper.get(trigger).trigger('keydown', { key: 'ArrowDown' })
    await flushPromises()
    await wrapper.get('[role="menu"]').trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    expect(focused()).toBe('analysis-actions-trigger')

    await wrapper.get(trigger).trigger('click')
    await wrapper.get(trigger).trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('closes on a choice, emits it and gives the focus back', async () => {
    const wrapper = mountMenu()
    await wrapper.get(trigger).trigger('click')
    await wrapper.get('[data-e2e="analysis-editor-history"]').trigger('click')
    expect(wrapper.emitted('toggle-history')).toHaveLength(1)
    expect(wrapper.find('[role="menu"]').exists()).toBe(false)
    expect(focused()).toBe('analysis-actions-trigger')
    wrapper.unmount()
  })
})
