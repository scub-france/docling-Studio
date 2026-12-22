// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import { useI18n } from '../../../shared/i18n'
import StructureDrawer, { type StructureNode } from './StructureDrawer.vue'

const { t } = useI18n()
const hook = (name: string) => `[data-e2e="${name}"]`
const row = (id: string) => `${hook('analysis-structure-row')}[data-id="${id}"]`

const node = (
  id: string,
  type: string,
  label: string,
  children: StructureNode[] = [],
): StructureNode => ({ id, type, label, children })

// A title, a section with a paragraph and a list hiding a heading, a lone table.
const TREE: StructureNode[] = [
  node('t0', 'title', 'Guide', [
    node('s1', 'section_header', 'Install', [
      node('p1', 'text', 'Run the installer.'),
      node('l1', 'list', '', [node('s2', 'section_header', 'Hidden heading')]),
    ]),
  ]),
  node('tb', 'table', 'table'),
]

function mountDrawer(props: Record<string, unknown> = {}): VueWrapper {
  return mount(StructureDrawer, {
    props: { nodes: TREE, ...props },
    attachTo: document.body,
  })
}

/** The fold button on the line of a row. */
function toggleOf(wrapper: VueWrapper, id: string) {
  const found = wrapper
    .findAll(hook('analysis-structure-toggle'))
    .find((button) => button.element.parentElement?.querySelector(`[data-id="${id}"]`))
  if (!found) throw new Error(`no toggle for ${id}`)
  return found
}

const rowIds = (wrapper: VueWrapper) =>
  wrapper.findAll(hook('analysis-structure-row')).map((el) => el.attributes('data-id'))

async function axeViolations(element: Element) {
  // jsdom has no canvas; axe then skips its icon-ligature check quietly.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  const results = await axe.run(element, { rules: { 'color-contrast': { enabled: false } } })
  return results.violations
}

