// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, type VueWrapper } from '@vue/test-utils'
import axe from 'axe-core'
import { fetchPerimeters } from '../api'
import type { PerimeterChoice, PerimeterOffer } from '../types'
import ChatPerimeterMenu from './ChatPerimeterMenu.vue'

vi.mock('../api', () => ({ fetchPerimeters: vi.fn() }))

const hook = (name: string) => `[data-e2e="${name}"]`
const LIBRARY: PerimeterChoice = { perimeter: { kind: 'library' }, label: '', size: 206 }
const TAGS = [
  { key: 'contrats', label: 'Contrats', size: 27 },
  { key: 'securite', label: 'Sécurité', size: 19 },
]
const DOCS = [
  { documentId: 'doc-1', title: 'Audit de sécurité', filename: 'audit.pdf', pageCount: 14 },
]
/** The server filters by the text typed, as `GET /api/chat/perimeters?q=` does. */
function offerFor(q: string): PerimeterOffer {
  const has = (text: string) => text.toLowerCase().includes(q.toLowerCase())
  return {
    library: { size: 206, preparing: 0 },
    tags: TAGS.filter((tag) => has(tag.label) || has(tag.key)),
    documents: q ? DOCS.filter((doc) => has(doc.title) || has('securite')) : [],
  }
}

let wrapper: VueWrapper
function mountMenu(over: Record<string, unknown> = {}) {
  wrapper = mount(ChatPerimeterMenu, {
    props: { current: LIBRARY, disabled: false, variant: 'sentence', ...over },
    attachTo: document.body,
  })
  return wrapper
}
const opener = () => wrapper.get(hook('chat-perimeter-menu'))
const search = () => wrapper.get(hook('chat-perimeter-search'))
const options = () => wrapper.findAll('[role="option"]')
const active = () => options().find((option) => option.attributes('aria-selected') === 'true')
async function open() {
  await opener().trigger('click')
  await flushPromises()
}
async function type(text: string) {
  await search().setValue(text)
  await vi.advanceTimersByTimeAsync(200)
  await flushPromises()
}

beforeEach(() => {
  vi.useFakeTimers()
  vi.mocked(fetchPerimeters).mockReset()
  vi.mocked(fetchPerimeters).mockImplementation(async (q) => offerFor(q))
})
afterEach(() => {
  wrapper.unmount()
  vi.useRealTimers()
})

