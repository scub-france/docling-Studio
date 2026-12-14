// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { describe, expect, it, vi } from 'vitest'
import CloseButton from './CloseButton.vue'
import { CloseIcon } from './icons'

describe('CloseIcon', () => {
  it('draws the cross as a decorative stroke icon', () => {
    const svg = mount(CloseIcon).get('svg')

    expect(svg.classes()).toContain('ui-icon')
    expect(svg.attributes('viewBox')).toBe('0 0 24 24')
    expect(svg.attributes('aria-hidden')).toBe('true')
    expect(svg.get('path').attributes('d')).toBe('M6 6l12 12M18 6L6 18')
  })

  it('takes the size and stroke modifiers of its call site', () => {
    const svg = mount(CloseIcon, { attrs: { class: 'ui-icon--14 ui-icon--thin' } }).get('svg')

    expect(svg.classes()).toEqual(['ui-icon', 'ui-icon--14', 'ui-icon--thin'])
  })
})

describe('CloseButton', () => {
  it('is a plain button named by its label, with no text of its own', () => {
    const button = mount(CloseButton, { props: { label: 'Close the panel' } }).get('button')

    expect(button.attributes('type')).toBe('button')
    expect(button.attributes('aria-label')).toBe('Close the panel')
    expect(button.text()).toBe('')
  })

  it('is a small ghost button with a 15 px cross by default', () => {
    const wrapper = mount(CloseButton, { props: { label: 'Close' } })

    expect(wrapper.get('button').classes()).toEqual([
      'ui-btn',
      'ui-btn--ghost',
      'ui-btn--icon',
      'ui-btn--sm',
    ])
    expect(wrapper.get('svg').classes()).toEqual(['ui-icon', 'ui-icon--regular', 'ui-icon--15'])
  })

  it('is a glass button with a 14 px cross on a floating glass bar', () => {
    const wrapper = mount(CloseButton, { props: { label: 'Close', variant: 'glass' } })

    expect(wrapper.get('button').classes()).toEqual(['ui-glass__btn', 'ui-glass__btn--icon'])
    expect(wrapper.get('svg').classes()).toEqual(['ui-icon', 'ui-icon--regular', 'ui-icon--14'])
  })

  it('draws the cross at the size of the other icons of a glass bar when asked', () => {
    const wrapper = mount(CloseButton, { props: { label: 'Close', variant: 'glass', size: 15 } })

    expect(wrapper.get('button').classes()).toEqual(['ui-glass__btn', 'ui-glass__btn--icon'])
    expect(wrapper.get('svg').classes()).toEqual(['ui-icon', 'ui-icon--regular', 'ui-icon--15'])
  })

  it('passes the hook, title, extra class and click of its call site to the button', async () => {
    const onClick = vi.fn()
    const wrapper = mount(CloseButton, {
      props: { label: 'Close' },
      attrs: {
        'data-e2e': 'drawer-close',
        title: 'Close',
        class: 'table-modal-close',
        onClick,
      },
    })
    const button = wrapper.get('[data-e2e="drawer-close"]')

    expect(button.element.tagName).toBe('BUTTON')
    expect(button.attributes('title')).toBe('Close')
    expect(button.classes()).toContain('table-modal-close')
    await button.trigger('click')
    expect(onClick).toHaveBeenCalledTimes(1)
  })
})
