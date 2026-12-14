// Solid 20px icons drawn on several screens. Each renders one <svg> root, so
// the call site's class, size and data-e2e attributes fall through to it and
// the caller's scoped styles still reach it.
export { default as DocumentIcon } from './DocumentIcon.vue'
export { default as ChevronRightIcon } from './ChevronRightIcon.vue'
export { default as UploadIcon } from './UploadIcon.vue'
export { default as CheckIcon } from './CheckIcon.vue'
export { default as TrashIcon } from './TrashIcon.vue'

// The close cross, a stroke icon: `.ui-icon` (16 px, stroke 2.2) unless the
// call site adds a size or stroke modifier, or its own class.
export { default as CloseIcon } from './CloseIcon.vue'
