# Rapport d'audit : Clean Code

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-plan90/03-clean-code.md` (recontrôle sur `513e8f9`, 94/100, GO)

Arbre audité : checkout local `claude/nifty-turing-fmn3wo` @ `34c3097`, dont l'arbre est identique à celui de `dafaa9f` (même objet `58aded4`). Delta depuis la référence : `513e8f9..520aaf6` (suppressions front du recontrôle KISS), `520aaf6..3072da2` (#390, #426, #423), puis `3072da2..dafaa9f` (#428, 12 commits, et #378, #380, #381, #382). Périmètre de la fiche : `document-parser/` (hors `.venv/`, `__pycache__/`, `tests/`) et `frontend/src/` (hors `*.test.*`, `*.d.ts`).

---

## Score de compliance

| Metrique | Valeur |
|----------|--------|
| Items conformes | 10 / 14 |
| Score | 78 / 100 |
| Ecarts CRITICAL | 0 |
| Ecarts MAJOR | 0 |
| Ecarts MINOR | 4 |
| Ecarts INFO | 7 |

**Calcul** : poids conformes = 14 (3.1.2=1, 3.1.3=2, 3.1.4=1, 3.2.1=2, 3.2.4=1, 3.2.5=2, 3.3.2=2, 3.3.3=1, 3.4.1=1, 3.4.2=1) sur 18 → `14 / 18 × 100 = 77,8` → **78**. Référence : 94 (17/18).

**Lecture alternative, hors code déprécié** (pas le score officiel) : **78** aussi. Chacun des quatre items non conformes garde au moins un écart dans du code qui reste en 0.8.0 (voir « Code déprécié » plus bas).

Trois items de poids 1 sont perdus par #428 et #381 (3.1.1, 3.2.2, 3.2.3). Chacun se corrige en quelques minutes ; avec les trois, le score revient à 94.

---

## Méthode

- Analyse statique. Seuls outils du projet lancés, comme permis : `cd document-parser && .venv/bin/ruff check .` → « All checks passed! » (règles E, W, F, I, N, UP, B, SIM, TCH, RUF) ; `cd frontend && npx eslint src/` → aucune erreur, aucun avertissement (la config met `no-console` en avertissement, hors `warn` / `error`). Aucune suite de tests lancée.
- **Scripts de mesure reconstruits.** Les scripts de la référence (`pyfuncs.py`, `tsfuncs.cjs`, `pyunused.py`…) ne sont ni dans le dépôt ni sur la machine. Je les ai réécrits avec la méthode qu'écrivent les rapports précédents :
  - Python : AST ; longueur = lignes de corps hors signature et docstring ; paramètres hors `self` / `cls`, `*args` / `**kwargs` comptés ; booléens = paramètres annotés `bool`.
  - TS/Vue : parseur `frontend/node_modules/typescript` sur les `.ts` et les blocs `<script>` ; étendue signature comprise ; callbacks de `defineStore(...)` exclus.
  - Fichiers : nombre de lignes, seuil `> 300`.
- **Étalonnage** sur `git archive 513e8f9`. Les scripts redonnent exactement les chiffres de la référence : 144 `.py` (23 612 l.), 162 `.vue`/`.ts` (26 896 l.), 19 + 28 fichiers > 300 lignes, 0 + 0 fonctions > 30 lignes, 15 + 0 signatures > 4 paramètres, 15 booléens. Les chiffres ci-dessous sont donc comparables, **avec les mêmes seuils**.
- **Nommage (3.1.1).** Heuristique « premier mot du nom absent d'une liste de verbes », puis lecture de chaque nom, avec la règle de lecture du contrôle (`release-0.7.4-control`). Sont exclus : routes, propriétés, convertisseurs `x_to_y`, fabriques `from_*`, options d'objet (`component`, `props`), composants `*Icon`, `t`. Ma liste de verbes n'est pas celle de la référence (perdue). Étalonnage : sur `513e8f9`, après la règle de lecture, il reste 0 fonction nommée par son résultat, comme dans la référence. Différence des couples (fichier, fonction) `513e8f9` → `dafaa9f` : 31 noms Python et 4 noms TS nouveaux, tous lus.
- Code mort : script « définition sans référence de production » (Python) et graphe d'imports depuis `app/main.ts` (front), détaillés dans le rapport 04.
- Diff de production lu en entier : `git diff 3072da2..HEAD` (73 fichiers, +1 124 / −1 030) et la partie backend de `520aaf6..3072da2`.

---

## Métriques

| Mesure | Réf. `513e8f9` | `520aaf6` | `3072da2` | `dafaa9f` |
|--------|----------------|-----------|-----------|-----------|
| Fichiers `.py` source | 144 (23 612 l.) | 144 (23 612 l.) | 144 (23 604 l.) | 145 (23 857 l.) |
| Fichiers `.vue`/`.ts` source | 162 (26 896 l.) | 146 (23 267 l.) | 146 (23 267 l.) | 156 (23 108 l.) |
| Fonctions Python / TS (script) | 1 081 / 1 041 | 1 081 / 914 | 1 080 / 914 | 1 098 / 915 |
| `.py` > 300 lignes | 19 | 19 | 19 | **20** |
| `.vue`/`.ts` > 300 lignes | 28 | 23 | 23 | 23 |
| Fonctions Python > 30 lignes | 0 | 0 | 0 | **4** |
| Fonctions TS/Vue > 30 lignes | 0 | 0 | 0 | 0 |
| Fonctions > 4 paramètres, brut (Py + TS) | 15 + 0 | 15 + 0 | 15 + 0 | **16** + 0 |
| Fonctions > 4 paramètres, précision 3.2.3 appliquée | 0 | 0 | 0 | **1** |
| Paramètres booléens Python | 15 | 15 | 15 | 16 |
| Fonctions nommées par leur résultat | 0 | — | 0 (par différence) | **10** |
| Code commenté | 0 | — | — | 0 (36 lignes remontées par la commande de la fiche, toutes de la prose, comme à la référence) |
| `console.log` / `debugger` / `print()` de debug | — | — | — | 0 |

---

## Checklist

| # | Item | Poids | Conforme | Preuve |
|---|------|-------|----------|--------|
| 3.1.1 | Fonctions nommées avec des verbes | 1 | **non** | 10 nouvelles fonctions nommées par leur résultat : 8 Python (`core_source_page`, `core_chunk_type`, `_default`, `_str`, `_int`, `_float`, `_flag`, `_list`) et 2 TS (`graphNodeColor`, `analysisIdQuery`). `_read_flag` est devenu `_flag` et `getNodeColor` / `getKindColor` sont devenus `graphNodeColor` : ces deux noms perdent leur verbe. Les 21 autres noms ajoutés sont justes (`dump_*`, `configure_database`, `probe_database`, `count_sealed_passwords`, `load_once`, `clamp_image_width`, `is_host_check_on`, `fetchHealth`, `downloadExport`, `x_to_y`…) |
| 3.1.2 | Variables qui expriment l'intention | 1 | oui | Le renommage `job_id` → `analysis_id` est complet : plus aucun `job_id` / `jobId` en production, ni Python ni TS. Nouveaux noms explicites (`previous_server`, `memo`, `loaded`, `hosts_raw`, `file_size`). Les journaux disent encore « job » (INFO) |
| 3.1.3 | Code en anglais, i18n | 2 | oui | Aucune chaîne française hors `shared/i18n.ts` (recherche Unicode des lettres accentuées, et AST des littéraux Python hors docstrings). Seul « Français » apparaît (`features/settings/ui/SettingsPanel.vue:58`, `:136`) : c'est le nom de la langue dans le sélecteur. Résidu inchangé : `infra/docling_projector.py:135`, message anglais hors i18n |
| 3.1.4 | Pas d'abréviations ambiguës | 1 | oui | `core` est défini dans la docstring de `domain/chunk_serialization.py:1-14` (« chunk core »). `_str` / `_int` / `_float` sont des noms de types (écart de nommage en 3.1.1, pas d'ambiguïté) |
| 3.2.1 | Une fonction = une chose | 2 | oui | 31 fonctions ajoutées, lues une à une. Aucune ne cache un effet sous un nom qui en annonce un autre. Cas limites en INFO : `_check_save_and_count`, `_check_upload` |
| 3.2.2 | Aucune fonction > 30 lignes | 1 | **non** | 4 fonctions à 31 lignes, toutes passées le seuil dans #428 / #381 : `bootstrap/builder.py:116`, `services/chunk_push_service.py:117`, `services/citation_service.py:94`, `services/version_service.py:135`. Front : 0 (au plus 30 : `features/analysis-editor/store.ts:255`, `features/analysis/ui/GraphView.vue:334`) |
| 3.2.3 | Aucune fonction > 4 paramètres | 1 | **non** | 16 signatures brutes. 15 sont exemptées par la précision (4 de framework, 11 constructeurs, inchangés). 1 nouvelle n'est pas exemptée : `services/analysis_service.py:291` `_run_batched_conversion` (5) |
| 3.2.4 | Pas de flag arguments | 1 | oui | 15 → 16 booléens. Le nouveau est `infra/settings.py:270` `_flag(…, default: bool \| None = None)` : la valeur rendue quand la variable manque, pas un aiguillage (même nature que l'ancien `_read_flag(name, default)`). `downloadExport(…, edited = false)` (`features/document/api.ts:73`) relaie le paramètre HTTP `edited`, jugé à la frontière comme avant |
| 3.2.5 | `get_*` sans effet de bord | 2 | oui | Aucun `get_*` ajouté, ni Python ni TS |
| 3.3.1 | Aucun fichier > 300 lignes | 1 | **non** | 47 → 43 (20 Python, 23 front) |
| 3.3.2 | Un concept par fichier | 2 | oui | Fichiers nouveaux : `domain/chunk_serialization.py` (formats de stockage des chunks), `features/analysis/graphColors.ts`, `features/feature-flags/api.ts`, `shared/api/query.ts`, `shared/ui/icons/*`, `features/analysis/ui/PipelineOptionToggle.vue`. Un concept chacun. `domain/value_objects.py` passe à 332 lignes (INFO) |
| 3.3.3 | Imports ordonnés | 1 | oui | `ruff check` propre, règle I comprise. Aucun import inutilisé : F401 côté Python, `@typescript-eslint/no-unused-vars` côté front, les deux propres |
| 3.4.1 | Commentaires = « pourquoi » | 1 | oui | Les 88 lignes de commentaire ajoutées depuis la référence (`git diff 513e8f9..dafaa9f` hors tests : 41 `#`, 15 `//`, 32 de blocs `/* */`, déplacements compris) sont lues. Elles disent pourquoi (`persistence/database.py:22-24`, `App.vue` pour `@keyframes spin`, `shared/ui/icons/index.ts:1-3`, `infra/document_file_store.py`…) et aucune ne raconte le refactoring. Un commentaire faux, antérieur et jamais relevé, est en INFO |
| 3.4.2 | Pas de code commenté | 1 | oui | 0 ; aucun `console.log`, `debugger` ni `print()` de debug |

---

## Ecarts constatés

### [MIN] 3.1.1 — Dix fonctions nommées par leur résultat (régression)

- **Localisation** :
  - `document-parser/domain/chunk_serialization.py:65` `core_source_page`, `:70` `core_chunk_type` (`7ab290c`, #381 ; code déprécié, retiré en 0.8.0) ;
  - `document-parser/infra/settings.py:250` `_default`, `:255` `_str`, `:260` `_int`, `:265` `_float`, `:270` `_flag`, `:277` `_list` (`4a7e363`, non déprécié) ;
  - `frontend/src/features/analysis/graphColors.ts:40` `graphNodeColor` (`60f79e1` ; vue graphe, code déprécié, retiré en 0.8.0) ;
  - `frontend/src/shared/api/query.ts:5` `analysisIdQuery` (`dd75d80`, non déprécié).
- **Constat** : les rapports précédents appliquaient l'item en tout ou rien. Au contrôle final, deux fonctions de ce type (`_ancestors`, `_version_analysis_gone`) l'avaient rendu non conforme, et un renommage l'avait rétabli. Ici, deux noms perdent un verbe qu'ils avaient : `_read_flag` devient `_flag`, et `getNodeColor` / `getKindColor` deviennent `graphNodeColor`. Les six lecteurs de `settings.py` portent le nom du type qu'ils rendent. `core_source_page` et `core_chunk_type` sont des accesseurs nommés comme une valeur, le cas même que le contrôle avait fait renommer (`page_sizes` → `read_page_sizes`).
- **Règle violée** : item 3.1.1 (poids 1).
- **Remédiation** (environ 15 min, renommages mécaniques) : `_read_field_default`, `_read_str`, `_read_int`, `_read_float`, `_read_flag`, `_read_env_list` (ou `_read_list_env`, `_read_list` existant déjà) ; `read_source_page`, `read_chunk_type` ; `getGraphNodeColor` ; `buildAnalysisIdQuery`.

### [MIN] 3.2.2 — Quatre fonctions passent à 31 lignes (régression)

| Fonction | Avant (`3072da2`) | `dafaa9f` | Commit | Code déprécié ? |
|----------|-------------------|-----------|--------|-----------------|
| `document-parser/bootstrap/builder.py:116` `AppStateBuilder.build` | 30 | 31 | `245787a` (`configure_database(...)` en tête) | non |
| `document-parser/services/chunk_push_service.py:117` `ChunkPushService.push_to_store` | 29 | 31 | `7ab290c` (`ChunkPushOutcome(...)` sur trois lignes) | oui (push vers un store, retiré en 0.8.0) |
| `document-parser/services/citation_service.py:94` `CitationService.verify_citation` | 29 | 31 | `cb961e2` (`load_once(...)` sur trois lignes) | non |
| `document-parser/services/version_service.py:135` `VersionService.restore` | 30 | 31 | `7ab290c` (compréhension sur quatre lignes) | en partie (les copies de chunks des versions sont dépréciées, l'API de versions reste) |

- **Constat** : même mesure que la référence (corps hors signature et docstring, seuil strict `> 30`). `build` était déjà à 30 lignes à la référence. Le seul « boilerplate inévitable » discutable est son appel `self._update(...)` de 15 lignes. Même en l'exemptant, trois fonctions restent au-dessus du seuil.
- **Règle violée** : item 3.2.2 (poids 1).
- **Remédiation** (environ 20 min) :
  - `build` : regrouper `configure_database`, `init_db` et `check_store_secret_key` dans `_prepare_database()` ;
  - `verify_citation` : laisser `load_once` accepter `memo: ParseMemo | None` ;
  - `restore` : extraire `_rebuild_snapshot_chunks(version, document_id)` ;
  - `push_to_store` : extraire le journal final dans `_log_push(...)`.

### [MIN] 3.2.3 — `_run_batched_conversion` passe à 5 paramètres (régression)

- **Localisation** : `document-parser/services/analysis_service.py:291` (`merger, analysis_id, file_path, options, batching`), appelée à `:464-466`.
- **Constat** : `18f33c3` (6.4.2, port optionnel `PageBatchMerger`) ajoute `merger` en tête. C'est le même objet que `self._converter`, repassé pour que le type soit restreint par `isinstance(merger, PageBatchMerger)` (`:462-463`). Ce n'est ni un constructeur ni une signature de framework : la précision du 3.2.3 ne l'exempte pas. Code non déprécié.
- **Règle violée** : item 3.2.3 (poids 1).
- **Remédiation** (environ 10 min) : ranger `analysis_id` dans `PageBatching` (ou passer l'`AnalysisRun`), ou restreindre le type dans la méthode (`merger = cast(PageBatchMerger, self._converter)`) au lieu de le passer.

### [MIN] 3.3.1 — 43 fichiers sources au-delà de 300 lignes (20 Python, 23 front)

- **Localisation** :
  - Python (20) : `api/schemas.py` 1 089, `domain/ports.py` 843, `services/analysis_service.py` 614, `domain/models.py` 445, `services/store_service.py` 431\*, `bootstrap/builder.py` 422, `infra/settings.py` 400, `persistence/database.py` 394, `infra/serve_converter.py` 389, `domain/navigation.py` 385, `bootstrap/factories.py` 378, `infra/neo4j/tree_writer.py` 377\*, `services/analysis_edit_service.py` 368, `domain/source_map.py` 368, `services/chunk_push_service.py` 349\*, `infra/docling_editor.py` 339, **`domain/value_objects.py` 332** (nouveau, 280 → 332), `services/source_service.py` 328, `domain/analysis_editing.py` 312, `infra/docling_tree.py` 309.
  - Front (23) : `pages/StudioPage.vue` 1 228 (1 444 → 1 228), `features/mcp-config/ui/McpConfigSection.vue` 1 110, `shared/i18n.ts` 1 069, `features/chunking/ui/ChunkPanel.vue` 784\*, `features/document/ui/PagePreviewWithOverlay.vue` 754, `pages/DocParseTab.vue` 743, `pages/DocsLibraryPage.vue` 690, `features/analysis/ui/ResultTabs.vue` 662, `features/analysis/ui/GraphView.vue` 641\*, `features/analysis-editor/ui/AnalysisEditor.vue` 616, `features/analysis-editor/store.ts` 420, `pages/DocumentsPage.vue` 419, `features/admin-config/ui/ReasoningConfigSection.vue` 386, `pages/DocsNewPage.vue` 380, `features/analysis/ui/NodeDetailsPanel.vue` 374\*, `pages/AnalysisLibraryPage.vue` 365, `features/analysis/ui/BboxOverlay.vue` 352, `features/document/ui/BboxCanvas.vue` 337, `features/ingestion/ui/IngestPanel.vue` 335\*, `features/analysis-editor/ui/EditableStructureNode.vue` 324, `app/App.vue` 323 (314 → 323, `@keyframes spin`), `features/document/ui/DownloadDropdown.vue` 309, `shared/ui/AppSidebar.vue` 304.
  - \* code déprécié, retiré en 0.8.0.
- **Constat** : 47 → 43. Le recontrôle KISS (`520aaf6`) a supprimé `StoreForm.vue` et quatre composants de `features/chunks/` (−5). #428 fait maigrir dix composants front, sans en faire passer un sous le seuil. Il fait grossir `infra/settings.py` (340 → 400) et `persistence/database.py` (373 → 394), et fait passer `domain/value_objects.py` au-dessus du seuil (+1).
- **Règle violée** : item 3.3.1 (poids 1).
- **Remédiation** : hors d'atteinte pour 0.7.4 dans son ensemble (`i18n.ts`, `StudioPage.vue`). Le plus proche du seuil : `infra/docling_tree.py` (309), `DownloadDropdown.vue` (309), `domain/analysis_editing.py` (312). `domain/value_objects.py` redescend sous 300 si les quatre objets de push sortent dans `domain/chunk_push.py`.

### [INFO] 3.2.1 — Téléversement : une étape « vérifier, écrire, compter », et un `_check_*` qui rend une valeur (nouveau, #426)

- **Localisation** : `document-parser/services/document_service.py:190` `_check_save_and_count`, `:113` `_check_upload`.
- **Constat** : `_check_save_and_count` enchaîne trois appels pour ne traverser qu'une fois la frontière du thread (`asyncio.to_thread`). Le nom le dit, la docstring aussi ; l'ancien `_save_and_count` (deux étapes) était accepté. `_check_upload` vérifie, mais rend aussi la taille et remet le flux au début. Ailleurs, les `_check_*` lèvent ou ne rendent rien. Pas compté.
- **Remédiation** (facultative) : `_measure_and_check_upload`, ou rendre la taille par une fonction à part.

### [INFO] 3.3.2 — `domain/value_objects.py` reçoit les objets de push (code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/domain/value_objects.py:162-208` (`ChunkDiff`, `ChunkPushOutcome`, `ChunkPushEntry`, `ChunkPushPage`).
- **Constat** : le module, rangé par intertitres, reste un catalogue d'objets valeur. Il passe toutefois 300 lignes, et `ChunkPushPage` (`items`, `total`, `limit`, `offset`) est une page de résultat d'application plutôt qu'une valeur du domaine. Renvoi audits 01 / 02.

