// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { useAuthStore } from '@/features/auth'
import type { Document } from '../../../shared/types'
import ImportButton from './ImportButton.vue'

vi.mock('../api', () => ({
  uploadDocument: vi.fn(),
  fetchDocuments: vi.fn(),
  deleteDocument: vi.fn(),
}))

import { uploadDocument } from '../api'
import { useDocumentStore } from '../store'

const pdf = (name: string) => new File(['%PDF'], name, { type: 'application/pdf' })
const doc = (id: string) => ({ id, filename: `${id}.pdf` }) as Document

function mountButton() {
  return mount(ImportButton, { props: { label: 'Import a document', hook: 'imp' } })
}

async function pickFiles(wrapper: ReturnType<typeof mountButton>, files: File[]) {
  const input = wrapper.get('[data-e2e=imp-input]').element as HTMLInputElement
  Object.defineProperty(input, 'files', { value: files, configurable: true })
  await wrapper.get('[data-e2e=imp-input]').trigger('change')
  await vi.waitFor(() =>
    expect(wrapper.get('[data-e2e=imp]').attributes('disabled')).toBeUndefined(),
  )
}

describe('ImportButton', () => {
  beforeEach(() => {
    setActivePinia(createPinia())
    vi.mocked(uploadDocument).mockReset()
  })

  it('opens the file picker, with no page between', async () => {
    const wrapper = mountButton()
    const input = wrapper.get('[data-e2e=imp-input]').element as HTMLInputElement
    const click = vi.spyOn(input, 'click').mockImplementation(() => {})

    await wrapper.get('[data-e2e=imp]').trigger('click')

    expect(click).toHaveBeenCalledOnce()
    expect(input.accept).toContain('.pdf')
    expect(input.multiple).toBe(true)
  })

  it('uploads the PDFs chosen one after the other, into the library', async () => {
    vi.mocked(uploadDocument).mockResolvedValueOnce(doc('a')).mockResolvedValueOnce(doc('b'))
    const wrapper = mountButton()

    await pickFiles(wrapper, [pdf('a.pdf'), pdf('b.pdf')])

    expect(uploadDocument).toHaveBeenCalledTimes(2)
    expect(wrapper.emitted('imported')?.[0][0]).toEqual([doc('a'), doc('b')])
    expect(useDocumentStore().documents.map((d) => d.id)).toEqual(['b', 'a'])
    expect(wrapper.find('[data-e2e=imp-message]').exists()).toBe(false)
  })

  it('says which file failed, and still imports the others', async () => {
    vi.mocked(uploadDocument)
      .mockRejectedValueOnce(new Error('Server error'))
      .mockResolvedValueOnce(doc('b'))
    const wrapper = mountButton()

    await pickFiles(wrapper, [pdf('a.pdf'), pdf('b.pdf')])

    const message = wrapper.get('[data-e2e=imp-message]')
    expect(message.attributes('role')).toBe('alert')
    expect(message.text()).toContain('a.pdf: Server error')
    expect(wrapper.emitted('imported')?.[0][0]).toEqual([doc('b')])
  })

  it('leaves out what is not a PDF, and says so', async () => {
    const wrapper = mountButton()

    await pickFiles(wrapper, [new File(['x'], 'notes.txt', { type: 'text/plain' })])

    expect(uploadDocument).not.toHaveBeenCalled()
    expect(wrapper.get('[data-e2e=imp-message]').text()).toBeTruthy()
    expect(wrapper.emitted('imported')).toBeUndefined()
  })

  it('hides the import button when the principal lacks document:write', () => {
    const authStore = useAuthStore()
    authStore.mode = 'oidc'
    authStore.principal = {
      userId: 'usr_viewer',
      orgId: 'org-alpha',
      roles: ['viewer'],
      permissions: ['document:read', 'store:read', 'settings:read'],
    }

    const wrapper = mountButton()
    expect(wrapper.find('[data-e2e=imp]').exists()).toBe(false)
  })
})
