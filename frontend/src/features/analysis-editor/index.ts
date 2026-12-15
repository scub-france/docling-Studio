export { useAnalysisEditorStore } from './store'
export { default as AnalysisEditorToolbar } from './ui/AnalysisEditorToolbar.vue'
export { default as AnalysisWorkspace } from './ui/AnalysisWorkspace.vue'
export { default as AnalysisScene } from './scene/AnalysisScene.vue'
export type {
  SceneBarProps,
  SceneConfidence,
  SceneElement,
  ScenePageReviews,
  SceneQuote,
  SceneVeil,
  SceneView,
} from './scene/types'
// What a read-only scene is fed with outside the analysis page (Chat, #492).
export { buildReadElements } from './readElements'
export { ZOOM_LEVELS, computePageBox } from './editorView'
export * from './types'
