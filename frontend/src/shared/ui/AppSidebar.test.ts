// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { appLocale } from '@/shared/appConfig'
import { ROUTES } from '@/shared/routing/names'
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
  })

  it('switches between separated 0.7.3 tabs (Google Drive below Analyses) and unified 0.7.4 tabs via unifiedDocsView', async () => {
    const authStore = useAuthStore()
    authStore.principal = { userId: 'alice', orgId: 'org-alpha', roles: ['admin'] }

    const flagStore = useFeatureFlagStore()
    flagStore.loaded = true
    flagStore.ragPipelineEnabled = true
    flagStore.googleDriveEnabled = true
    flagStore.unifiedDocsViewEnabled = true

    const router = buildRouter()
    await router.push('/docs')
    await router.isReady()

    const wrapper = mount(AppSidebar, {
      global: { plugins: [router] },
    })

    const keysUnified = wrapper.findAll('[data-e2e^="nav-"]').map((el) => el.attributes('data-e2e'))
    expect(keysUnified).not.toContain('nav-analyses')
    expect(keysUnified.indexOf('nav-docs')).toBeLessThan(keysUnified.indexOf('nav-google-drive'))

    flagStore.unifiedDocsViewEnabled = false
    await wrapper.vm.$nextTick()

    const keysSeparated = wrapper
      .findAll('[data-e2e^="nav-"]')
      .map((el) => el.attributes('data-e2e'))
    expect(keysSeparated).toContain('nav-analyses')
    expect(keysSeparated.indexOf('nav-analyses')).toBeLessThan(
      keysSeparated.indexOf('nav-google-drive'),
    )
  })
})
