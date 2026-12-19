// @vitest-environment jsdom
/* eslint-disable vue/one-component-per-file */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import { flushPromises, mount } from '@vue/test-utils'
import { defineComponent, h } from 'vue'
import { useAuthStore } from '@/features/auth'
import { useFeatureFlagStore } from '@/features/feature-flags/store'
import { useSettingsStore } from '@/features/settings/store'
import { ROUTES } from '@/shared/routing/names'
import { appLocale } from '@/shared/appConfig'
import App from './App.vue'

function makeTestRouter(mountedSpy: ReturnType<typeof vi.fn>) {
  const ProtectedStub = defineComponent({
    name: 'ProtectedStub',
    setup() {
      mountedSpy()
      return () => h('div', { 'data-e2e': 'protected-route-view' }, 'Protected Content')
    },
  })
  const CallbackStub = defineComponent({
    name: 'CallbackStub',
    setup() {
      return () => h('div', { 'data-e2e': 'callback-stub' }, 'Callback')
    },
  })

  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: ROUTES.HOME, component: ProtectedStub },
      { path: '/docs', name: ROUTES.DOCS_LIBRARY, component: ProtectedStub },
      { path: '/settings', name: ROUTES.SETTINGS, component: ProtectedStub },
      { path: '/auth/callback', name: ROUTES.AUTH_CALLBACK, component: CallbackStub },
    ],
  })
}

describe('App unauthenticated auth gate', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'fr'
    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.ragPipelineEnabled = true
  })

  afterEach(() => {
    document.body.innerHTML = ''
    appLocale.value = 'fr'
  })

  it('hides sidebar and burger, shows AuthWelcomePage, and blocks protected routes when logged out', async () => {
    const mountedSpy = vi.fn()
    const router = makeTestRouter(mountedSpy)
    await router.push('/docs')
    await router.isReady()

    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.initialized = true
    authStore.principal = null

    const settingsStore = useSettingsStore()
    settingsStore.setLocale('fr')

    const wrapper = mount(App, {
      global: {
        plugins: [router],
        stubs: {
          AppSidebar: { template: '<aside data-e2e="sidebar">Sidebar</aside>' },
        },
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="sidebar"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="burger-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="auth-welcome-page"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="protected-route-view"]').exists()).toBe(false)
    expect(mountedSpy).not.toHaveBeenCalled()

    // Single primary Sign in CTA on the welcome gate (topbar AuthStatusControl is hidden).
    expect(wrapper.findAll('[data-e2e="auth-signin-btn"]')).toHaveLength(1)

    // Locale toggle switches FR <-> EN on the welcome gate.
    const localeBtn = wrapper.get('[data-e2e="topbar-locale-toggle"]')
    expect(localeBtn.text()).toBe('EN')
    await localeBtn.trigger('click')
    await flushPromises()
    expect(settingsStore.locale).toBe('en')
    expect(wrapper.get('h1').text()).toBe('Welcome to Docling Studio.')
    wrapper.unmount()
  })

  it('shows shell and protected route when authenticated, and resets to / on sign-out', async () => {
    const mountedSpy = vi.fn()
    const router = makeTestRouter(mountedSpy)
    await router.push('/settings')
    await router.isReady()

    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.initialized = true
    authStore.principal = {
      userId: 'usr-alice',
      orgId: 'org-1',
      roles: ['admin'],
      displayName: 'Alice Admin',
    }

    const wrapper = mount(App, {
      global: {
        plugins: [router],
        stubs: {
          AppSidebar: { template: '<aside data-e2e="sidebar">Sidebar</aside>' },
        },
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="sidebar"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="burger-btn"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="protected-route-view"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="auth-welcome-page"]').exists()).toBe(false)
    expect(mountedSpy).toHaveBeenCalledTimes(1)

    // Explicit sign-out resets route to "/" and hides shell behind welcome page.
    authStore.principal = null
    await flushPromises()

    expect(router.currentRoute.value.path).toBe('/')
    expect(wrapper.find('[data-e2e="sidebar"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="burger-btn"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="auth-welcome-page"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('renders full shell without welcome gate in disabled mode', async () => {
    const mountedSpy = vi.fn()
    const router = makeTestRouter(mountedSpy)
    await router.push('/')
    await router.isReady()

    const authStore = useAuthStore()
    authStore.mode = 'disabled'
    authStore.initialized = true
    authStore.principal = { userId: 'system', orgId: 'default', roles: [] }

    const wrapper = mount(App, {
      global: {
        plugins: [router],
        stubs: {
          AppSidebar: { template: '<aside data-e2e="sidebar">Sidebar</aside>' },
        },
      },
      attachTo: document.body,
    })
    await flushPromises()

    expect(wrapper.find('[data-e2e="sidebar"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="burger-btn"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="protected-route-view"]').exists()).toBe(true)
    expect(wrapper.find('[data-e2e="auth-welcome-page"]').exists()).toBe(false)
    expect(wrapper.find('[data-e2e="topbar-locale-toggle"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
