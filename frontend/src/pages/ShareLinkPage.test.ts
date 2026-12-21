// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import { createMemoryHistory, createRouter, type Router } from 'vue-router'
import { ApiError } from '@/shared/api/http'
import { ROUTES } from '@/shared/routing/names'
import ShareLinkPage from './ShareLinkPage.vue'

vi.mock('@/features/collaboration', () => ({
  redeemShareLink: vi.fn(),
}))

import { redeemShareLink } from '@/features/collaboration'

const Stub = { template: '<div />' }

function buildRouter(): Router {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/share-link', name: ROUTES.SHARE_LINK, component: ShareLinkPage },
      { path: '/docs/:id', name: ROUTES.DOC_WORKSPACE, component: Stub },
      { path: '/docs', name: ROUTES.DOCS_LIBRARY, component: Stub },
    ],
  })
}

async function mountAt(path: string) {
  const router = buildRouter()
  await router.push(path)
  await router.isReady()
  const wrapper = mount({ template: '<RouterView />' }, { global: { plugins: [router] } })
  await flushPromises()
  return { router, wrapper }
}

describe('ShareLinkPage', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.clearAllMocks()
  })

  it('redeems the token from the fragment and opens the document', async () => {
    vi.mocked(redeemShareLink).mockResolvedValue({ documentId: 'doc-9' })
    const { router } = await mountAt('/share-link#dsl_abc%2Fdef')
    expect(redeemShareLink).toHaveBeenCalledWith('dsl_abc/def')
    expect(router.currentRoute.value.name).toBe(ROUTES.DOC_WORKSPACE)
    expect(router.currentRoute.value.params.id).toBe('doc-9')
  })

  it('shows one message for unknown, expired or revoked links and drops the token', async () => {
    vi.mocked(redeemShareLink).mockRejectedValue(new ApiError(404, 'Share link not found'))
    const { router, wrapper } = await mountAt('/share-link#dsl_dead')
    const error = wrapper.find('[data-e2e="share-link-redeem-error"]')
    expect(error.text()).toContain('invalide, a expiré ou a été révoqué')
    expect(router.currentRoute.value.hash).toBe('')
  })

  it('reports rate limiting and a missing token without calling the API', async () => {
    vi.mocked(redeemShareLink).mockRejectedValue(new ApiError(429, 'slow down'))
    const limited = await mountAt('/share-link#dsl_x')
    expect(limited.wrapper.text()).toContain('Trop de tentatives')

    vi.clearAllMocks()
    const empty = await mountAt('/share-link')
    expect(redeemShareLink).not.toHaveBeenCalled()
    expect(empty.wrapper.find('[data-e2e="share-link-redeem-error"]').exists()).toBe(true)
  })
})