describe('StructureDrawer', () => {
  afterEach(() => {
    vi.restoreAllMocks()
    document.body.innerHTML = ''
  })

  it('shows headings by default, nested, lifting a heading out of a dropped parent', () => {
    const wrapper = mountDrawer()
    expect(wrapper.attributes('data-e2e')).toBe('analysis-structure')
    expect(wrapper.get(hook('analysis-structure-filter-headings')).attributes('aria-pressed')).toBe(
      'true',
    )
    expect(rowIds(wrapper)).toEqual(['t0', 's1', 's2'])
    // s2 sits right under s1, where the dropped list was.
    const s1Item = wrapper.get(row('s1')).element.closest('li')!
    const nested = s1Item.querySelector(':scope > ul')!
    expect(nested.querySelector(row('s2'))).not.toBeNull()
    expect(wrapper.get(row('t0')).text()).toContain('H')
    expect(wrapper.get(row('t0')).attributes('title')).toBe('Guide')
    wrapper.unmount()
  })

  it('shows every node with All, tagged, and names unlabelled ones by their type', async () => {
    const wrapper = mountDrawer()
    await wrapper.get(hook('analysis-structure-filter-all')).trigger('click')
    expect(wrapper.get(hook('analysis-structure-filter-all')).attributes('aria-pressed')).toBe(
      'true',
    )
    expect(rowIds(wrapper)).toEqual(['t0', 's1', 'p1', 'l1', 's2', 'tb'])
    expect(wrapper.get(row('p1')).text()).toContain('¶')
    expect(wrapper.get(row('l1')).text()).toContain('•')
    expect(wrapper.get(row('tb')).text()).toContain('TBL')
    // An empty label and a label equal to the type both show the translated type.
    const labels = (id: string) => wrapper.get(`${row(id)} .tree-label`).text()
    expect(labels('tb')).toBe(t('analysisEditor.type.table'))
    expect(labels('l1')).not.toBe('')
    wrapper.unmount()
  })

  it('emits pick with the id of the clicked row, and close from the close button', async () => {
    const wrapper = mountDrawer()
    await wrapper.get(row('s1')).trigger('click')
    expect(wrapper.emitted('pick')).toEqual([['s1']])
    await wrapper.get(hook('analysis-structure-close')).trigger('click')
    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })

  it('folds and unfolds the children of a node', async () => {
    const wrapper = mountDrawer()
    const toggle = () => toggleOf(wrapper, 't0')
    expect(toggle().attributes('aria-expanded')).toBe('true')
    expect(toggle().attributes('aria-label')).toBe(t('analysisEditor.structure.collapse'))
    await toggle().trigger('click')
    expect(rowIds(wrapper)).toEqual(['t0'])
    expect(toggle().attributes('aria-expanded')).toBe('false')
    expect(toggle().attributes('aria-label')).toBe(t('analysisEditor.structure.expand'))
    await toggle().trigger('click')
    expect(rowIds(wrapper)).toEqual(['t0', 's1', 's2'])
    // A leaf has no toggle.
    expect(wrapper.findAll(hook('analysis-structure-toggle'))).toHaveLength(2)
    wrapper.unmount()
  })

  it('marks selected rows, unfolds their ancestors and scrolls to the first one', async () => {
    const scroll = vi.fn()
    HTMLElement.prototype.scrollIntoView = scroll
    const wrapper = mountDrawer()
    await toggleOf(wrapper, 't0').trigger('click')
    expect(wrapper.find(row('s2')).exists()).toBe(false)

    await wrapper.setProps({ selectedIds: ['s2'] })
    await flushPromises()
    expect(wrapper.get(row('s2')).attributes('aria-current')).toBe('true')
    expect(wrapper.get(row('t0')).attributes('aria-current')).toBeUndefined()
    expect(scroll).toHaveBeenCalledWith({ block: 'nearest' })
    expect(scroll.mock.contexts[0]).toBe(wrapper.get(row('s2')).element)

    // A paragraph is not shown under Headings: nothing lights up, nothing scrolls.
    scroll.mockClear()
    await wrapper.setProps({ selectedIds: ['p1'] })
    await flushPromises()
    expect(wrapper.find('[aria-current="true"]').exists()).toBe(false)
    expect(scroll).not.toHaveBeenCalled()
    wrapper.unmount()
    delete (HTMLElement.prototype as Partial<HTMLElement>).scrollIntoView
  })

  it('tells when it loads, fails, has nothing, or has no heading', () => {
    const state = (props: Record<string, unknown>) => {
      const wrapper = mountDrawer(props)
      const text = wrapper.get('.structure-state').text()
      expect(wrapper.find(hook('analysis-structure-row')).exists()).toBe(false)
      wrapper.unmount()
      return text
    }
    expect(state({ loading: true })).toBe(t('analysisEditor.structure.loading'))
    expect(state({ failed: true })).toBe(t('analysisEditor.structure.failed'))
    expect(state({ nodes: [] })).toBe(t('analysisEditor.structure.empty'))
    expect(state({ nodes: [node('p', 'text', 'Only text')] })).toBe(
      t('analysisEditor.structure.noHeadings'),
    )
  })

  it('counts the blocks beside its title, and leaves the count out without one', () => {
    const count = (props: Record<string, unknown>) => {
      const wrapper = mountDrawer(props)
      const found = wrapper.find(hook('analysis-structure-count'))
      const text = found.exists() ? found.text() : null
      wrapper.unmount()
      return text
    }
    expect(count({ blockCount: 42 })).toBe(t('analysisEditor.blocksMany', { n: 42 }))
    expect(count({ blockCount: 1 })).toBe(t('analysisEditor.blocksOne'))
    expect(count({})).toBeNull()
  })

  it('has no axe violation', async () => {
    const wrapper = mountDrawer({ selectedIds: ['s1'] })
    await flushPromises()
    expect(await axeViolations(wrapper.element)).toEqual([])
    wrapper.unmount()
  })
})
