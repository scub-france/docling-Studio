import { onBeforeUnmount, ref, watch, type Ref } from 'vue'
import { apiFetchResponse } from './http'

/**
 * An `object:` URL for an API resource that needs the Bearer token.
 *
 * `<img src="/api/…">` cannot send an `Authorization` header, so once the API
 * requires authentication the image is fetched with the token and handed to
 * the element as a blob URL instead — never with the token in the query
 * string. The previous URL is revoked whenever the source changes and on
 * unmount; a response for a source that changed meanwhile is dropped.
 */
export function useAuthorizedObjectUrl(source: Ref<string | undefined>) {
  const objectUrl = ref<string | undefined>(undefined)
  const failed = ref(false)
  let generation = 0

  function release() {
    if (objectUrl.value) URL.revokeObjectURL(objectUrl.value)
    objectUrl.value = undefined
  }

  async function load(url: string | undefined) {
    const current = ++generation
    release()
    failed.value = false
    if (!url) return
    try {
      const response = await apiFetchResponse(url)
      if (!response.ok) throw new Error(`API error: ${response.status}`)
      const blob = await response.blob()
      if (current !== generation) return
      objectUrl.value = URL.createObjectURL(blob)
    } catch {
      if (current === generation) failed.value = true
    }
  }

  watch(source, (url) => void load(url), { immediate: true })
  onBeforeUnmount(() => {
    generation += 1
    release()
  })

  return { objectUrl, failed }
}
