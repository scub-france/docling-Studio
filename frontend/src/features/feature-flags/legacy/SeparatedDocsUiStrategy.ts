import { ROUTES } from '@/shared/routing/names'
import type {
  AnalysisBackLink,
  AnalysisBackTargetInput,
  DocsUiStrategy,
  DocsUiStrategyKey,
} from '../docsUiStrategy'

/**
 * // REMOVE BY 1.0.0
 *
 * Legacy 0.7.3 layout strategy (`"separated"`): separate `Documents` and
 * `Analyses` sidebar tabs, inline analysis launch/import actions on `/docs`
 * rows, and minimal `/docs/:id` header. Retained only for the `ui.docs_strategy`
 * migration bridge and scheduled for removal in 1.0.0 once `"unified"` is sole
 * layout.
 */
export class SeparatedDocsUiStrategy implements DocsUiStrategy {
  readonly id: DocsUiStrategyKey = 'separated'
  readonly showSidebarAnalysesTab: boolean = true
  readonly showLibraryRowAnalysisActions: boolean = true
  readonly showLibraryRowImportAction: boolean = true
  readonly showWorkspaceAnalysisToolbar: boolean = false
  readonly showWorkspaceImportAction: boolean = false

  resolveAnalysisBackLink(_analysis: AnalysisBackTargetInput): AnalysisBackLink {
    return {
      to: { name: ROUTES.ANALYSIS_LIBRARY },
      labelKey: 'analyses.title',
    }
  }
}
