// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { ROUTES } from '../../shared/routing/names'

const mockApiFetch = vi.fn()
vi.mock('../../shared/api/http', () => ({
  apiFetch: (...args: unknown[]) => mockApiFetch(...args),
}))
// The pages themselves are not what is tested: the guard decides before any is shown.
vi.mock('../../pages/DocsLibraryPage.vue', () => ({ default: { template: '<div />' } }))
vi.mock('../../features/chat', () => ({ ChatPage: { template: '<div />' } }))

/** The production router, guard included, on a backend whose health says `health`. */
async function routerOn(health: Record<string, unknown>) {
  vi.resetModules()
  setActivePinia(createPinia())
  mockApiFetch.mockResolvedValue({ status: 'ok', engine: 'local', ...health })
  const { router } = await import('./index')
  return router
}

beforeEach(() => mockApiFetch.mockReset())

describe('the router, with Chat hidden (CHAT_MODE=hidden)', () => {
  it.each(['/chat', '/chat/some-conversation'])('redirects %s to the documents', async (path) => {
    const router = await routerOn({ chatMode: 'hidden', chatLevel: 'find' })
    await router.push(path)
    expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)
  })

  it('redirects too on a backend that does not know Chat, or cannot run a turn', async () => {
    for (const health of [{}, { chatMode: 'visible', chatLevel: 'off' }]) {
      const router = await routerOn(health)
      await router.push('/chat')
      expect(router.currentRoute.value.name).toBe(ROUTES.DOCS_LIBRARY)
    }
  })
})

describe('the router, with Chat shown', () => {
  it('lets /chat and a conversation stand', async () => {
    const router = await routerOn({ chatMode: 'visible', chatLevel: 'find' })
    await router.push('/chat')
    expect(router.currentRoute.value.name).toBe(ROUTES.CHAT)
    await router.push('/chat/abc')
    expect(router.currentRoute.value.name).toBe(ROUTES.CHAT)
    expect(router.currentRoute.value.params.conversationId).toBe('abc')
  })
})
