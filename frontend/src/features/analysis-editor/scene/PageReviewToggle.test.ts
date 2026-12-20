// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount } from '@vue/test-utils'

import { useAuthStore } from '@/features/auth'
import PageReviewToggle from './PageReviewToggle.vue'
import SceneDock from './SceneDock.vue'
import { reviewMarkOf, type ScenePageReviews } from './types'

function reviews(overrides: Partial<ScenePageReviews> = {}): ScenePageReviews {
  return {
    statuses: new Map([
      [1, 'verified'],
      [2, 'modified'],
    ]),
    unsaved: new Set(),
    busy: new Set(),
    ...overrides,
  }
}

const mountToggle = (state: ScenePageReviews, pageNumber: number) =>
  mount(PageReviewToggle, { props: { reviews: state, pageNumber } })

describe('reviewMarkOf', () => {
  it('reads the mark of a page, or todo when it has none', () => {
    expect(reviewMarkOf(reviews(), 1)).toBe('verified')
    expect(reviewMarkOf(reviews(), 2)).toBe('modified')
    expect(reviewMarkOf(reviews(), 3)).toBe('todo')
  })

  it('reads a verified page with unsaved edits as modified, a page with no mark as todo', () => {
    const state = reviews({ unsaved: new Set([1, 3]) })
    expect(reviewMarkOf(state, 1)).toBe('modified')
    expect(reviewMarkOf(state, 3)).toBe('todo')
  })
})

describe('PageReviewToggle', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it.each([
    [1, 'verified', 'true'],
    [2, 'modified', 'false'],
    [3, 'todo', 'false'],
  ])('shows page %i as %s', (pageNumber, mark, pressed) => {
    const button = mountToggle(reviews(), pageNumber).get('button')

    expect(button.attributes('data-review')).toBe(mark)
    expect(button.attributes('aria-pressed')).toBe(pressed)
    expect(button.attributes('data-page-number')).toBe(String(pageNumber))
    expect(button.attributes('disabled')).toBeUndefined()
  })

  it('asks to toggle its page', async () => {
    const wrapper = mountToggle(reviews(), 3)

    await wrapper.get('button').trigger('click')

    expect(wrapper.emitted('toggle')).toHaveLength(1)
  })

  it('waits while its mark is written', () => {
    const button = mountToggle(reviews({ busy: new Set([3]) }), 3).get('button')

    expect(button.attributes('disabled')).toBeDefined()
  })

  it('cannot verify a page that holds unsaved edits, and says why', () => {
    const waiting = mountToggle(reviews({ unsaved: new Set([3]) }), 3).get('button')
    const free = mountToggle(reviews(), 3).get('button')

    expect(waiting.attributes('disabled')).toBeDefined()
    expect(waiting.attributes('title')).not.toBe(free.attributes('title'))
  })

  it('disables toggle and ignores clicks when lacking document:write', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }

    const wrapper = mountToggle(reviews(), 3)
    const button = wrapper.get('button')
    expect(button.attributes('disabled')).toBeDefined()
    await button.trigger('click')
    expect(wrapper.emitted('toggle')).toBeUndefined()
  })

  it('respects explicit per-document canEdit prop override', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read'],
    }

    const unlocked = mount(PageReviewToggle, {
      props: { reviews: reviews(), pageNumber: 3, canEdit: true },
    })
    expect(unlocked.get('button').attributes('disabled')).toBeUndefined()
    await unlocked.get('button').trigger('click')
    expect(unlocked.emitted('toggle')).toHaveLength(1)

    authStore.principal = {
      userId: 'usr_editor',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write'],
    }
    const capped = mount(PageReviewToggle, {
      props: { reviews: reviews(), pageNumber: 3, canEdit: false },
    })
    expect(capped.get('button').attributes('disabled')).toBeDefined()
    await capped.get('button').trigger('click')
    expect(capped.emitted('toggle')).toBeUndefined()
  })

  it('appends verifier name to the verified tooltip only when present', () => {
    const withAuthor = mountToggle(
      reviews({
        verifiedBy: new Map([
          [1, { verifiedByUserId: 'usr_alice', verifiedByName: 'Alice Admin' }],
          [2, { verifiedByUserId: 'usr_alice', verifiedByName: 'Alice Admin' }],
        ]),
      }),
      1,
    ).get('button')
    const withoutAuthor = mountToggle(reviews(), 1).get('button')
    const modified = mountToggle(
      reviews({
        verifiedBy: new Map([
          [2, { verifiedByUserId: 'usr_alice', verifiedByName: 'Alice Admin' }],
        ]),
      }),
      2,
    ).get('button')

    expect(withAuthor.attributes('title')).toBe(
      `${withoutAuthor.attributes('title')} · Alice Admin`,
    )
    expect(withoutAuthor.attributes('title')).not.toContain('·')
    expect(modified.attributes('title')).not.toContain('Alice Admin')
  })
})

describe('SceneDock review tooltip attribution', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  function mountDock(overrides: Record<string, unknown> = {}) {
    return mount(SceneDock, {
      props: {
        pageIndex: 0,
        pageCount: 2,
        zoom: 100,
        hasStructure: false,
        view: 'page' as const,
        readingLine: false,
        showBlocks: false,
        structureOpen: false,
        legendOpen: false,
        reviewMark: 'verified' as const,
        ...overrides,
      },
    })
  }

  it('appends verifiedByName to verified dock tooltip only when provided', () => {
    const withAuthor = mountDock({ reviewVerifiedByName: 'Alice Admin' }).get(
      '[data-e2e="analysis-page-review-toggle"]',
    )
    const withoutAuthor = mountDock({ reviewVerifiedByName: null }).get(
      '[data-e2e="analysis-page-review-toggle"]',
    )
    const modified = mountDock({
      reviewMark: 'modified',
      reviewVerifiedByName: 'Alice Admin',
    }).get('[data-e2e="analysis-page-review-toggle"]')

    expect(withAuthor.attributes('title')).toBe(
      `${withoutAuthor.attributes('title')} · Alice Admin`,
    )
    expect(withoutAuthor.attributes('title')).not.toContain('·')
    expect(modified.attributes('title')).not.toContain('Alice Admin')
  })

  it('respects explicit per-document canEdit override on SceneDock review toggle', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read'],
    }

    const unlocked = mountDock({ canEdit: true })
    const btn = unlocked.get('[data-e2e="analysis-page-review-toggle"]')
    expect(btn.attributes('disabled')).toBeUndefined()
    await btn.trigger('click')
    expect(unlocked.emitted('toggle-review')).toHaveLength(1)

    authStore.principal = {
      userId: 'usr_editor',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write'],
    }
    const capped = mountDock({ canEdit: false })
    const cappedBtn = capped.get('[data-e2e="analysis-page-review-toggle"]')
    expect(cappedBtn.attributes('disabled')).toBeDefined()
    await cappedBtn.trigger('click')
    expect(capped.emitted('toggle-review')).toBeUndefined()
  })
})
