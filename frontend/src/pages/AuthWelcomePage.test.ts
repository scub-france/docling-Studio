// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { flushPromises, mount } from '@vue/test-utils'
import axe from 'axe-core'
import { useAuthStore } from '@/features/auth'
import { appLocale } from '@/shared/appConfig'
import AuthWelcomePage from './AuthWelcomePage.vue'

describe('AuthWelcomePage', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
  })

  afterEach(() => {
    document.body.innerHTML = ''
    appLocale.value = 'fr'
  })

  it('renders localized welcome copy, HomeScene, and triggers login on click', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.initialized = true
    authStore.principal = null
    const loginSpy = vi.spyOn(authStore, 'login').mockResolvedValue(undefined)

    const wrapper = mount(AuthWelcomePage, { attachTo: document.body })

    expect(wrapper.get('h1').text()).toBe('Welcome to Docling Studio.')
    expect(wrapper.find('[data-e2e="auth-signin-btn"]').text()).toBe('Sign in')
    expect(wrapper.find('.scene').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="auth-welcome-error"]').exists()).toBe(false)

    const axeResults = await axe.run(wrapper.element, {
      rules: { 'color-contrast': { enabled: false } },
    })
    expect(axeResults.violations).toEqual([])

    await wrapper.get('[data-e2e="auth-signin-btn"]').trigger('click')
    await flushPromises()
    expect(loginSpy).toHaveBeenCalledTimes(1)
    wrapper.unmount()
  })

  it('renders an alert when authStore.error is present', async () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.initialized = true
    authStore.principal = null
    authStore.error = 'Identity provider unreachable'

    const wrapper = mount(AuthWelcomePage, { attachTo: document.body })
    const alert = wrapper.get('[data-e2e="auth-welcome-error"]')
    expect(alert.attributes('role')).toBe('alert')
    expect(alert.text()).toContain('Identity provider unreachable')
    wrapper.unmount()
  })
})