describe('ChatPerimeterMenu', () => {
  it('names the perimeter and its size on the button that opens the menu', () => {
    mountMenu()
    expect(opener().attributes('data-kind')).toBe('library')
    expect(opener().attributes('data-size')).toBe('206')
    expect(opener().attributes('aria-expanded')).toBe('false')
    expect(opener().text()).toContain('206')
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
  })

  it('opens on the library first, then the tags with their counts; no document until something is typed', async () => {
    mountMenu()
    await open()
    expect(fetchPerimeters).toHaveBeenCalledWith('', expect.anything())
    expect(opener().attributes('aria-expanded')).toBe('true')
    expect(wrapper.findAll(hook('chat-perimeter-library'))).toHaveLength(1)
    const tags = wrapper.findAll(hook('chat-perimeter-tag'))
    expect(tags.map((tag) => tag.attributes('data-tag'))).toEqual(['Contrats', 'Sécurité'])
    expect(tags.map((tag) => tag.find('.peri-count').text())).toEqual(['27', '19'])
    expect(wrapper.findAll(hook('chat-perimeter-doc'))).toHaveLength(0)
    expect(document.activeElement).toBe(search().element)
    // The perimeter in use is the active row, and is ticked.
    expect(active()?.attributes('data-e2e')).toBe('chat-perimeter-library')
    expect(active()?.classes()).toContain('peri-row--current')
  })

  it('asks the server once the typing rests, and lists the documents it found', async () => {
    mountMenu()
    await open()
    await search().setValue('s')
    await search().setValue('se')
    await search().setValue('sec')
    expect(fetchPerimeters).toHaveBeenCalledTimes(1)
    await vi.advanceTimersByTimeAsync(200)
    await flushPromises()
    expect(fetchPerimeters).toHaveBeenCalledTimes(2)
    expect(vi.mocked(fetchPerimeters).mock.calls[1][0]).toBe('sec')
    expect(wrapper.findAll(hook('chat-perimeter-library'))).toHaveLength(0)
    expect(wrapper.findAll(hook('chat-perimeter-tag'))).toHaveLength(1)
    const docs = wrapper.findAll(hook('chat-perimeter-doc'))
    expect(docs.map((doc) => doc.attributes('data-doc'))).toEqual(['doc-1'])
  })

  it('chooses with one click, closes, and gives the focus back to its button', async () => {
    mountMenu()
    await open()
    await wrapper.findAll(hook('chat-perimeter-tag'))[1].trigger('click')
    expect(wrapper.emitted('choose')).toEqual([
      [{ perimeter: { kind: 'tag', tag: 'securite' }, label: 'Sécurité', size: 19 }],
    ])
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    expect(document.activeElement).toBe(opener().element)
  })

  it('is driven from the keyboard: arrows move, Enter chooses, Escape closes', async () => {
    mountMenu()
    await open()
    const input = search()
    expect(input.attributes('aria-activedescendant')).toBe(active()?.attributes('id'))
    await input.trigger('keydown', { key: 'ArrowDown' })
    expect(active()?.attributes('data-tag')).toBe('Contrats')
    expect(input.attributes('aria-activedescendant')).toBe(active()?.attributes('id'))
    await input.trigger('keydown', { key: 'ArrowUp' })
    await input.trigger('keydown', { key: 'ArrowUp' })
    expect(active()?.attributes('data-tag')).toBe('Sécurité')
    await input.trigger('keydown', { key: 'Enter' })
    expect(wrapper.emitted('choose')?.[0]).toEqual([
      { perimeter: { kind: 'tag', tag: 'securite' }, label: 'Sécurité', size: 19 },
    ])

    await open()
    await search().trigger('keydown', { key: 'Escape' })
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
    expect(document.activeElement).toBe(opener().element)
    expect(wrapper.emitted('choose')).toHaveLength(1)
  })

  it('chooses nothing new when the perimeter in use is picked again', async () => {
    mountMenu()
    await open()
    await wrapper.get(hook('chat-perimeter-library')).trigger('click')
    expect(wrapper.emitted('choose')).toBeUndefined()
  })

  it('closes on a click outside', async () => {
    mountMenu()
    await open()
    document.body.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    await flushPromises()
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
  })

  it('cannot be opened while a turn runs, and closes when one starts', async () => {
    mountMenu({ disabled: true })
    expect(opener().attributes('disabled')).toBeDefined()
    await wrapper.setProps({ disabled: false })
    await open()
    expect(wrapper.find('[role="listbox"]').exists()).toBe(true)
    await wrapper.setProps({ disabled: true })
    expect(wrapper.find('[role="listbox"]').exists()).toBe(false)
  })

  it('says so when nothing matches, and when the server cannot be asked', async () => {
    mountMenu()
    await open()
    await type('zzz')
    expect(options()).toHaveLength(0)
    expect(wrapper.get('.peri-note').text()).not.toBe('')
    vi.mocked(fetchPerimeters).mockRejectedValue(new Error('down'))
    const before = wrapper.get('.peri-note').text()
    await type('zz')
    expect(wrapper.get('.peri-note').text()).not.toBe(before)
  })

  it('has no accessibility violation, closed and open', async () => {
    vi.useRealTimers()
    mountMenu()
    const check = async () =>
      (await axe.run(wrapper.element, { rules: { 'color-contrast': { enabled: false } } }))
        .violations
    expect(await check()).toEqual([])
    await opener().trigger('click')
    await flushPromises()
    expect(await check()).toEqual([])
  })
})
