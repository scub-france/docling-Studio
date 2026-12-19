// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import { appLocale } from '@/shared/appConfig'
import { ROUTES } from '@/shared/routing/names'
import { STORAGE_KEYS } from '@/shared/storage/keys'
import AppSidebar from './AppSidebar.vue'

function buildRouter() {
  return createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', name: ROUTES.HOME, component: { template: '<div />' } },
      { path: '/docs', name: ROUTES.DOCS_LIBRARY, component: { template: '<div />' } },
      { path: '/settings', name: ROUTES.SETTINGS, component: { template: '<div />' } },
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

  it('supports desktop drag resizing, snap-to-collapse to icon rail, and keyboard/double-click controls', async () => {
    const router = buildRouter()
    await router.push('/docs')
    await router.isReady()

    const wrapper = mount(AppSidebar, {
      props: { open: true },
      global: { plugins: [router] },
    })

    const aside = wrapper.find('[data-e2e="sidebar"]')
    const handle = wrapper.find('[data-e2e="sidebar-drag-handle"]')

    await handle.trigger('pointerdown', { button: 0, clientX: 240, pointerType: 'mouse' })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 310 }))
    window.dispatchEvent(new MouseEvent('pointerup', { clientX: 310 }))
    await wrapper.vm.$nextTick()

    expect(aside.attributes('style')).toContain('width: 310px')
    expect(window.localStorage.getItem(STORAGE_KEYS.sidebarWidth)).toBe('310')

    await handle.trigger('pointerdown', { button: 0, clientX: 310, pointerType: 'mouse' })
    window.dispatchEvent(new MouseEvent('pointermove', { clientX: 40 }))
    window.dispatchEvent(new MouseEvent('pointerup', { clientX: 40 }))
    await wrapper.vm.$nextTick()

    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([false])
    expect(window.localStorage.getItem(STORAGE_KEYS.sidebarWidth)).toBe('310')

    await wrapper.setProps({ open: false })
    expect(aside.attributes('style')).toContain('width: 56px')

    await handle.trigger('keydown', { key: 'ArrowRight' })
    expect(wrapper.emitted('update:open')?.at(-1)).toEqual([true])

    await wrapper.setProps({ open: true })
    await handle.trigger('keydown', { key: 'ArrowLeft' })
    expect(aside.attributes('style')).toContain('width: 294px')
    expect(window.localStorage.getItem(STORAGE_KEYS.sidebarWidth)).toBe('294')

    await handle.trigger('dblclick')
    expect(aside.attributes('style')).toContain('width: 240px')
    expect(window.localStorage.getItem(STORAGE_KEYS.sidebarWidth)).toBe('240')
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
