// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { appLocale } from '@/shared/appConfig'
import { ROUTES } from '@/shared/routing/names'
import { STORAGE_KEYS } from '@/shared/storage/keys'
import { useAuthStore } from '@/features/auth'
import { useFeatureFlagStore } from '@/features/feature-flags'
import AppSidebar from './AppSidebar.vue'

function buildRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: ROUTES.HOME, component: { template: '<div />' } },
      { path: '/docs', name: ROUTES.DOCS_LIBRARY, component: { template: '<div />' } },
      { path: '/analyses', name: ROUTES.ANALYSIS_LIBRARY, component: { template: '<div />' } },
      { path: '/drive', name: ROUTES.GOOGLE_DRIVE, component: { template: '<div />' } },
      { path: '/runs', name: ROUTES.RUNS, component: { template: '<div />' } },
      { path: '/settings', name: ROUTES.SETTINGS, component: { template: '<div />' } },
      { path: '/feature-flags', name: ROUTES.FEATURE_FLAGS, component: { template: '<div />' } },
    ],
  })
}

describe('AppSidebar', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    appLocale.value = 'en'
    const store = new Map<string, string>()
    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      writable: true,
      value: {
        getItem: (key: string) => store.get(key) ?? null,
        setItem: (key: string, value: string) => store.set(key, value),
        removeItem: (key: string) => store.delete(key),
        clear: () => store.clear(),
      },
    })
    Object.defineProperty(window, 'innerWidth', {
      configurable: true,
      writable: true,
      value: 1280,
    })
  })

  it('switches between separated 0.7.3 tabs (Google Drive below Analyses) and unified 0.7.4 tabs via docsStrategy', async () => {
    const authStore = useAuthStore()
    authStore.principal = { userId: 'alice', orgId: 'org-alpha', roles: ['admin'] }

    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.ragPipelineEnabled = true
    flagStore.googleDriveEnabled = true
    flagStore.docsStrategy = 'unified'

    const router = buildRouter()
    await router.push('/docs')
    await router.isReady()

    const wrapper = mount(AppSidebar, {
      global: { plugins: [router] },
    })

    const keysUnified = wrapper.findAll('[data-e2e^="nav-"]').map((el) => el.attributes('data-e2e'))
    expect(keysUnified).not.toContain('nav-analyses')
    expect(keysUnified.indexOf('nav-docs')).toBeLessThan(keysUnified.indexOf('nav-google-drive'))

    flagStore.docsStrategy = 'separated'
    await wrapper.vm.$nextTick()

    const keysSeparated = wrapper
      .findAll('[data-e2e^="nav-"]')
      .map((el) => el.attributes('data-e2e'))
    expect(keysSeparated).toContain('nav-analyses')
    expect(keysSeparated.indexOf('nav-analyses')).toBeLessThan(
      keysSeparated.indexOf('nav-google-drive'),
    )
  })

  it('supports desktop drag resizing and snap-to-collapse while preserving preferred width', async () => {
    const router = buildRouter()
    await router.push('/docs')
    await router.isReady()

    const wrapper = mount(AppSidebar, {
      props: { open: true },
      global: { plugins: [router] },
    })

    const handle = wrapper.find('[data-e2e="sidebar-drag-handle"]')
    await handle.trigger('pointerdown', { button: 0, clientX: 240, pointerType: 'mouse' })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 310 }))
    window.dispatchEvent(new MouseEvent('pointerup', { clientX: 310 }))
    await wrapper.vm.$nextTick()

    expect(wrapper.find('[data-e2e="sidebar"]').attributes('style')).toContain('width: 310px')
    expect(window.localStorage.getItem(STORAGE_KEYS.sidebarWidth)).toBe('310')

    await handle.trigger('pointerdown', { button: 0, clientX: 310, pointerType: 'mouse' })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 40 }))
    window.dispatchEvent(new MouseEvent('pointerup', { clientX: 40 }))
    await wrapper.vm.$nextTick()

    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([false])
    expect(window.localStorage.getItem(STORAGE_KEYS.sidebarWidth)).toBe('310')
  })

  it('supports mobile edge-drag to open and swipe-left to close', async () => {
    Object.defineProperty(window, 'innerWidth', {
      configurable: true,
      writable: true,
      value: 390,
    })

    const router = buildRouter()
    await router.push('/docs')
    await router.isReady()

    const wrapper = mount(AppSidebar, {
      props: { open: false },
      global: { plugins: [router] },
    })

    const edgeZone = wrapper.find('[data-e2e="sidebar-edge-zone"]')
    expect(edgeZone.exists()).toBe(true)

    await edgeZone.trigger('pointerdown', {
      button: 0,
      clientX: 4,
      clientY: 200,
      pointerType: 'touch',
    })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 180, clientY: 202 }))
    window.dispatchEvent(new MouseEvent('pointerup', { clientX: 180, clientY: 202 }))
    await wrapper.vm.$nextTick()

    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([true])

    await wrapper.setProps({ open: true })
    await wrapper.find('.sidebar-content').trigger('pointerdown', {
      button: 0,
      clientX: 220,
      clientY: 200,
      pointerType: 'touch',
    })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 40, clientY: 204 }))
    window.dispatchEvent(new MouseEvent('pointerup', { clientX: 40, clientY: 204 }))
    await wrapper.vm.$nextTick()

    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([false])
  })
})