### [INFO] 3.4.1 — Commentaire faux sur `neo4j_required` (antérieur, code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/services/analysis_service.py:566-569` (« the flag keeps its historical name for env-var compatibility »), `document-parser/infra/neo4j/graph_adapter.py:43`.
- **Constat** : aucune variable d'environnement ne remplit `AnalysisConfig.neo4j_required`. Aucune fabrique, aucun test ni aucun fichier de configuration ne le règle non plus (recherche de `neo4j_required` et `NEO4J_REQUIRED` dans tout le dépôt). La phrase décrit une compatibilité qui n'existe pas. Présent à la référence, non relevé. Voir aussi l'INFO « options jamais passées » du rapport 04.

### [INFO] 3.1.2 — Les journaux disent encore « job »

- **Localisation** : `document-parser/services/analysis_service.py:226`, `:308`, `:318`, `:325`, `:376`, `:378`, `:542`, `:590`.
- **Constat** : `0c958f9` / `181540f` renomment les identifiants, pas l'entité (`AnalysisJob`) : « job %s » reste juste. À aligner si l'entité est renommée un jour.

### [INFO] Constructeurs à plus de 7 collaborateurs (reconduit, renvoi audit 06)

`AnalysisService.__init__` (8, `services/analysis_service.py:101`), `StoreBackendResolver.__init__` (8, `services/store_backend_resolver.py:80`), `AnalysisEditService.__init__` (8, `services/analysis_edit_service.py:51`). Inchangés.

