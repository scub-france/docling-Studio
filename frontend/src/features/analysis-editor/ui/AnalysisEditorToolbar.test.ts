// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { mount } from '@vue/test-utils'
import { useAuthStore } from '@/features/auth'
import { useAnalysisEditorStore } from '../store'
import AnalysisEditorToolbar from './AnalysisEditorToolbar.vue'

const hook = (name: string) => `[data-e2e="${name}"]`

describe('AnalysisEditorToolbar', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
  })

  it('shows undo, redo, discard, and save in disabled auth mode when edits are pending', () => {
    const editorStore = useAnalysisEditorStore()
    editorStore.pendingCommands = [{ type: 'replaceText', elementId: 'e1', text: 'Updated' }]

    const wrapper = mount(AnalysisEditorToolbar, { props: { historyOpen: false } })

    expect(wrapper.find(hook('analysis-editor-undo')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-redo')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-history')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-discard')).exists()).toBe(true)
    expect(wrapper.find(hook('analysis-editor-save')).exists()).toBe(true)
  })

  it('hides mutating save/discard/undo/redo controls when lacking document:write', () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }
    const editorStore = useAnalysisEditorStore()
    editorStore.pendingCommands = [{ type: 'replaceText', elementId: 'e1', text: 'Updated' }]

    const wrapper = mount(AnalysisEditorToolbar, { props: { historyOpen: false } })

    expect(wrapper.find(hook('analysis-editor-undo')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-redo')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-discard')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-save')).exists()).toBe(false)
    expect(wrapper.find(hook('analysis-editor-history')).exists()).toBe(true)
  })

  it('respects explicit per-document canEdit prop override', () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read'],
    }
    const editorStore = useAnalysisEditorStore()
    editorStore.pendingCommands = [{ type: 'replaceText', elementId: 'e1', text: 'Updated' }]

    const unlocked = mount(AnalysisEditorToolbar, {
      props: { historyOpen: false, canEdit: true },
    })
    expect(unlocked.find(hook('analysis-editor-undo')).exists()).toBe(true)
    expect(unlocked.find(hook('analysis-editor-save')).exists()).toBe(true)

    authStore.principal = {
      userId: 'usr_editor',
      orgId: 'org-alpha',
      roles: ['editor'],
      permissions: ['document:read', 'document:write'],
    }
    const capped = mount(AnalysisEditorToolbar, {
      props: { historyOpen: false, canEdit: false },
    })
    expect(capped.find(hook('analysis-editor-undo')).exists()).toBe(false)
    expect(capped.find(hook('analysis-editor-save')).exists()).toBe(false)
  })
})
