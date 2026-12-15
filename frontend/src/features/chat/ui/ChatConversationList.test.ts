// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { mount, RouterLinkStub, type VueWrapper } from '@vue/test-utils'
import { ROUTES } from '@/shared/routing/names'
import type { ConversationSummary } from '../types'
import ChatConversationList from './ChatConversationList.vue'

const hook = (name: string) => `[data-e2e="${name}"]`
const row = (
  id: string,
  title: string,
  runningTurnId: string | null = null,
): ConversationSummary => ({
  id,
  title,
  perimeter: { kind: 'library' },
  perimeterLabel: '',
  createdAt: '2026-12-14T09:00:00Z',
  updatedAt: '2026-12-14T09:00:00Z',
  turnCount: 1,
  runningTurnId,
})
const ROWS = [
  row('a', 'Penalties for late delivery'),
  row('b', 'Milestone J2', 'turn-9'),
  row('c', ''),
]

let wrapper: VueWrapper
function mountList(over: Record<string, unknown> = {}) {
  wrapper = mount(ChatConversationList, {
    props: { conversations: ROWS, currentId: 'a', open: true, hasMore: false, ...over },
    global: { stubs: { RouterLink: RouterLinkStub } },
    attachTo: document.body,
  })
  return wrapper
}
afterEach(() => {
  wrapper.unmount()
  vi.restoreAllMocks()
})

describe('ChatConversationList', () => {
  it('is one folded row until it is opened', async () => {
    mountList({ open: false })
    const toggle = wrapper.get(hook('chat-conversations-toggle'))
    expect(toggle.attributes('aria-expanded')).toBe('false')
    expect(toggle.text()).toContain('3')
    expect(wrapper.findAll(hook('chat-conversation'))).toHaveLength(0)
    await toggle.trigger('click')
    expect(wrapper.emitted('update:open')).toEqual([[true]])
  })

  it('lists the conversations as rows that open them, and marks the one on screen', () => {
    mountList()
    const links = wrapper.findAllComponents(RouterLinkStub)
    const rows = links.filter((link) => link.attributes('data-e2e') === 'chat-conversation')
    expect(rows.map((link) => link.props('to'))).toEqual(
      ['a', 'b', 'c'].map((conversationId) => ({ name: ROUTES.CHAT, params: { conversationId } })),
    )
    expect(rows.map((link) => link.attributes('aria-current'))).toEqual([
      'page',
      undefined,
      undefined,
    ])
    // A conversation without a title still has a name to click on.
    expect(rows[2].text()).not.toBe('')
    // One where a turn runs says so, to the eye and to a screen reader.
    expect(rows[1].find('.conv-running .ui-sr-only').text()).not.toBe('')
  })

  it('leads to a new conversation', () => {
    mountList()
    const fresh = wrapper
      .findAllComponents(RouterLinkStub)
      .find((link) => link.attributes('data-e2e') === 'chat-new')
    expect(fresh?.props('to')).toEqual({ name: ROUTES.CHAT })
    expect(fresh?.attributes('aria-label')).toBeTruthy()
  })

  it('renames the conversation on screen in place: Enter keeps, Escape gives up', async () => {
    mountList()
    expect(wrapper.findAll(hook('chat-rename'))).toHaveLength(1)
    await wrapper.get(hook('chat-rename')).trigger('click')
    const input = wrapper.get(hook('chat-rename-input'))
    expect((input.element as HTMLInputElement).value).toBe('Penalties for late delivery')
    await input.setValue('  Late delivery  ')
    await wrapper.get('form').trigger('submit')
    expect(wrapper.emitted('rename')).toEqual([['a', 'Late delivery']])

    await wrapper.get(hook('chat-rename')).trigger('click')
    await wrapper.get(hook('chat-rename-input')).setValue('Something else')
    await wrapper.get(hook('chat-rename-input')).trigger('keydown', { key: 'Escape' })
    expect(wrapper.find(hook('chat-rename-input')).exists()).toBe(false)
    expect(wrapper.emitted('rename')).toHaveLength(1)
  })

  it('deletes only once it is confirmed', async () => {
    mountList()
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)
    await wrapper.get(hook('chat-delete')).trigger('click')
    expect(wrapper.emitted('remove')).toBeUndefined()
    await wrapper.get(hook('chat-delete')).trigger('click')
    expect(wrapper.emitted('remove')).toEqual([['a']])
    expect(confirm).toHaveBeenCalledTimes(2)
  })

  it('moves from row to row with the arrows', async () => {
    mountList()
    const rows = wrapper.findAll(hook('chat-conversation'))
    // The stub of a link has no address: give it one, so it takes the focus as a link does.
    rows.forEach((link) => link.element.setAttribute('href', '#'))
    ;(rows[0].element as HTMLElement).focus()
    await rows[0].trigger('keydown', { key: 'ArrowDown' })
    expect(document.activeElement).toBe(rows[1].element)
    await rows[1].trigger('keydown', { key: 'ArrowUp' })
    await rows[0].trigger('keydown', { key: 'ArrowUp' })
    expect(document.activeElement).toBe(rows[2].element)
  })

  it('offers the older conversations when there are some', async () => {
    mountList({ hasMore: true })
    await wrapper.get(hook('chat-conversations-more')).trigger('click')
    expect(wrapper.emitted('more')).toHaveLength(1)
    expect(wrapper.get(hook('chat-conversations-toggle')).text()).toContain('3+')
  })
})
