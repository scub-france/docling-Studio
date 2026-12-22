// @vitest-environment jsdom
import { flushPromises, mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { describe, expect, it, beforeEach } from 'vitest'
import { createMemoryHistory, createRouter } from 'vue-router'
import AppTopNav from './AppTopNav.vue'
import { ROUTES } from '../routing/names'

const Blank = { template: '<div />' }

async function mountAt(path: string) {
  const router = createRouter({
    history: createMemoryHistory(),
    routes: [
      { path: '/', component: Blank },
      { path: '/docs', name: ROUTES.DOCS_LIBRARY, component: Blank },
      { path: '/analyses/:id', component: Blank },
      { path: '/settings', name: ROUTES.SETTINGS, component: Blank },
    ],
  })
  await router.push(path)
  const wrapper = mount(AppTopNav, { global: { plugins: [router] } })
  await flushPromises()
  return wrapper
}

describe('AppTopNav', () => {
  beforeEach(() => setActivePinia(createPinia()))

  it('shows Documents, then Settings, then the version, last', async () => {
    const wrapper = await mountAt('/')
    const hooks = wrapper
      .findAll('[data-e2e]')
      .map((el) => el.attributes('data-e2e'))
      .filter((hook) => hook !== 'topnav')
    expect(hooks).toEqual(['nav-docs', 'nav-settings', 'app-version'])
  })

  it('names Documents in words and Settings by its gear alone', async () => {
    const wrapper = await mountAt('/')
    expect(wrapper.get('[data-e2e=nav-docs]').text()).toBe('Documents')
    const settings = wrapper.get('[data-e2e=nav-settings]')
    expect(settings.text()).toBe('')
    expect(settings.attributes('aria-label')).toBe('Paramètres')
    expect(settings.attributes('title')).toBe('Paramètres')
  })

  it('lights Documents on an analysis, and nothing on the home page', async () => {
    const onAnalysis = await mountAt('/analyses/a1')
    expect(onAnalysis.get('[data-e2e=nav-docs]').classes()).toContain('active')
    expect(onAnalysis.get('[data-e2e=nav-settings]').classes()).not.toContain('active')

    const onHome = await mountAt('/')
    expect(onHome.findAll('.active')).toHaveLength(0)
  })
})
