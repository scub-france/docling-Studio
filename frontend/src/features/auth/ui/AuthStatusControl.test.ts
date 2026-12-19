// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import axe from 'axe-core'
import { registerAccessTokenProvider, type DevPersona } from '@/shared/auth'
import { AuthStatusControl, useAuthStore } from '../index'

const PERSONAS: DevPersona[] = [
  {
    id: 'alice',
    email: 'alice@alpha.example',
    displayName: 'Alice Admin',
    orgId: 'org-alpha',
    orgName: 'Alpha Org',
    roles: ['admin'],
  },
  {
    id: 'charlie',
    email: 'charlie@beta.example',
    displayName: 'Charlie Beta',
    orgId: 'org-beta',
    orgName: 'Beta Org',
    roles: ['viewer'],
  },
]

describe('AuthStatusControl', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    window.sessionStorage.clear()
    registerAccessTokenProvider(null)
  })

  afterEach(() => {
    registerAccessTokenProvider(null)
    document.body.innerHTML = ''
  })

  it('renders nothing before initialization or when mode is disabled', () => {
    const store = useAuthStore()
    const wrapper = mount(AuthStatusControl)
    expect(wrapper.find('[data-e2e="auth-status-control"]').exists()).toBe(false)

    store.mode = 'disabled'
    store.initialized = true
    store.principal = { userId: 'system', orgId: 'default', roles: [] }
    expect(wrapper.find('[data-e2e="auth-status-control"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('renders accessible persona switcher in fake-oidc mode and triggers switchPersona', async () => {
    const store = useAuthStore()
    store.mode = 'fake-oidc'
    store.initialized = true
    store.personas = PERSONAS
    store.principal = {
      userId: 'alice',
      orgId: 'org-alpha',
      roles: ['admin'],
      displayName: 'Alice Admin',
    }

    const switchSpy = vi.spyOn(store, 'switchPersona').mockImplementation(async (personaId) => {
      const next = PERSONAS.find((p) => p.id === personaId)
      if (next) {
        store.principal = {
          userId: next.id,
          orgId: next.orgId,
          roles: next.roles,
          displayName: next.displayName,
        }
      }
    })

    const wrapper = mount(AuthStatusControl, { attachTo: document.body })

    expect(wrapper.get('[data-e2e="auth-org-pill"]').text()).toBe('org-alpha')
    expect(wrapper.get('[data-e2e="auth-user-name"]').text()).toBe('Alice Admin')

    const select = wrapper.get('select[aria-label="Switch development persona"]')
    const options = select.findAll('option')
    expect(options.map((opt) => opt.text())).toEqual([
      'Alice Admin (org-alpha)',
      'Charlie Beta (org-beta)',
    ])
    expect((select.element as HTMLSelectElement).value).toBe('alice')

    const axeResults = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(axeResults.violations).toEqual([])

    await select.setValue('charlie')
    await flushPromises()

    expect(switchSpy).toHaveBeenCalledWith('charlie')
    expect(wrapper.get('[data-e2e="auth-org-pill"]').text()).toBe('org-beta')
    expect(wrapper.get('[data-e2e="auth-user-name"]').text()).toBe('Charlie Beta')
    wrapper.unmount()
  })

  it('falls back to userId when displayName is absent and renders Sign in / Sign out in oidc mode', async () => {
    const store = useAuthStore()
    store.mode = 'oidc'
    store.initialized = true
    store.principal = null

    const loginSpy = vi.spyOn(store, 'login').mockResolvedValue(undefined)
    const logoutSpy = vi.spyOn(store, 'logout').mockImplementation(async () => {
      store.principal = null
    })

    const wrapper = mount(AuthStatusControl, { attachTo: document.body })

    // Unauthenticated state
    const signInBtn = wrapper.get('[data-e2e="auth-signin-btn"]')
    expect(signInBtn.text()).toBe('Sign in')
    expect(wrapper.find('[data-e2e="auth-org-pill"]').exists()).toBe(false)

    const unauthAxe = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(unauthAxe.violations).toEqual([])

    await signInBtn.trigger('click')
    expect(loginSpy).toHaveBeenCalledTimes(1)

    // Authenticated state with userId fallback
    store.principal = {
      userId: 'sub-user-99',
      orgId: 'org-gamma',
      roles: ['member'],
      displayName: null,
    }
    await flushPromises()

    expect(wrapper.get('[data-e2e="auth-org-pill"]').text()).toBe('org-gamma')
    expect(wrapper.get('[data-e2e="auth-user-name"]').text()).toBe('sub-user-99')

    const signOutBtn = wrapper.get('[data-e2e="auth-signout-btn"]')
    expect(signOutBtn.text()).toBe('Sign out')

    const authAxe = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(authAxe.violations).toEqual([])

    await signOutBtn.trigger('click')
    await flushPromises()

    expect(logoutSpy).toHaveBeenCalledTimes(1)
    expect(wrapper.find('[data-e2e="auth-signin-btn"]').exists()).toBe(true)
    wrapper.unmount()
  })
})