### [INFO] Reconduits de la référence

- Noms imprécis :
  - `infra/body_limit.py:85` `_refuse` ;
  - `infra/serve_converter.py:172` `_wait_for_serve_startup` ;
  - `infra/settings.py:198` `_check_modes` ;
  - `infra/neo4j/queries.py:163` `_check_document_exists` ;
  - `features/analysis/sectionParenting.ts:32` `ReadingOrder`.
- Tuple positionnel `upload` (`infra/serve_converter.py:137`).
- `ChunkReplacement` construit par position (`services/chunk_service.py:225-227`).
- `_update_document_after_analysis` (`services/analysis_service.py:507`).
- Refus avec nettoyage : `_check_page_count` (`services/document_service.py:130`) et `_insert_store` (`services/store_service.py:283`). À la même famille s'ajoute l'insertion qui efface le fichier si la ligne n'est pas écrite (`services/document_service.py`, `upload`, #426).
- Résidus 3.1.3 (`infra/docling_projector.py:135`) et 3.2.4 (`edited`, booléens `apps` / `citation_card` du MCP).

### [INFO] Hors périmètre

- `cli/` (#390 : 11 fichiers Python) et `scripts/docling-cloud*.py` sont du code nouveau, mais ni `document-parser/` ni `frontend/src/` : non mesurés (2 896 lignes avec `scripts/`).
- `docs/demo/video/mcp-card/record.py`, signalé par la référence, n'existe pas dans cet arbre ni dans l'historique git local : constat sans objet ici.

---

## Delta vs rapport de référence (`513e8f9`, 94)

**Score : 94 → 78 (−16).** Items conformes : 13/14 → 10/14. Perdus : 3.1.1, 3.2.2, 3.2.3, tous par #428 / #381. Toujours non conforme : 3.3.1, avec 4 fichiers de moins. Verdict : GO → **GO CONDITIONNEL**.

| # | Réf. `513e8f9` | `dafaa9f` | Ce qui a changé |
|---|----------------|-----------|-----------------|
| 3.1.1 | oui (0) | **non (10)** | **Régressé** : `4a7e363` (lecteurs de `settings.py`), `7ab290c` (`core_*`), `60f79e1` (`graphNodeColor`), `dd75d80` (`analysisIdQuery`) |
| 3.1.2 | oui | oui | Inchangé ; renommage `job_id` → `analysis_id` complet (`181540f`, `0c958f9`) |
| 3.1.3 | oui | oui | Inchangé |
| 3.1.4 | oui | oui | Inchangé |
| 3.2.1 | oui | oui | Inchangé ; deux cas limites en INFO (#426) |
| 3.2.2 | oui (0) | **non (4)** | **Régressé** : `245787a`, `7ab290c` (×2), `cb961e2`, chacun d'une ou deux lignes |
| 3.2.3 | oui (0 après précision) | **non (1)** | **Régressé** : `18f33c3` |
| 3.2.4 | oui (15) | oui (16) | Un booléen de valeur par défaut ajouté (`_flag`), pas un drapeau |
| 3.2.5 | oui | oui | Inchangé |
| 3.3.1 | non (47) | non (43) | Réduit : −5 front (suppressions de `520aaf6`), +1 Python (`domain/value_objects.py`) |
| 3.3.2 | oui | oui | Inchangé ; INFO sur `value_objects.py` |
| 3.3.3 | oui | oui | Inchangé ; ruff et eslint propres |
| 3.4.1 | oui | oui | Inchangé ; un commentaire faux antérieur relevé (INFO) |
| 3.4.2 | oui | oui | Inchangé |

INFO de la référence : `IngestionSource` sous le bon intertitre (levé à `3ba8cf9`) ; `record.py` sans objet ; les autres reconduits.

### Code déprécié

| Écart | Part dépréciée | Reste sans le code déprécié |
|-------|----------------|-----------------------------|
| 3.1.1 | `core_source_page`, `core_chunk_type`, `graphNodeColor` | 7 noms (`settings.py` ×6, `analysisIdQuery`) |
| 3.2.2 | `push_to_store` ; `restore` en partie | `build`, `verify_citation` |
| 3.2.3 | — | `_run_batched_conversion` |
| 3.3.1 | 7 fichiers (marqués \*) | 36 fichiers |

D'où la lecture alternative à 78, identique au score officiel.

---

## Points positifs

- **Le code partagé fait ce qu'il annonce**. Les cinq icônes ont toutes deux importeurs ou plus : `DocumentIcon` 8 usages dans 7 fichiers, `ChevronRightIcon` 4, `UploadIcon` 3, `TrashIcon` 3, `CheckIcon` 3 dans 2 fichiers. `PipelineOptionToggle` remplace 8 interrupteurs, et `@keyframes spin` n'est plus déclaré qu'une fois, pour 13 usages. `analysisIdQuery` sert à 6 appels, `GRAPH_NODE_COLORS` / `graphNodeColor` à trois composants, `AnalysisIdQuery` à 6 routes. Aucun reste des tables de couleurs supprimées (`NODE_COLORS`, `KIND_COLORS`, `getNodeColor`, `getKindColor` de l'analyse).
- **Renommage `analysis_id` propre et complet**, back et front ; l'OpenAPI garde `analysisId` (alias).
- **Suppressions sans reste** : aucune référence à `supports_page_batching`, `_chunk_to_dict`, `_serialize_chunks`, `_chunk_from_snapshot`, `_build_push_response`, `count_pages_in_bytes`, `_read_flag`, `evict`, `rechunkAnalysis` (doublon d'`analysis/api.ts`).
- **Commentaires « pourquoi » de bonne tenue** dans tout le lot (clé `@keyframes` non scopée, icônes à racine unique, `configure_database`, nettoyage après une écriture interrompue).
- **Linters propres** : ruff (I compris) et eslint, sans avertissement `no-console`.

---

## Points non vérifiés

- Comportement : aucun test lancé. En particulier, l'équivalence de `_default()` avec les anciens défauts écrits en dur n'est vérifiée qu'à la lecture des champs du dataclass.
- Heuristique de nommage : ma liste de verbes n'est pas celle de la référence. Elle redonne 0 sur `513e8f9` après la règle de lecture, mais un nom-groupe qui commence par un mot de la liste (`_flag`, `_list`, `_default` en sont trois exemples) n'est trouvé qu'à la relecture. Je n'ai relu que les noms nouveaux depuis la référence.
- Les pages HTML du serveur MCP (`mcp_adapter/*.html`), auditées comme source dans des rapports antérieurs, n'ont pas changé depuis la référence : non remesurées.
- Templates Vue : non mesurés (la fiche ne compte que les fonctions et les fichiers).

---

## Verdict partiel : GO CONDITIONNEL

Score **78/100** (60-79), 0 CRITICAL, 0 MAJOR, 4 MINOR, 7 INFO. Lecture alternative hors code déprécié : 78.

Le lot #428 / #381 a rendu trois items non conformes, chacun d'une ligne ou d'un nom : 3.1.1, 3.2.2 et 3.2.3. Remédiation proposée avant le merge dans `main`, environ 45 min :
- renommer les 10 fonctions de 3.1.1 ;
- ramener les 4 fonctions de 31 lignes à 30 ou moins ;
- retirer le paramètre `merger` de `_run_batched_conversion`.

Le score revient alors à **94** (3.3.1 seul non conforme, hors d'atteinte pour 0.7.4).
