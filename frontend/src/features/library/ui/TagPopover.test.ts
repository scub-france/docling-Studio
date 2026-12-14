// @vitest-environment jsdom
import { describe, expect, it } from 'vitest'
import { mount, type VueWrapper } from '@vue/test-utils'

import type { TagCount } from '../tags'
import TagPopover from './TagPopover.vue'

const TAGS: TagCount[] = [
  { key: 'annexes', label: 'Annexes', count: 1 },
  { key: 'contrats', label: 'Contrâts', count: 3 },
]

const hook = (name: string) => `[data-e2e="${name}"]`

function mountPopover(carried: string[] = [], tags: TagCount[] = TAGS): VueWrapper {
  return mount(TagPopover, { props: { tags, carried }, attachTo: document.body })
}

const offered = (wrapper: VueWrapper) =>
  wrapper.findAll(hook('tag-popover-option')).map((option) => option.attributes('data-tag'))

describe('TagPopover', () => {
  it('opens on the name field, with every tag and its count', () => {
    const wrapper = mountPopover()

    expect(document.activeElement).toBe(wrapper.get(hook('tag-popover-input')).element)
    expect(offered(wrapper)).toEqual(['Annexes', 'Contrâts'])
    expect(wrapper.findAll(hook('tag-popover-option')).map((option) => option.text())).toEqual([
      'Annexes1',
      'Contrâts3',
    ])
    wrapper.unmount()
  })

  it('filters the tags as the name is typed, whatever the case and accents', async () => {
    const wrapper = mountPopover()

    await wrapper.get(hook('tag-popover-input')).setValue('CONTRATS')

    expect(offered(wrapper)).toEqual(['Contrâts'])
    wrapper.unmount()
  })

  it('puts on the tag picked', async () => {
    const wrapper = mountPopover()

    await wrapper.get(`${hook('tag-popover-option')}[data-tag="Annexes"]`).trigger('click')

    expect(wrapper.emitted('tag')).toEqual([['Annexes']])
    wrapper.unmount()
  })

  it('offers the typed text first as a new tag, and Enter takes it', async () => {
    const wrapper = mountPopover()
    const input = wrapper.get(hook('tag-popover-input'))

    await input.setValue('  Ann ')
    expect(offered(wrapper)).toEqual(['Ann', 'Annexes'])
    expect(wrapper.get(hook('tag-popover-option')).text()).toBe('Créer « Ann »')
    await input.trigger('keydown', { key: 'Enter' })

    expect(wrapper.emitted('tag')).toEqual([['Ann']])
    wrapper.unmount()
  })

  it('takes the existing tag on Enter when the name typed is its own', async () => {
    const wrapper = mountPopover()
    const input = wrapper.get(hook('tag-popover-input'))

    await input.setValue('contrats')
    await input.trigger('keydown', { key: 'Enter' })

    expect(wrapper.emitted('tag')).toEqual([['Contrâts']])
    wrapper.unmount()
  })

  it('does nothing on Enter while there is nothing to take', async () => {
    const wrapper = mountPopover([], [])

    await wrapper.get(hook('tag-popover-input')).trigger('keydown', { key: 'Enter' })

    expect(wrapper.emitted('tag')).toBeUndefined()
    expect(wrapper.findAll(hook('tag-popover-option'))).toHaveLength(0)
    wrapper.unmount()
  })

  it('does not take a name longer than the server does', () => {
    const wrapper = mountPopover()

    expect(wrapper.get(hook('tag-popover-input')).attributes('maxlength')).toBe('40')
    wrapper.unmount()
  })

  it('offers to take off only the tags the selection carries', async () => {
    const wrapper = mountPopover(['Contrâts'])

    const removable = wrapper.findAll(hook('tag-popover-remove'))
    expect(removable.map((button) => button.attributes('data-tag'))).toEqual(['Contrâts'])
    await removable[0].trigger('click')

    expect(wrapper.emitted('untag')).toEqual([['Contrâts']])
    expect(wrapper.emitted('tag')).toBeUndefined()
    wrapper.unmount()
  })

  it('asks to be closed on Escape', async () => {
    const wrapper = mountPopover()

    await wrapper.get(hook('tag-popover-input')).trigger('keydown', { key: 'Escape' })

    expect(wrapper.emitted('close')).toHaveLength(1)
    wrapper.unmount()
  })
})
