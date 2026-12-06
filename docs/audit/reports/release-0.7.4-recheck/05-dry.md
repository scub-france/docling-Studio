# Rapport d'audit : DRY (Don't Repeat Yourself)

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f) ; le merge est fait depuis : `release/0.7.4` @ `1f13b69`, arbre `58aded4`, identique à `dafaa9f` et au checkout local `34c3097` (vérifié par `git rev-parse`)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-validation/05-dry.md` (`efc0bc5`, 2026-11-19) : 100/100, 7/7, 0 CRIT / 0 MAJ / 14 MIN / 20 INFO, GO ; contrôle de non-régression `docs/audit/reports/release-0.7.4-plan90/non-regression-01-05-06-09.md` (`8dc0623`, 2026-11-20) : 100, aucun item ne bascule. Ré-audit « freeze » non commitée (non disponible) : MAJ sur 5.1 et 5.3, que #428 dit corriger.

> **Score 83 / 100. 6 / 7 items conformes (10 / 12 en poids). 0 CRIT, 1 MAJ, 0 MIN, 23 INFO. GO.**
> Les dix points de la ré-audit freeze (six en 5.1, quatre en 5.3) sont corrigés dans le code, sauf un, à moitié : `dd75d80`
> annonce « share the repeated icons, spinner… », mais seule l'animation `@keyframes spin` est partagée
> (12 → 1, `app/App.vue:302`). La règle du spinner (taille, anneau, couleur, animation) reste écrite
> dans **13** composants, dont une copie exacte de 8 lignes ×3. Avec trois autres blocs répétés 3 fois
> (copie dans le presse-papiers ×3, correspondance `AnalysisResponse` ×3, et le cœur du chunk stocké ×3
> ajouté par #381 après #428), **5.1 reste non conforme**. **5.3 redevient conforme** : une seule table de
> couleurs de nœuds, défauts des lecteurs d'environnement lus sur le champ (39 → 0 recopiés), bornes
> d'image MCP nommées, `AnalysisStatus.COMPLETED` dans la route d'ingestion. Les restes (7 défauts de
> settings recopiés dans d'autres couches, dont un ajouté par #428) sont des INFO.

---

## Méthode

Audit complet des 7 items sur l'arbre actuel, `document-parser/` (hors `.venv/`, `tests/`, `__pycache__/`) et `frontend/src/` (hors `*.test.*`, `__tests__/`). Lecture de `git show` des 12 commits de #428 et des 4 commits du plan qualité (`3072da2..34c3097`). Les deux arbres (`3072da2` et `HEAD`) ont été exportés par `git archive` dans le scratchpad pour les comparaisons avant / après. Outils écrits pour cet audit, sans import du projet (non versionnés) :

1. **Python, AST** : corps de fonctions normalisés (identifiants et constantes effacés) vus 2 fois ou plus ; fenêtres de 3 instructions consécutives (au moins 4 lignes, avec au moins un `if`/`for`/`with`/`try`/`return`/`raise`, imports exclus) vues 3 fois ou plus, normalisées et exactes.
2. **Fenêtres de lignes** : lignes significatives (sans blancs, accolades seules ni commentaires), fenêtres de 4 à 6 lignes vues à 3 sites ou plus, fusionnées en séries maximales ; sur `.ts`/`.vue` (CSS compris), `.py` et les deux cartes `.html`. Variante TS avec identifiants et littéraux effacés, sur les `<script>` seulement.
3. **Couleurs** : relevé de tous les hex, `rgb()`/`rgba()`, `white`/`black` hors commentaires, normalisés en (r, g, b, α), comparés aux 28 tokens de `app/App.vue` (deux thèmes) ; relevé des `var(--x)` non définis et des replis.
4. `grep`/`rg` ciblés : tracés SVG (`d="…"` et `d: '…'`), littéraux de défauts de settings, chaînes de statut, nombres de 3 chiffres et plus, messages d'erreur, commandes de la fiche.

**Exécuté** : `pytest tests/test_settings.py` (47 passés, `PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`), pour la règle « un champ non défini donne le défaut du dataclass ». **Non exécuté** : la suite complète, vitest, l'application.

Règles de comptage du brief, qui diffèrent de la référence : un item est conforme ou non. Les réserves que la référence classait « [MIN] » sous un item conforme sont ici des **[INFO]** ; les MIN ne comptent que les items de poids 1 non conformes (aucun ici). La baisse 14 → 0 MIN vient de là, pas du code.

Code déprécié pour 0.8.0 (CHANGELOG `[Unreleased]` > Deprecated « Chunking (#422) », et ingestion, stores, recherche de chunks, vue graphe) : dans le périmètre. Chaque écart qui le touche porte « (code déprécié, retiré en 0.8.0) ». Sont concernés ici : `domain/chunk_serialization.py`, les routes chunk/rechunk, `api/ingestion.py`, `infra/neo4j/`, `features/chunking/`, `features/ingestion/`, `pages/SearchPage.vue`, `features/analysis/ui/GraphView.vue`, `NodeDetailsPanel.vue`, `legendFilters.ts`, `graphColors.ts`.

---

## Score de compliance

| Metrique | Valeur |
|----------|--------|
| Items conformes | 6 / 7 (10 / 12 en poids) |
| Score | 83 / 100 |
| Ecarts CRITICAL | 0 |
| Ecarts MAJOR | 1 |
| Ecarts MINOR | 0 |
| Ecarts INFO | 23 |

Score = 10 / 12 × 100 = 83,3 → **83**. Item non conforme : 5.1 (poids 2).

**Lecture alternative, hors code déprécié** : **83**. Le MAJ tient sans le code déprécié : 9 des 13 règles de spinner, la copie dans le presse-papiers ×3 et la correspondance `AnalysisResponse` ×3 sont hors périmètre déprécié.

| # | Item | Poids | Conforme (référence → recheck) | Justification et mesures |
|---|------|-------|--------------------------------|--------------------------|
| 5.1 | Aucun bloc identique/quasi-identique 3+ fois | 2 | Oui → **Non** (freeze : Non) | Points freeze corrigés : `@keyframes spin` 12 → 1 ; tracés SVG dessinés 3 fois et plus 7 → 2 (une ligne et l'œil) ; 8 interrupteurs inline de `StudioPage.vue` → 8 `PipelineOptionToggle` ; `Query(alias="analysisId")` 7 → 1 annotation partagée (`api/deps.py:34`) ; `?analysisId=` front 6 → 1 helper (`shared/api/query.ts:5-7`) ; garde « analyse terminée / index de chunk » 3 → 1 (`services/analysis_service.py:229-246`) ; `ChunkResponse(` 3 → 2 (sources différentes). Restent : règle du spinner ×13 (copie exacte de 8 lignes ×3), copie dans le presse-papiers ×3, correspondance `AnalysisResponse` ×3, cœur du chunk stocké ×3 (nouveau, #381). Voir MAJ. |
| 5.2 | Types partagés centralisés | 2 | Oui → Oui | aucun `export interface/type` en double dans `frontend/src` (0 nom répété) ; 32 `Protocol`, tous dans `domain/ports.py` ; les objets valeur de #381 (`ChunkDiff`, `ChunkPushOutcome`, `ChunkPushEntry`, `ChunkPushPage`) dans `domain/value_objects.py:166-209`, comme les autres ; `ParseMemo` (`services/parse_loader.py:56`) est interne au service |
| 5.3 | Pas de magic numbers/strings éparpillés | 2 | Oui → **Oui** (freeze : Non) | Points freeze corrigés : une table de couleurs de nœuds (`features/analysis/graphColors.ts:14-33`), littéraux de la vue graphe 70 → 30 ; les lecteurs d'environnement ne répètent plus les 39 défauts (`infra/settings.py:250-283`, `os.environ.get` 39 → 11) ; `MIN_IMAGE_WIDTH`/`MAX_IMAGE_WIDTH` (`mcp_adapter/page_image.py:19-25`) ; `AnalysisStatus.COMPLETED` (`api/ingestion.py:37`). Couleurs hors palettes : 31, aucune égale à un token ; 0 nom de token non défini (le seul relevé, `var(--token)`, est dans un commentaire de `shared/cssTokens.ts:4`), 0 repli. Restes en INFO (13 à 18). |
| 5.4 | Logique réactive partagée dans `shared/composables/` | 1 | Oui → Oui | `shared/composables/usePagination.ts` inchangé ; `usePdfDocument` ne sert qu'à la feature `document`, `useFeatureFlag` à sa feature ; aucun composable partagé hors de `shared/` |
| 5.5 | Config HTTP centralisée | 2 | Oui → Oui | commande de la fiche : 0 `fetch(` hors `http.ts`/`api.ts` ; un seul `fetch()` brut, déplacé dans `features/document/api.ts:79` par `569c906` (fichier, pas JSON), sans en-tête ni base d'URL à recopier : `shared/api/http.ts` n'en a pas |
| 5.6 | Schémas Pydantic transforment le domaine | 2 | Oui → Oui | `api/schemas.py` non modifié depuis `3072da2` ; les routes de #381 transforment les objets valeur en réponses (`api/document_chunks.py`), sans règle métier redéfinie ; DTO miroirs en INFO 22 |
| 5.7 | Validation à un seul endroit | 1 | Oui → Oui | bornes MCP et raisonnement recopiées dans le front avec renvoi au domaine (`features/mcp-config/types.ts:58-62`, `features/admin-config/types.ts:39-41`), mêmes valeurs que `domain/mcp_config.py:29-35` et `domain/app_config.py:22-23` ; mode tableaux, `max_tokens` (déprécié) : front et schéma d'accord ; INFO 23 |

### Lecture de 5.1

La référence (validation) classait les `@keyframes spin` et les répétitions d'une ligne en MIN sous un 5.1 conforme, et notait qu'une lecture plus stricte aurait mis 5.1 non conforme. La ré-audit freeze a pris cette lecture stricte : 12 `@keyframes spin`, des icônes, 8 interrupteurs, la garde de chunk ×3 et `ChunkResponse(` ×3 rendaient 5.1 non conforme, et #428 a corrigé en conséquence. Je garde la lecture freeze, la plus récente et celle à laquelle #428 répond. Avec elle, la règle du spinner ×13 est un bloc répété du même composant que les `@keyframes` corrigées, et la copie dans le presse-papiers ×3 est de la taille de la garde de chunk ×3. La correspondance `AnalysisResponse` ×3 est de la même nature que `ChunkResponse(` ×3.

Sensibilité à la lecture (pas des scores officiels) : avec la lecture de la référence (blocs de styles et petites répétitions en réserve), 5.1 et 5.3 sont conformes et le score est **100**. À l'inverse, si les 7 défauts de settings recopiés hors de `infra/settings.py` (INFO 13) comptaient comme le « défauts écrits deux fois » de la freeze, 5.3 serait non conforme : **67**, GO CONDITIONNEL. Je ne retiens pas cette lecture pour 5.3 : la freeze visait les 39 défauts recopiés en chaînes dans les lecteurs du même fichier, et ceux-là sont corrigés. Les 7 restants sont des défauts de constructeur d'une autre couche, à 2 ou 3 copies chacun.

---

## Vérification des corrections de #428

| Point freeze | Commit | Verdict | Preuve |
|--------------|--------|---------|--------|
| 5.1 icônes | `dd75d80` | **Corrigé, deux restes** | 5 icônes pleines dans `shared/ui/icons/` (`index.ts:4-8`) : `DocumentIcon` 8 usages dans 7 fichiers, `ChevronRightIcon` 4, `UploadIcon` 3, `CheckIcon` 3, `TrashIcon` 3 ; aucun de leurs tracés n'est resté en ligne dans un `.vue`. Le tracé document était écrit 9 fois à `3072da2`. Mais `shared/ui/AppSidebar.vue:81-88` (`DocsIcon`, en fonction de rendu `h()`) garde le même tracé que `DocumentIcon.vue:5` : une copie à côté de la version partagée (INFO 1). |
| 5.1 `@keyframes spin` | `dd75d80` | **Corrigé pour l'animation, pas pour le spinner** | `@keyframes spin` : 12 fichiers à `3072da2`, 1 à HEAD (`app/App.vue:302`, non scopé, commentaire `:299-301`). Les 13 règles `animation: spin` restent (13 → 13), chacune avec sa taille, son anneau et sa couleur : voir MAJ. |
| 5.1 interrupteurs de `StudioPage.vue` | `dd75d80` | **Corrigé** | 8 `class="toggle-label"` à `3072da2`, 0 à HEAD ; 8 `<PipelineOptionToggle` (`pages/StudioPage.vue:277`, `:283`, `:306`, `:312`, `:323`, `:329`, `:335`, `:341`) ; composant `features/analysis/ui/PipelineOptionToggle.vue` (`data-e2e` fixes, `:16-18`). `StudioPage.vue` : 1444 → 1228 lignes. |
| 5.1 dépendance `analysisId` | `5e62154`, `dd75d80` | **Corrigé** | `AnalysisIdQuery` (`api/deps.py:34`) utilisée 6 fois (`api/analysis_edits.py:108`, `:121`, `:138`, `:153`, `:173`, `api/document_chunks.py:182`) ; seule `api/documents.py:114-118` garde un `Query(alias="analysisId")` propre, avec sa `description` OpenAPI. Front : `analysisIdQuery` (`shared/api/query.ts:5-7`) sert 6 appels ; reste `&analysisId=` dans `getExportUrl` (`features/document/api.ts:58`), où le paramètre suit `format=`. |
| 5.1 gardes de chunks | `5e62154` | **Corrigé** | `_load_completed_job` et `_load_chunks` (`services/analysis_service.py:229-246`) ; le script AST ne trouve plus aucune fenêtre exacte de 3 instructions répétée 3 fois (1 à `3072da2` : `analysis_service.py:241`, `:265`, `:287`). La route d'ingestion réécrit la même garde (INFO 5). |
| 5.1 construction de `ChunkResponse` | `5e62154` | **Corrigé** | `_stored_chunk_to_response` (`api/analyses.py:206-216`) sert `update_chunk_text` et `delete_chunk` (`:183`, `:195`) ; `ChunkResponse(` 3 → 2 : `:160` (rechunk, depuis un `ChunkResult`) et `:208` (depuis le dict stocké). Deux entrées différentes, sous le seuil. |
| 5.3 table de couleurs du graphe | `60f79e1` | **Corrigé** | `GRAPH_NODE_COLORS` et `graphNodeColor` (`features/analysis/graphColors.ts:14-45`), lus par `legendFilters.ts:12`, `GraphView.vue:70`, `NodeDetailsPanel.vue:94` ; les teintes d'éléments viennent de `shared/elementColors.ts`. Littéraux 41 + 21 + 7 → 18 + 3 + 0 (+ 8 dans la table). La feuille de style Cytoscape garde ses littéraux (INFO 16). |
| 5.3 défauts de settings écrits deux fois | `4a7e363`, `245787a` | **Corrigé pour les lecteurs ; restes ailleurs** | Les lecteurs passent le nom du champ (`_str("DB_PATH", "db_path")`) et `_default` lit le défaut du dataclass (`infra/settings.py:250-252`) ; `os.environ.get` dans `settings.py` 39 → 11 (les 5 lecteurs typés, les listes d'hôtes, `CORS_ORIGINS`, `ASK_MODE`). `tests/test_settings.py` : 47 passés. Restent 7 défauts recopiés hors de `settings.py`, dont `_DEFAULT_EMBEDDER = "bge-m3"` (`persistence/database.py:26`), ajouté par `245787a` (INFO 13). |
| 5.3 bornes de largeur d'image MCP | `4a7e363` | **Corrigé** | `MIN_IMAGE_WIDTH = 120`, `MAX_IMAGE_WIDTH = 1600`, `clamp_image_width` (`mcp_adapter/page_image.py:19-25`), appelés par `apps.py:230` et `sources_view.py:88` ; plus aucun `max(120, min(` (2 à `3072da2`). Le JS de la carte des sources reprend `1600` deux fois (INFO 18). |
| 5.3 `"COMPLETED"` en chaîne | `4a7e363` | **Corrigé** | `api/ingestion.py:37` compare `AnalysisStatus.COMPLETED` ; plus aucun `status.value != "COMPLETED"` dans le code Python. Restent 3 `'COMPLETED'` dans du SQL (INFO 15). |

---

## Mesures avant / après

| Mesure | `3072da2` | HEAD (`dafaa9f`) |
|--------|-----------|------------------|
| `@keyframes spin` | 12 (12 fichiers) | **1** |
| Règles de spinner (`animation: spin`) | 13 | 13 |
| Tracés SVG dessinés 3 fois ou plus | 7 (dont le document ×9) | 2 (chevron d'une ligne ×4, œil ×3) |
| Interrupteurs inline de `StudioPage.vue` | 8 | 0 |
| `Query(alias="analysisId")` | 7 | 1 partagée + 1 locale |
| `?analysisId=` construit dans le front | 6 | 1 helper |
| Fenêtres AST exactes de 3 instructions ×3 (backend) | 1 | **0** |
| Fenêtres AST normalisées ×3 (filtrées) | 6 | 5 (4 idiomes « ligne ou None » des dépôts, 1 parcours `$ref`) |
| Corps de fonctions normalisés en double (backend) | `__init__` d'affectation, `reset_pool` ×2 | idem |
| Séries CSS de 6 lignes et plus à 3 sites ou plus | 10 | 8 |
| Littéraux de couleur de la vue graphe | 70 (3 tables) | 30 (1 table + Cytoscape) |
| Littéraux de couleur hors palettes | 31 (19 teintes, 3 anneaux, 6 voiles, 3 hex) | 31 (idem) |
| Littéraux égaux à la valeur d'un token | 0 | 0 |
| `os.environ.get` dans `infra/settings.py` | 39 | 11 |
| Défauts de settings recopiés dans les lecteurs | 39 | **0** |
| Défauts de settings recopiés hors de `settings.py` | 6 | 7 (+ `bge-m3`) |
| `"huggingface"` dans le code Python | 4 | 5 (+1 `#380`, `infra/settings.py:330`) |

Les 58 littéraux hors palettes de la référence (`efc0bc5`) étaient déjà tombés à 31 avant #428 (suppression de `HistoryDrawer.vue`, entrée « Theme colours » du CHANGELOG). #428 n'y touche pas.

---

## Ecarts constates

### [MAJ] Blocs répétés 3 fois ou plus sans factorisation : le spinner, la copie dans le presse-papiers, la réponse d'analyse, le cœur du chunk

- **Localisation** :
  1. **Règle du spinner ×13** : `features/document/ui/DocTreeRail.vue:137`, `features/document/ui/DocumentUpload.vue:188`, `features/analysis/ui/ResultTabs.vue:559`, `features/analysis/ui/AnalysisProgressBar.vue:77`, `pages/DocsNewPage.vue:311`, `pages/DocWorkspacePage.vue:273`, `pages/DocsLibraryPage.vue:483`, `pages/StudioPage.vue:776`, `:858` ; et, dans du code déprécié retiré en 0.8.0, `features/chunking/ui/ChunkPanel.vue:776`, `features/ingestion/ui/IngestPanel.vue:327`, `features/analysis/ui/GraphView.vue:633`, `pages/SearchPage.vue:134`. Copies exactes : `.spinner-sm` (8 lignes) ×3 (`ChunkPanel.vue:776-783`, `IngestPanel.vue:327-334`, `StudioPage.vue:776-783`) ; `.spinner` 28 px ×2 (`DocWorkspacePage.vue:273-280`, `DocsLibraryPage.vue:483-490`) ; `.spinner-large` ×2 (`ResultTabs.vue:559-566`, `GraphView.vue:633-640`).
  2. **Copie dans le presse-papiers avec retour de 1 500 ms ×3** : `features/analysis/ui/ResultTabs.vue:291-301` (`copyMarkdown`), `:303-313` (`copyElement`), `features/mcp-config/ui/McpConfigSection.vue:511-521` (`copy`). Même suite : `writeText`, drapeau levé, `setTimeout(…, 1500)` qui le baisse, `catch` muet. Une 4e copie sans retour, `features/analysis-editor/ui/AnalysisEditor.vue:353-359`.
  3. **Correspondance `AnalysisJob` → réponse ×3** : `api/analyses.py:27-44` (`_to_response`) et `api/analysis_edits.py:30-47` (`_to_analysis_response`) sont identiques (15 champs) ; `api/analyses.py:125-136` (`AnalysisSummaryResponse(`) en reprend 10 lignes à l'identique (`id` à `status`, `error_message` à `created_at`).
  4. **Cœur du chunk stocké ×3** (code déprécié, retiré en 0.8.0 ; nouveau, `7ab290c`, #381, mergé après #428) : `domain/chunk_serialization.py:31-40` (`chunk_result_to_core`), `:48-57` (`chunk_to_core`), `:79-92` (dict de `dump_version_chunks`). Mêmes six clés ; la ligne `"docItems": [{"selfRef": d.self_ref, "label": d.label} for d in ….doc_items]` est identique aux trois endroits (`:39`, `:56`, `:88`), `"bboxes"` à `list()` près (`:38`, `:55`, `:87`). Les copies divergent sur `tokenCount` : `or 0` à `:54`, `None` gardé à `:37` et `:86`.
- **Constat** : #428 a traité les blocs nommés par la freeze, mais pour le spinner seule l'animation a été partagée. La règle qui fait le spinner (taille, bordure, couleur du haut, `border-radius: 50%`, `animation: spin`) reste déclarée dans chaque composant, avec deux variantes de couleur et deux durées. Les blocs 2 et 3 existaient déjà à la référence et n'avaient pas été relevés en tant que tels : la référence ne citait que les deux fonctions de réponse identiques. Le bloc 4 est apparu après #428, dans le module que #381 présente comme le seul endroit du format.
- **Regle violee** : item 5.1.
- **Remediation** : `shared/ui/AppSpinner.vue` (props `size`, `variant: 'accent' | 'on-accent'`), ou une classe `.spinner` globale à côté de `@keyframes spin` dans `App.vue` avec des modificateurs de taille ; `shared/composables/useCopyFeedback.ts` (texte, clé, délai nommé) ; `AnalysisResponse.from_job()` / `AnalysisSummaryResponse.from_job()` dans `api/schemas.py`, ou une seule fonction de correspondance partagée par les deux routeurs ; dans `chunk_serialization.py`, un helper `_core(…)` appelé par les trois écrivains (la divergence de `tokenCount` est alors à trancher).

---

### [INFO] 1. Icônes : une copie laissée à côté de la version partagée, deux petites répétitions (5.1)

- **Localisation** : `frontend/src/shared/ui/AppSidebar.vue:81-88` (`DocsIcon`) = `shared/ui/icons/DocumentIcon.vue:5` ; œil ×3 : `pages/AnalysisLibraryPage.vue:81-84`, `pages/DocsLibraryPage.vue:123-126`, `features/document/ui/LayersBar.vue:11-15` (variante barrée) ; chevron `m9 18 6-6-6-6` ×4 (une ligne) : `features/mcp-config/ui/McpConfigSection.vue:85`, `:110`, `:135`, `shared/ui/AccordionSection.vue:28` ; deux tracés ×2 partagés avec `AppSidebar.vue` (`:90` = `pages/HomePage.vue:26`, `:99` = `pages/StudioPage.vue:32`).

### [INFO] 2. Blocs CSS de mise en page répétés 3 ou 4 fois (5.1)

- **Localisation** : 7 séries de 6 à 9 lignes, hors spinner : cadre de page ×4 (`pages/DocumentsPage.vue:204-213`, `pages/HistoryPage.vue:27-36`, `pages/SearchPage.vue:84-93` [déprécié], `pages/SettingsPage.vue:21-30`) et `.page-header` ×3 (`HistoryPage.vue:30-42`, `SearchPage.vue:87-99`, `SettingsPage.vue:24-36`) ; zone centrée ×3 (`GraphView.vue:607-613` [déprécié], `ResultTabs.vue:536-542`, `DocWorkspacePage.vue:201-207`) ; bouton secondaire ×3 (`features/admin-config/ui/ReasoningConfigSection.vue:288-294`, `DocsLibraryPage.vue:664-670`, `StudioPage.vue:741-747`) ; trois séries de 6 lignes (`DownloadDropdown.vue:226-231` / `AnalysisDetailPage.vue:207-212`, `:223-228` ; `HistoryList.vue:127-132` / `DocumentsPage.vue:335-340` / `HomePage.vue:254-259` ; `DocumentList.vue:110-115` / `HistoryList.vue:178-183` / `DocumentsPage.vue:388-393`).
- **Constat** : déjà là à la référence et à `3072da2`. Suites de déclarations de mise en page plus que composants ; je ne les compte pas pour 5.1.

### [INFO] 3. Lecture d'une référence Docling écrite 8 fois (5.1, non relevé jusqu'ici)

- **Localisation** : `x.get("$ref") or x.get("cref")` : `document-parser/domain/document_tree.py:80`, `:118`, `domain/element_reader.py:135`, `:206`, `infra/docling_tree.py:78`, `:140`, `:219`, `:243`. Inchangé depuis `efc0bc5`.

### [INFO] 4. Gestion d'erreur des stores et store `history` doublant `analysis` (5.1)

- **Localisation** : `error.value = (e as Error).message || 'Failed to …'` suivi de `console.error('Failed to …', e)` : 15 fois dans 7 fichiers (`features/analysis/store.ts`, `features/document/store.ts`, `features/chunking/store.ts`, `features/history/store.ts`, `features/ingestion/store.ts`, `features/analysis/ui/GraphView.vue`, `pages/DocsLibraryPage.vue`) ; `features/history/store.ts:10-28` reprend `load`/`remove` de `features/analysis/store.ts:50-62`, `:215-224` sur les mêmes appels (`features/history/api.ts` les réexporte).
- **Constat** : passe-partout de même nature que les 23 `raise to_http_error(exc) from exc` des routes (INFO de la référence).

### [INFO] 5. Garde « analyse terminée et chunkée » réécrite dans la route d'ingestion (5.1 ; code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/api/ingestion.py:34-40` contre `services/analysis_service.py:229-246`. Deux copies.

### [INFO] 6. Pont JSON-RPC MCP Apps dans les deux cartes (5.1, reconduit)

- **Localisation** : `document-parser/mcp_adapter/citation_app.html`, `sources_app.html` : 8 séries, 85 lignes significatives communes (la plus longue : `citation_app.html:786-822` / `sources_app.html:1177-1210`). Deux copies, fichiers non modifiés.

### [INFO] 7. Import d'une analyse Docling dans trois composants (5.1, reconduit)

- **Localisation** : `JSON.parse(await file.text())` puis `importAnalysis(…)` : `features/analysis/ui/AnalysisImportButton.vue:49-50`, `features/document/ui/DocumentActionsMenu.vue:83-84`, `features/document/ui/DocumentUpload.vue:117-119`. Deux lignes communes, le reste diffère.

### [INFO] 8. Formatage de dates : cinq formateurs locaux, plus de helper partagé (5.1)

- **Localisation** : `Intl.DateTimeFormat` medium/short : `pages/AnalysisLibraryPage.vue:158`, `pages/AnalysisDetailPage.vue:99` (identiques) ; `toLocaleString()` : `pages/DocumentsPage.vue:162`, `features/history/ui/HistoryList.vue:66` (identiques) ; `features/analysis-editor/ui/AnalysisEditHistoryPanel.vue:70` (short/short).
- **Constat** : la référence parlait d'un « helper partagé ignoré » (`formatAbsolute`, `shared/format.ts`) ; il a été supprimé avant `3072da2` (`513e8f9`). Deux paires de deux copies.

### [INFO] 9. Deux implémentations de composants voisins (5.1, reconduit)

- **Localisation** : interrupteurs : `PipelineOptionToggle.vue:95-140` et `features/chunking/ui/ChunkPanel.vue:405-455` (déprécié), styles différents ; dessin des bbox : `features/analysis/ui/BboxOverlay.vue`, `features/document/ui/BboxCanvas.vue` ; page PDF.js ou PNG : `features/document/ui/PageRaster.vue`, `PdfPagePreview.vue`. Deux copies chacun.

### [INFO] 10. Extraction `DoclingDocument → pages` et vocabulaire des labels (5.1, reconduit)

- **Localisation** : `document-parser/infra/serve_converter.py:51` (`_LABEL_MAP`), `:251` contre `infra/docling_pages.py` ; `{"page_header","page_footer"}` : `domain/page_regions.py:42`, `domain/navigation.py:319`, `services/source_service.py:54` ; normalisation d'un label : `domain/parse_index.py:242`, `domain/document_tree.py:90`, `infra/docling_projector.py:103`.

### [INFO] 11. Types de configuration MCP : les mêmes 4 champs trois fois (5.2)

- **Localisation** : `frontend/src/features/mcp-config/types.ts:6-16` (`McpConfigView`), `:18-23` (`McpConfigDefaults`), `:29-34` (`McpConfigUpdate`, identique à `McpConfigDefaults`). Un seul fichier ; `extends` suffirait.

### [INFO] 12. DTO miroirs des objets de service (5.2, toléré)

- **Localisation** : `StoreDraft`/`StoreChanges` (`services/store_service.py:78`, `:93`) contre `api/schemas.py` (reconduit, déprécié) ; `ChunkPushEntry` (`domain/value_objects.py:184-199`) contre `ChunkPushEntryResponse` (`api/schemas.py:742-758`), 9 champs, `pushed_at` en `datetime` contre `str` (déprécié). `ChunkPushEntry` reprend 5 champs de `ChunkPush` (`domain/models.py:384`) sans le composer.

### [INFO] 13. Défauts de settings recopiés hors de `infra/settings.py` (5.3)

| Réglage | `infra/settings.py` | Autre(s) copie(s) |
|---------|---------------------|-------------------|
| `db_path` `./data/docling_studio.db` | `:73` | `persistence/database.py:25` (valeur provisoire remplacée par `configure_database`, `:29-36`) ; `mcp_stdio.py:49` (lu avant l'import de `settings`) |
| `default_embedder` `bge-m3` | `:49` | `persistence/database.py:26` (ajouté par `245787a`, #428) |
| `default_table_mode` `accurate` | `:26` | `services/analysis_service.py:84` ; défauts de `ConversionOptions` (`domain/value_objects.py:93`) et de `PipelineOptionsRequest` (`api/schemas.py:406`) |
| `max_concurrent_analyses` 3 | `:25` | `services/analysis_service.py:46` (`_DEFAULT_MAX_CONCURRENT`) |
| `mcp_max_read_tokens` 4000 | `:117` | `services/navigation_config.py:32` |
| `mcp_max_rounds` 5 | `:120` | `services/navigation_config.py:25` (`MAX_ROUNDS`) |
| `reasoning_max_iterations` 5 | `:64` | `infra/docling_agent_reasoning.py:134` |

- **Constat** : la racine de composition passe toujours la valeur de `settings` (`bootstrap/factories.py:211-216`, `:91`, `:265`), donc ces copies ne servent qu'aux appels sans argument (tests, `AnalysisService(config=AnalysisConfig())` par défaut, `services/analysis_service.py:108`). Un défaut diverge : `conversion_timeout` vaut 900 dans `settings.py:22` et 600 dans `AnalysisConfig` (`services/analysis_service.py:87`). Les couches ne peuvent pas importer `infra.settings`. Une constante de `domain/` lue des deux côtés, comme `MAX_ROUNDS_MIN`, ou des champs sans défaut, garderait une seule écriture.

### [INFO] 14. Vocabulaires de chaînes sans énumération (5.3)

- **Localisation** : mode tableaux `"accurate"`/`"fast"` : 7 endroits, dont deux validations de l'ensemble (`infra/settings.py:207`, `api/schemas.py:436`) et la correspondance `infra/local_converter.py:54` ; `"huggingface"` comparé 4 fois (`bootstrap/builder.py:190`, `:236`, `infra/settings.py:330` [nouveau, #380], `:383`) ; `ask_mode` `"hidden"`/`"visible"` (`infra/settings.py:70`, `:211`, `api/schemas.py:80`) ; statuts de diff `"added"`/`"modified"`/`"unchanged"`/`"removed"` (`services/chunk_push_service.py:98-112`, déprécié). Côté front, ces valeurs sont des unions de littéraux typées (`shared/types.ts:57`, `features/feature-flags/api.ts:3-4`).

### [INFO] 15. Statut `'COMPLETED'` écrit en SQL (5.3)

- **Localisation** : `document-parser/persistence/analysis_repo.py:264`, `persistence/database.py:319`, `:325` (le `CHECK` du schéma, `:82`, est la définition du type de colonne). Passer `AnalysisStatus.COMPLETED.value` en paramètre.

### [INFO] 16. Feuille de style Cytoscape : 8 littéraux égaux à une couleur nommée (5.3 ; code déprécié, retiré en 0.8.0)

- **Localisation** : `frontend/src/features/analysis/ui/GraphView.vue:295` (`#F97316` = `ELEMENT_COLORS.section_header`) ; `:256-257` (`#94A3B8` = `GRAPH_NODE_COLORS.Page`) ; `:261`, `:274` et `NodeDetailsPanel.vue:122` (`#64748B` = `PageHeader`) ; `:314-315` (`#0EA5E9` = `DocumentIndex`). Plus `#F8FAFC`/`#0F172A` ×9 sans nom. 30 littéraux pour toute la vue, contre 70 à `3072da2`.

### [INFO] 17. Couleurs hors palettes : 31, aucune égale à un token (5.3, réduit avant #428)

- **Localisation** : 19 teintes `rgba` (dont 9 dans `ChunkPanel.vue` et `IngestPanel.vue`, dépréciés), 3 anneaux `rgba(255,255,255,0.3)` (les `.spinner-sm` du MAJ), 6 voiles noirs, 3 hex (`pages/DocsLibraryPage.vue:402-404`). Le script ne lit pas le SVG en data-URI de `pages/StudioPage.vue:1183`, dont `%23A1A1AA` vaut `--text-secondary` du thème sombre (une CSS `var()` n'y entre pas).

### [INFO] 18. Nombres répétés (5.3)

- **Localisation** : plafond de liste `limit: int = 200` ×8 (`domain/ports.py:122`, `:383`, `:385`, `:396` ; `persistence/analysis_repo.py:67`, `:77`, `:103` ; `persistence/document_repo.py:68`) ; DPI `150` ×3 (`api/documents.py:157`, `domain/navigation.py:63`, `services/navigation_config.py:52`) + `PREVIEW_DPI` (`frontend/src/features/document/api.ts:29`) ; `query[:120]` ×3 (`infra/docling_agent_reasoning.py:168`, `:212`, `:228`) ; retour de copie `1500` ×3 (MAJ, bloc 2) ; `1600` dans le JS de la carte (`mcp_adapter/sources_app.html:874`, `:1109`), miroir de `MAX_IMAGE_WIDTH` ; repli `|| 50` sur la taille d'upload (`frontend/src/app/App.vue:30`) = `max_file_size_mb`.

### [INFO] 19. Format du chunk stocké lu hors de `chunk_serialization.py` (5.3 ; code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/api/analyses.py:211-212` (`"sourcePage"`, `"tokenCount"`), `infra/neo4j/chunk_writer.py:74-79` (`"tokenCount"`, `"docItems"`, `"selfRef"`).
- **Constat** : `7ab290c` dit le format « built and read only in `domain/chunk_serialization.py` » ; deux lecteurs restent ailleurs, avec leurs propres replis (`0` contre `None`).

### [INFO] 20. Contrat d'erreur « introuvable » (5.1/5.3, reconduit)

- **Localisation** : 4 classes pour un document absent (`services/preview_service.py:27`, `services/analysis_service.py:49`, `services/chunk_errors.py:30`, `services/navigation_errors.py:21`) ; 404 en dur dans les routes : « Document not found » ×2 (`api/documents.py:91`, `:105`), « Analysis not found » ×3 (`api/analyses.py:146`, `:203`, `api/ingestion.py:36`) ; `AnalysisEditUnavailableError` traduite en 409 (`services/chunk_service.py:214-215`), 404 (`services/export_service.py:144-145`, `:153-154`) et `[]` (`services/document_tree_service.py:62-63`).

### [INFO] 21. Seul `fetch()` brut : dans `api.ts` désormais (5.5)

- **Localisation** : `frontend/src/features/document/api.ts:79` (`downloadExport`), sorti de `DownloadDropdown.vue` par `569c906`. Justifié en commentaire (`:71-72`) : corps fichier, nom tiré de `Content-Disposition`.

### [INFO] 22. Schémas d'options miroirs des objets valeur (5.6)

- **Localisation** : `PipelineOptionsRequest` (`document-parser/api/schemas.py:396-445`) et `ConversionOptions` (`domain/value_objects.py:90`) : mêmes 10 champs et mêmes défauts ; `ChunkingOptionsRequest` (`api/schemas.py:448-476`) et `ChunkingOptions` (`domain/value_objects.py:118`) (déprécié). Le schéma ajoute alias et validation, et ne redéfinit pas de règle métier. Les défauts sont écrits deux fois.

### [INFO] 23. Règles de validation doublées sans désaccord front/back (5.7)

- **Localisation** : `MCP_MAX_READ_TOKENS` est contrôlé `>= 1` au démarrage (`infra/settings.py:187`) mais `100..32000` à l'écriture (`domain/mcp_config.py:115`), alors que `mcp_max_rounds` reprend les bornes du domaine au démarrage (`infra/settings.py:189`) ; `documentId` non vide vérifié dans deux routes (`api/analyses.py:52-53`, `:80-81`) plutôt que dans le schéma ; taille d'upload vérifiée deux fois dans le front (`pages/DocsNewPage.vue:159`, `features/document/store.ts:53`). Toutes ces règles sont d'accord avec le backend ; aucune n'est en désaccord front/back.

---

## Delta vs référence

Base : `release-0.7.4-validation/05-dry.md` (`efc0bc5`), 100, 0 CRIT / 0 MAJ / 14 MIN / 20 INFO ; plan90 (`8dc0623`) : 100, inchangé. La freeze (non disponible) mettait 5.1 et 5.3 non conformes, soit 67 si les autres items l'étaient (déduit, non vérifié).

| Item | Référence | Freeze (d'après le brief) | Recheck | Évolution |
|------|-----------|---------------------------|---------|-----------|
| 5.1 | Oui | Non | **Non** | Code amélioré sur chaque point nommé (voir « Vérification ») ; reste la règle du spinner ×13, et trois blocs ×3 dont un nouveau (#381). Le passage Oui → Non vient de la lecture freeze, pas d'une régression du code, sauf le bloc 4 du MAJ. |
| 5.2 | Oui | — | Oui | inchangé |
| 5.3 | Oui | Non | **Oui** | les quatre points freeze corrigés ; +1 défaut recopié (`bge-m3`, #428), +1 `"huggingface"` (#380) |
| 5.4 | Oui | — | Oui | inchangé |
| 5.5 | Oui | — | Oui | inchangé ; le `fetch()` brut est passé dans `api.ts` |
| 5.6 | Oui | — | Oui | inchangé (`api/schemas.py` non modifié) |
| 5.7 | Oui | — | Oui | inchangé |

| MIN de la référence | Statut à HEAD | Vérification |
|---------------------|---------------|--------------|
| Teintes, voiles et hex sans token | Réduit, avant #428 → INFO 17 | 58 → 31 ; 0 égal à un token |
| Répétitions internes du routeur de l'éditeur | **Corrigé** (`5e62154`) | `Query(alias="analysisId")` 8 → `AnalysisIdQuery` + 1 locale |
| Mappings de réponse et appels d'API | Réduit → MAJ (bloc 3) | `ChunkResponse(` 3 → 2 ; `?analysisId=` 8 → helper ; `/analysis-editor` appelé d'un seul module ; `_to_response` = `_to_analysis_response` toujours, + résumé |
| Résidus du contrat d'erreur | Inchangé → INFO 20 | |
| Seconde extraction de pages | Inchangé → INFO 10 | |
| Magic numbers de l'éditeur et du rendu PDF | Inchangé → INFO 18 | `text`/`paragraph` ×3 (nommé côté backend, `domain/analysis_editing.py:240`) ; cache d'aperçu à 16 Mio (`infra/preview_cache.py:21`) |
| Pont JSON-RPC MCP Apps | Inchangé → INFO 6 | |
| Import d'analyse ×3 | Inchangé → INFO 7 | |
| Parse booléen | Réduit, avant #428 | 9 → 2 (`infra/settings.py:274`, `services/config_overrides.py:24`) |
| Vocabulaire des labels Docling | Inchangé → INFO 10 | |
| `.field-*` des formulaires de store | **Disparu** (front des stores supprimé avant `3072da2`) | `features/store/` absent |
| Bornes de chunking | Inchangé (déprécié) → INFO 22 | |
| `@keyframes spin` ×17 | **Corrigé pour l'animation** (`dd75d80`) ; règle ×13 → MAJ (bloc 1) | 12 → 1 ; règles 13 → 13 |
| Palette de la vue graphe | **Une table** (`60f79e1`) ; reste Cytoscape → INFO 16 | 70 → 30 |

INFO de la référence : la liste d'hôtes est maintenant lue par un seul `_read_list` (`infra/settings.py:282`), sauf `CORS_ORIGINS` (`:318`, qui garde les entrées vides) ; `host_guard.py` nomme `ANY_HOST = "*"` (`:33`). Le chemin de la route d'import reste écrit deux fois (`main.py:101`, `api/analyses.py:75`). L'éditeur appelle toujours `datetime.now(UTC)` en direct (`services/analysis_edit_service.py:220`, `:336` ; `persistence/analysis_edit_repo.py:119-120`). Les autres INFO de la référence n'ont pas été re-notés un à un. Ceux que le diff touche sont repris ci-dessus.

**Score : 100 → 83 (−17).** MAJ : 0 → 1. MIN : 14 → 0 (règle de comptage du brief). INFO : 20 → 23.

---

## Points positifs

- **Les points de la freeze sont traités à la source, pas contournés** : `AnalysisIdQuery`, `analysisIdQuery`, `_load_completed_job`/`_load_chunks`, `_stored_chunk_to_response`, `PipelineOptionToggle` et `graphColors.ts` ont chacun remplacé toutes leurs copies, sans en laisser à côté. La seule exception est le `DocsIcon` de la barre latérale.
- **Une table de couleurs qui corrige un bug** : les six types que le canevas n'avait pas (en-tête et pied de page) prenaient le bleu du texte ; le graphe, la légende et le panneau lisent maintenant la même table, dont les teintes d'éléments viennent de `shared/elementColors.ts`.
- **Les défauts de `Settings` n'existent plus qu'une fois dans `settings.py`** : un lecteur reçoit le nom du champ, et un environnement vide donne `Settings()` (vérifié : `tests/test_settings.py`, 47 passés).
- **Pas de nouvelle couleur** : 31 littéraux hors palettes avant et après, aucun égal à un token, aucun nom de token non défini.
- **5.5 tient sans exception cachée** : la commande de la fiche ne trouve plus rien, et le seul `fetch()` brut est dans un `api.ts`, commenté.

---

## Ce qui n'a pas pu être vérifié

- Rien n'a tourné côté front (ni vitest, ni navigateur) : l'équivalence visuelle des 8 interrupteurs, des icônes et des couleurs du graphe (dont la correction des six types) est lue dans le code et le diff, pas observée.
- Seul `tests/test_settings.py` a tourné côté backend. Le reste (routes de chunks, ingestion, MCP) est lu, pas exécuté.
- Le contenu de la ré-audit freeze n'est connu que par le résumé du brief et les messages de commit de #428. Son score et ses autres constats éventuels ne sont pas vérifiables.
- La détection de doublons est textuelle (fenêtres de lignes, AST Python). Il n'y a pas d'outil AST pour TypeScript ni pour CSS : des blocs quasi identiques à variables renommées dans les templates peuvent avoir échappé.

---

## Verdict partiel : GO

0 CRITICAL, 1 MAJOR, score 83 / 100 (>= 80). Le MAJ (5.1) se corrige au prochain cycle : un composant ou une classe de spinner partagés, un composable de copie, une correspondance `AnalysisResponse` unique, un helper pour le cœur du chunk (ce dernier dans du code retiré en 0.8.0). La lecture de la référence donnerait 100 ; une lecture plus stricte de 5.3 donnerait 67 (GO CONDITIONNEL).
