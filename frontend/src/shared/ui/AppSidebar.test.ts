// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter } from 'vue-router'
import { routes } from '../../app/router/routes'
import { useFeatureFlagStore } from '../../features/feature-flags/store'
import AppSidebar from './AppSidebar.vue'

const mockApiFetch = vi.fn()
vi.mock('../api/http', () => ({ apiFetch: (...args: unknown[]) => mockApiFetch(...args) }))

async function mountSidebar(health: Record<string, unknown>, path = '/docs') {
  mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', ...health })
  setActivePinia(createPinia())
  await useFeatureFlagStore().load()
  const router = createRouter({ history: createMemoryHistory(), routes })
  await router.push(path)
  await router.isReady()
  const wrapper = mount(AppSidebar, { props: { open: true }, global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}
const doors = (wrapper: Awaited<ReturnType<typeof mountSidebar>>) =>
  wrapper.findAll('.nav-item').map((item) => item.attributes('data-e2e'))

beforeEach(() => mockApiFetch.mockReset())

describe('AppSidebar', () => {
  it('has two doors while Chat is hidden: the documents and the settings', async () => {
    const wrapper = await mountSidebar({ chatMode: 'hidden', chatLevel: 'find' })
    expect(doors(wrapper)).toEqual(['nav-docs', 'nav-settings'])
    expect(wrapper.find('[data-e2e="nav-chat"]').exists()).toBe(false)
  })

  it('has no door to Chat on a backend that does not know it, nor where no turn can run', async () => {
    expect(doors(await mountSidebar({}))).toEqual(['nav-docs', 'nav-settings'])
    expect(doors(await mountSidebar({ chatMode: 'visible', chatLevel: 'off' }))).toEqual([
      'nav-docs',
      'nav-settings',
    ])
  })

  it('opens a third door, between the two, where Chat shows', async () => {
    const wrapper = await mountSidebar({ chatMode: 'visible', chatLevel: 'find' })
    expect(doors(wrapper)).toEqual(['nav-docs', 'nav-chat', 'nav-settings'])
    expect(wrapper.get('[data-e2e="nav-chat"]').attributes('href')).toBe('/chat')
  })

  it('lights the Chat door on /chat and inside a conversation', async () => {
    for (const path of ['/chat', '/chat/abc']) {
      const wrapper = await mountSidebar({ chatMode: 'visible', chatLevel: 'answer' }, path)
      expect(wrapper.get('[data-e2e="nav-chat"]').classes()).toContain('active')
      expect(wrapper.get('[data-e2e="nav-docs"]').classes()).not.toContain('active')
    }
  })
})
