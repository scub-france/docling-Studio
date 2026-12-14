import { ref } from 'vue'

/**
 * A hidden file input opened by a button. Bind `input` as the template ref of
 * the `<input type="file" hidden>`, call `open` from the button, and read the
 * picked files with `takeFiles` in its change handler.
 */
export function useFilePicker() {
  const input = ref<HTMLInputElement | null>(null)

  function open(): void {
    input.value?.click()
  }

  return { input, open, takeFiles }
}

/**
 * The files of a change event. The input is emptied at once: picking the
 * same file again must fire `change` again.
 */
export function takeFiles(event: Event): File[] {
  const target = event.target as HTMLInputElement
  const files = target.files ? [...target.files] : []
  target.value = ''
  return files
}
