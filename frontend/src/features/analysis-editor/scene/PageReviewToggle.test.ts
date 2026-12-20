// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount } from '@vue/test-utils'

import { useAuthStore } from '@/features/auth'
import PageReviewToggle from './PageReviewToggle.vue'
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
})
