# Rapport d'audit : SOLID

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-validation/06-solid.md` (`efc0bc5`, 2026-11-19) : 100/100, 15/15, 0 CRIT / 0 MAJ / 0 MIN / 29 INFO, GO ; complété par `docs/audit/reports/release-0.7.4-plan90/non-regression-01-05-06-09.md` (`8dc0623`, 2026-11-20) : 100, aucun item ne bascule, R2 (`replace_cache` sans appelant) et R5 (import d'un service pair) en INFO.

Arbre audité : checkout local `34c3097`, dont l'arbre (`58aded4`) est identique à celui de `dafaa9f` (vérifié par `git rev-parse`). Référence : fiche `docs/audit/audits/06-solid.md`, barème `docs/audit/master.md` §2, §3, §5.

Méthode : audit complet des 15 items sur l'arbre actuel. J'ai rejoué les trois greps de la fiche et lu `git diff efc0bc5..HEAD` sur `domain/ports.py`, `services/`, `infra/*converter*`, `bootstrap/`. J'ai aussi lu les commits de #428 (`18f33c3`, `181540f`, `5e62154`, `6d82afb`) et de #381 (`7ab290c`). Quatre scripts AST en lecture seule (`ast.parse` des sources, aucun import du projet), lancés par `python3 -I` :

1. `xcheck` : pour chaque classe de `services/`, annotation de chaque paramètre de constructeur, puis suivi de `self._x = param`. Chaque accès `self._x.attr` est ensuite cherché dans la classe annotée et ses bases.
2. `sigcheck` : pour chaque `Protocol` de `domain/ports.py`, comparaison de signature (noms, positionnel/keyword-only, défauts, `async`, `@property`) avec toute classe de `infra/`, `persistence/`, `services/`, `mcp_adapter/` qui porte toutes ses méthodes.
3. `wiring` : chaque appel `Classe(...)` du composition root (`bootstrap/*.py`, `main.py`, `mcp_stdio.py`, `api/deps.py`) contre le constructeur ou les champs de dataclass.
4. `port_callers` : pour chaque méthode de `Protocol`, présence d'un accès `.méthode` dans le code de production hors implémenteurs.

Tests lancés, sans cache (`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`) : `tests/test_analysis_service.py -k batch` (8 passés, dont `test_a_converter_that_cannot_merge_converts_in_one_call`) ; `tests/test_chunk_serialization.py` (7 passés). `tests/test_batch_merge.py` (dont `test_the_local_converter_is_a_page_batch_merger`) est ignoré ici, docling étant absent du venv local ; le job « docling » de la CI le lance (`.github/workflows/ci.yml:85-96`). Ni la suite complète, ni le front, ni l'application n'ont tourné.

Code déprécié pour 0.8.0 (CHANGELOG `[Unreleased]` > Deprecated « Chunking (#422) », `[0.7.3]` > Deprecated « Ingestion ») : il reste dans le périmètre. Chaque écart qui le touche porte la mention « (code déprécié, retiré en 0.8.0) ».

---

## Score de compliance

| Métrique | Valeur |
|----------|--------|
| Items conformes | 15 / 15 (31 / 31 en poids) |
| Score | 100 / 100 |
| Écarts CRITICAL | 0 |
| Écarts MAJOR | 0 |
| Écarts MINOR | 0 |
| Écarts INFO | 25 |

Calcul : `31 / 31 × 100 = 100`. La grille est celle de la référence : un item ne tombe que sur preuve. 6.5.1 est lu en strict (aucun typage `infra`/`persistence`, `TYPE_CHECKING` compris), et 6.5.3 vise les adaptateurs, pas les services entre eux.

**Sensibilité sur 6.3.3** : #428 remplace le drapeau `supports_page_batching` par un test `isinstance(merger, PageBatchMerger)` dans `services/analysis_service.py:463`, que le grep de la fiche remonte. Je le lis comme une question posée à une abstraction (« ce convertisseur offre-t-il aussi le port optionnel ? »), pas comme une différenciation d'implémentations concrètes : 6.3.3 reste conforme (voir INFO 34). **À la lettre** (« pas d'`isinstance()` pour différencier les implémentations »), 6.3.3 tomberait : 29/31 → **94**, 1 MAJ, toujours GO.

**Hors code déprécié** (lecture alternative, pas le score officiel) : **100**. Aucun item ne dépend du code déprécié.

---

## Détail par item

| # | Item | Poids | Conforme | Justification |
|---|------|-------|----------|---------------|
| 6.1.1 | Chaque service a une responsabilité unique | 2 | oui | `ChunkService` n'est plus une façade : 4 dépendances, plus de construction de collaborateurs (`services/chunk_service.py:53-63`). `ChunkPushService` et `DocumentTreeService` sont construits au composition root (`bootstrap/builder.py:389-397`, `:413-418`). #381 sort le formatage camelCase de `ChunkPushService` vers la route. Reste la dette d'`AnalysisService` (614 l.) : édition legacy des chunks et miroir vers le graphe, tous deux dépréciés (INFO 5). |
| 6.1.2 | Chaque store Pinia gère un seul feature | 2 | oui | 13 `defineStore` (14 au plan 90 : le store `chunks` est parti avec l'éditeur de chunks, `520aaf6`). Un par feature, plus `shared/breadcrumb/store.ts`. |
| 6.1.3 | Routes API groupées par ressource | 1 | oui | 56 décorateurs de route dans 11 modules (comme au plan 90), un préfixe par ressource. Aucune route ajoutée par #428 ni #381. |
| 6.1.4 | Aucun module ne cumule des responsabilités hétérogènes | 2 | oui | Aucune I/O dans `services/` (grep `os.`/`open(`/`Path(`/`aiosqlite`/`httpx` : seul `PurePath`, `services/export_service.py:7`). Le SQL de la sonde de santé et du comptage des mots de passe scellés est passé dans `persistence/` (`persistence/database.py:391`, `persistence/store_repo.py:58`). `domain/chunk_serialization.py` ne fait que des formats de chunks stockés. |
| 6.2.1 | Les ports permettent d'ajouter des adaptateurs sans modifier l'existant | 2 | oui | `xcheck` : **238 accès conformes, 0 hors du type annoté**, 0 typage concret, 0 paramètre de constructeur non typé. Le nouveau port `PageBatchMerger` permet d'ajouter un convertisseur à lots sans toucher au service. |
| 6.2.2 | Local/remote extensible via `build_converter()` | 2 | oui | `bootstrap/factories.py:52-66` choisit l'adaptateur ; le service ne connaît que les ports `DocumentConverter` et `PageBatchMerger`. |
| 6.2.3 | Nouveau format d'export sans modifier les endpoints | 1 | oui | `export_document` délègue à `ExportService.export` / `export_edited` et traduit par `to_http_error` (`api/documents.py:129-136`). Le format est dispatché dans le service (`services/export_service.py:83-113`). |
| 6.3.1 | `LocalConverter` / `ServeConverter` interchangeables | 3 | oui | Même port `DocumentConverter` et même signature `convert(file_path, options, *, page_range=None)` (`infra/local_converter.py:194-201`, `infra/serve_converter.py:94-99`). `sigcheck` : 0 écart réel. Le batching est désormais une capacité optionnelle et non plus une méthode morte imposée. Reste INFO 10 (`level=0` côté Serve). |
| 6.3.2 | Pas d'exceptions hors contrat dans les implémentations de ports | 2 | oui | `merge_batches` ne lève pas : il se replie sur `merge_results` en cas d'échec (`infra/local_converter.py:157-179`). Les contrats de `replace_and_select` / `replace_keeping_selection` déclarent `ValueError` et `AnalysisNotSelectableError` (`domain/ports.py:292-322`). Résidu : INFO 14. |
| 6.3.3 | Pas d'`isinstance()`/`type()` pour différencier les implémentations | 2 | oui (voir sensibilité) | Grep de la fiche, 6 résultats : `ingestion_service.py:183` (faux positif, `core_chunk_type(`), 3 validations de payload (`store_service.py:166`, `:170`, `mcp_config_service.py:71`), un mémo résultat/erreur (`parse_loader.py:133`), et **`analysis_service.py:463` `isinstance(merger, PageBatchMerger)`** : un test de capacité contre un `Protocol` du domaine, qui ne nomme aucun adaptateur (INFO 34). |
| 6.4.1 | `DocumentConverter` et `DocumentChunker` séparés | 2 | oui | `domain/ports.py:65` et `:103` ; le port optionnel `PageBatchMerger` (`:81-94`) les sépare encore plus. |
| 6.4.2 | Aucun port n'impose de méthodes inutiles | 2 | oui | **Ce que #428 visait est fait** : `merge_batches` quitte `DocumentConverter` pour `PageBatchMerger` (`domain/ports.py:81-94`), que seul `LocalConverter` implémente (`infra/local_converter.py:203-204`). `ServeConverter` n'a plus de code mort (`infra/serve_converter.py:70-76`). `port_callers` : chaque méthode de `Protocol` a un appelant de production. `replace_cache` (R2 du plan 90) et `save_state` (INFO 30) ont quitté les ports. Résidu au niveau d'un paramètre : INFO 35. |
| 6.5.1 | Les services dépendent de ports | 3 | oui (lecture stricte) | 0 import `infra`/`persistence` dans `services/` (le seul résultat du grep est un commentaire, `services/document_tree_service.py:42`) ; 0 typage sur une classe `infra`/`persistence`, `TYPE_CHECKING` compris. Dépendances concrètes entre services seulement (INFO 25). |
| 6.5.2 | Injection au composition root | 2 | oui | `wiring` : **50 constructions vérifiées, 0 incohérence**. Les services de poussée et d'arbre sont construits dans `bootstrap/builder.py` (INFO 26 soldé). Réserves : adaptateurs construits sur place (INFO 4) et injection par setter non typée (INFO 33). |
| 6.5.3 | Pas d'instanciation d'adaptateurs dans les services | 3 | oui | Grep `LocalConverter\|ServeConverter\|LocalChunker` et `(PreviewCache\|Sqlite\w+\|PdfiumInspector\|PdfPageRasterizer\|LocalDocumentFileStore\|DoclingTreeReader\|DoclingAnalysisEngine\|OllamaProvider\|OpenSearch\w+\|Neo4j\w+)\(` sur `services/` : zéro. |

---

## Focus : 6.4.2 et le port optionnel `PageBatchMerger`

| Question | Constat | Preuve |
|----------|---------|--------|
| `merge_batches` est-il sorti de `DocumentConverter` ? | Oui. Le port n'a plus que `convert` ; le drapeau `supports_page_batching` est supprimé. | `domain/ports.py:65-78` |
| Qui implémente le port optionnel ? | `LocalConverter` seul ; `ServeConverter` ne le déclare pas et n'a plus de `merge_batches`. | `infra/local_converter.py:187-204` ; `infra/serve_converter.py:70-76` |
| Les signatures concordent-elles ? | Oui (`async merge_batches(self, results)`), `sigcheck` sans écart. | — |
| Le service dépend-il d'un adaptateur ? | Non : il importe le `Protocol` du domaine (`services/analysis_service.py:20`) et passe `merger` à `_run_batched_conversion` (`:291-328`). | — |
| Est-ce testé ? | Oui, dans les deux sens : un convertisseur sans `merge_batches` convertit en un appel (`tests/test_analysis_service.py:489`, passé ici) ; `ServeConverter` n'est pas un `PageBatchMerger` (`tests/test_serve_converter.py:520`) ; `LocalConverter` en est un (`tests/test_batch_merge.py:117`, CI avec docling). | — |
| Effet de bord sur les doubles de test | En Python ≥ 3.12, `isinstance` sur un `Protocol` `runtime_checkable` cherche l'attribut par `inspect.getattr_static`. Un `AsyncMock()` n'est donc plus vu comme un fusionneur tant que `merge_batches` n'est pas assigné. Les tests le font explicitement (`converter.merge_batches = AsyncMock(...)`, `18f33c3`). | `tests/test_analysis_service.py` |

---

## Écarts constatés

Aucun écart CRIT, MAJ ou MIN. Les INFO gardent la numérotation de la référence ; les nouveaux commencent à 34.

### [INFO] 34 : test de capacité `isinstance(merger, PageBatchMerger)` dans le service (nouveau, `18f33c3`)

- **Localisation** : `document-parser/services/analysis_service.py:461-466` ; port `document-parser/domain/ports.py:81-94`.
- **Constat** :
  1. **Lecture 6.3.3** : le test distingue en fait `LocalConverter` de `ServeConverter`, et le grep de la fiche le remonte. Mais il interroge une abstraction du domaine, ne nomme aucune classe concrète, et un troisième convertisseur à lots serait pris en charge sans modifier le service. Il remplace un drapeau `supports_page_batching` qui faisait la même distinction et que toutes les passes précédentes jugeaient conforme. Je garde l'item (sensibilité : 94 à la lettre).
  2. **Fragilité** : `runtime_checkable` ne vérifie que la présence du nom `merge_batches`, ni sa signature ni le fait qu'il soit `async`. Un objet qui aurait un `merge_batches` de sens différent serait découpé en lots.
  3. **Ordre** : `_count_pages` ouvre le PDF (pdfium, sous verrou) avant le test de capacité, donc aussi en mode Serve, où le résultat ne sert à rien (`:460-463`, `:431-444`).
- **Remédiation** : décider au composition root, comme le reste de l'injection. `build_converter()` rend le convertisseur et, pour le mode local, le même objet comme `batch_merger: PageBatchMerger | None`. Le service teste alors `self._merger is not None` (plus d'`isinstance`) et ne compte les pages que dans ce cas. Effort XS.

### [INFO] 35 : `page_range` reste sur `DocumentConverter.convert` (nouveau constat, ISP au niveau d'un paramètre)

- **Localisation** : `document-parser/domain/ports.py:72-78` ; `document-parser/infra/serve_converter.py:94-110` ; seul appelant avec `page_range` : `services/analysis_service.py:341` (chemin à lots).
- **Constat** : le contrat du batching est réparti sur deux ports. `PageBatchMerger` porte la fusion, mais le découpage (`page_range`) reste sur le port principal. `ServeConverter` implémente donc un paramètre que l'orchestrateur ne lui passe jamais (il l'implémente correctement, d'où INFO).
- **Remédiation** : à l'occasion, faire porter le découpage par le port optionnel (`convert_pages(file_path, options, page_range)`), ou l'écrire dans la docstring de `DocumentConverter`.

### [INFO] 36 : le format de chunks stocké est encore lu dans quatre modules (nouveau constat ; code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/domain/chunk_serialization.py:1-15` et `docs/architecture/coding-standards.md:55` (« built and read only in `domain/chunk_serialization.py` ») ; lecteurs : `document-parser/services/ingestion_service.py:116-186`, `document-parser/services/analysis_service.py:238-290`, `document-parser/api/analyses.py:206-216`, `document-parser/infra/neo4j/chunk_writer.py:74-79`.
- **Constat** : #381 centralise l'écriture (bien), mais `IngestionService` transforme lui-même les dicts stockés en `IndexedChunk`. Il cumule ainsi le cas d'usage et la connaissance du format, qu'il ne délègue qu'en partie (`core_chunk_type`, `core_source_page`). Rien n'impose un format de plus à un port. C'est une responsabilité éparpillée, d'où INFO sous 6.1.4.
- **Remédiation** : corriger la phrase de `coding-standards.md:55` ; sans objet après 0.8.0.

### [INFO] 37 : `_build_push_item` type le store en `object` (nouveau, `7ab290c` ; code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/services/chunk_push_service.py:322-334` (`store: object | None`, `getattr(store, "slug", None)`, `getattr(store.kind, "value", None)`) ; cache `:268` (`dict[str, object | None]`) ; `Store` déjà importé sous `TYPE_CHECKING` (`:27`).
- **Constat** : la projection dépend d'une forme implicite au lieu de l'entité. Un renommage de champ de `Store` ne serait vu ni par le typage ni par `xcheck`.
- **Remédiation** : `store: Store | None` et des accès directs.

### [INFO] 4 : composition root hétérogène (reconduit, étendu)

- **Localisation** : `document-parser/bootstrap/builder.py:355-361` (`PdfPageRasterizer()`, `PdfiumInspector()`, `PreviewCache()` construits sur place), `:416` (`DoclingTreeReader()` alors que `bootstrap/factories.py:333` a `_build_tree_reader`) ; nouveau : `bootstrap/factories.py:138` (`SqliteStoreRepository()` construit pour le contrôle de démarrage, `6d82afb`).
- **Constat** : sans effet sur le DIP (c'est la racine de composition), mais il y a deux façons de construire le même adaptateur.

### [INFO] 5 : dette SRP d'`AnalysisService` (reconduit ; code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/services/analysis_service.py:238-290` (édition legacy des chunks sur des dicts bruts), `:564-582` (miroir vers le graphe).

### [INFO] 6 : `ParseLoader` expose son dépôt de documents (reconduit)

- **Localisation** : `document-parser/services/parse_loader.py:77-78`.

### [INFO] 8 : `PageRasterizer.crop` détourné en transcodeur (reconduit)

- **Localisation** : `document-parser/services/citation_image_service.py:87` ; `document-parser/infra/page_raster.py:43`.

### [INFO] 9 : découpage SRP de l'adaptateur MCP (reconduit)

- **Localisation** : `document-parser/mcp_adapter/sources_view.py` (103 l.), `sources_card.py` (256 l.), `sources_text.py` (47 l.), `apps.py` (235 l.). Aucun import `infra`/`persistence` dans `mcp_adapter/`. `apps.py` n'a pas été réexaminé au-delà de ce constat.

### [INFO] 10 : `PageElement.level` toujours à 0 côté Docling Serve (reconduit)

- **Localisation** : `document-parser/infra/serve_converter.py:353`.

### [INFO] 11 : `AnalysisEditService` sert de lecteur du résultat actif et tient un cache (reconduit)

- **Localisation** : `document-parser/services/analysis_edit_service.py:71`, `:81`, `:101`, `:104-113`.

### [INFO] 12 : la politique d'éditabilité vit dans le projecteur Docling (reconduit)

- **Localisation** : `document-parser/infra/docling_projector.py:130-146`.

### [INFO] 14 : contrat d'exception du port `AnalysisDocumentEngine` non écrit (reconduit)

- **Localisation** : `document-parser/domain/ports.py:474-501` (aucune clause « Raises »).

### [INFO] 16 : format d'aperçu choisi par un `if` sur une chaîne (reconduit)

- **Localisation** : `document-parser/infra/page_raster.py:35`, `:65`.

### [INFO] 17 : traduction HTTP d'exceptions dépendante de l'ordre (reconduit)

- **Localisation** : `document-parser/api/errors.py:17-31` (« Most specific class first ») ; `document-parser/services/chunk_service.py:162-165` (`ChunkMergeGapError` attrapée avant `ChunkEditingError` ; code déprécié).

### [INFO] 18 : statut HTTP surchargé instance par instance (reconduit)

- **Localisation** : 13 `http_status=` : `services/chunk_push_service.py:166`, `:187`, `:196`, `:218`, `services/chunk_service.py:189`, `:215`, `:219`, `services/parse_loader.py:107`, `:157`, `services/store_service.py:423`, `:429`, `services/version_service.py:55`, `:203`.

### [INFO] 19 : `PagePreviewWithOverlay.vue` multi-rôle (reconduit)

- **Localisation** : `frontend/src/features/document/ui/PagePreviewWithOverlay.vue` (754 l.).

### [INFO] 20 : `PdfiumInspector` sur deux moteurs (reconduit)

- **Localisation** : `document-parser/infra/pdf_inspector.py:15-16`, `:44-56` (pypdfium2 puis `pdfinfo_from_path`).

### [INFO] 22 : sans `PdfInspector`, le découpage en lots est désactivé en silence (reconduit)

- **Localisation** : `document-parser/services/analysis_service.py:438-439`.

### [INFO] 23 : `StoreBackendResolver` et sa fabrique de graphe en `Any` (reconduit ; code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/services/store_backend_resolver.py:86`.

### [INFO] 25 : dépendances concrètes entre services non déclarées (reconduit, réduit)

- **Localisation** : `document-parser/services/chunk_push_service.py:35-36` (`IngestionService`, `StoreBackendResolver`), `services/store_service.py:25` (code déprécié) ; `services/document_tools.py:23-26` ; allow-list `document-parser/tests/test_architecture.py:132-149` (navigation seulement).
- **Constat** : l'import d'exécution `chunk_push_service → ingestion_service` (R5 du plan 90) a disparu, puisque `IngestionSource` est passé dans `domain/value_objects.py:154`. Les dépendances restantes sont sous `TYPE_CHECKING`.

### [INFO] 28 : le port des chunks écrit aussi l'état d'analyse (reconduit, réduit ; code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/domain/ports.py:292-322` (`replace_and_select` / `replace_keeping_selection(ChunkReplacement)`) ; `document-parser/domain/models.py:374-381`.
- **Constat** : préconditions et exceptions désormais écrites dans le port ; le mélange des deux agrégats demeure.

### [INFO] 31 : ajouter une commande d'édition touche plusieurs couches (reconduit, réduit)

- **Localisation** : `document-parser/domain/analysis_editing.py:18-26` (`CommandType`) ; `document-parser/infra/docling_editor.py:116-131` (`if/elif` sur `command_type`) ; `document-parser/persistence/database.py:262` (`CHECK(command_type IN …)`) ; union des modèles dans `api/schemas.py`.
- **Constat** : le `if/elif` de l'API, avec son `else` qui supposait `moveElement`, est remplacé par un `model_dump` générique (`api/analysis_edits.py:91-100`). Restent l'adaptateur, la contrainte SQL et le front.

### [INFO] 32 : attrape-tout de `PreviewService` (reconduit, réduit)

- **Localisation** : `document-parser/services/preview_service.py:121-138`.
- **Constat** : l'`except Exception` → 422 est maintenant limité au bloc de lecture du PDF (`_translate_pdf_read_errors`) ; une erreur hors du bloc répond 500.

### [INFO] 33 : injection par setter non typée (reconduit, réduit)

- **Localisation** : `document-parser/services/analysis_service.py:130-135`, `document-parser/services/chunk_service.py:67-70` (`set_version_recorder(self, version_service)`), appelés par `bootstrap/builder.py:301-302`.
- **Constat** : `set_chunk_promoter` est supprimé et la docstring de `ChunkService` donne la bonne signature à trois arguments. Les deux setters échappent toujours au croisement `xcheck`, qui ne voit que les constructeurs.
- **Remédiation** : un port `VersionRecorder` (`record_on_analysis`, `record_on_rechunk`) pour typer les setters.

---

## Points positifs

- **6.4.2 corrigé à la racine** : le port de conversion n'impose plus de méthode morte ; le batching est une capacité optionnelle, testée dans les deux sens.
- **Services de poussée typés** (#381) : `ChunkPushService` rend des dataclasses gelées, la route fait le mappage. La responsabilité de présentation quitte le service.
- **SQL hors du composition root** (#428, 7.3.3) : la sonde de santé et le comptage des mots de passe scellés sont dans `persistence/`, avec des tests.
- **Plus de façade constructrice** : `ChunkService` passe de 13 à 4 dépendances, et ses anciens collaborateurs sont injectés depuis `bootstrap/builder.py`.
- **Ports allégés** : `replace_cache`, `save_state`, `DocumentMerger`, `VectorStore.get_chunks`, `supports_page_batching` ont disparu, et chaque méthode de port restante a un appelant.
- **Contrats tenus statiquement** : 238 accès de service, 40 appariements port/implémentation (0 écart réel ; les 11 « écarts » sortis sont des homonymes, comme `find_by_id` entre dépôts ou `get` de `PreviewCache`), 50 constructions au composition root, sans incohérence.

---

## Delta vs rapport de référence

**Score** : 100 → **100** (0). **Items** : 15/15 → **15/15**. **Écarts** : 0/0/0/29 (validation) → **0/0/0/25**.

| Item | Validation (`efc0bc5`) | Plan 90 (`8dc0623`) | Arbre de `dafaa9f` |
|------|------------------------|---------------------|--------------------|
| 6.1.1 | oui | oui | **oui, amélioré** (façade `ChunkService` soldée) |
| 6.1.2 | oui (14 stores) | oui (14) | oui (13) |
| 6.1.3 | oui | oui (56 routes) | oui (56) |
| 6.1.4 | oui | oui | oui (SQL de santé passé dans `persistence/`) |
| 6.2.1 | oui (239 accès) | oui | oui (238 accès, 0 hors type) |
| 6.2.2 | oui | oui | oui |
| 6.2.3 | oui | oui | oui |
| 6.3.1 | oui | oui | **oui, amélioré** (plus de méthode morte côté Serve) |
| 6.3.2 | oui | oui | oui |
| 6.3.3 | oui (4 résultats, payload) | oui | oui, **avec un test de capacité nouveau** (INFO 34 ; 94 à la lettre) |
| 6.4.1 | oui | oui | oui |
| 6.4.2 | oui (`merge_batches` en INFO 1) | oui (R2 `replace_cache`) | **oui, INFO 1 et R2 soldés** |
| 6.5.1 | oui | oui | oui |
| 6.5.2 | oui (INFO 26) | oui | **oui, amélioré** (INFO 26 soldé) |
| 6.5.3 | oui | oui | oui |

| Écart de la validation ou du plan 90 | Statut |
|--------------------------------------|--------|
| INFO 1 `merge_batches` imposé à `ServeConverter` | **Résolu** (`18f33c3`) : `domain/ports.py:81-94` |
| INFO 2 `supports_page_batching` propriété/attribut | **Résolu** : drapeau supprimé |
| INFO 3 `health_check` sans appelant, INFO 15 `DocumentMerger` | Résolus au plan 90 |
| INFO 26 `ChunkService` façade | **Résolu** : `services/chunk_service.py:53-63`, `bootstrap/builder.py:389-397`, `:413-418` |
| INFO 27 drapeaux de persistance dans l'agrégat | **Résolu** : agrégat gelé sans drapeau (`domain/models.py:97-141`) |
| INFO 29 export sans `resolve` | **Résolu** : `services/export_service.py:116-121` |
| INFO 30 `save_state` sans client | **Résolu** : retiré du port |
| R2 `replace_cache` sans appelant | **Résolu** : retiré du port (`domain/ports.py:430-452`) |
| R5 import d'exécution d'un service pair | **Résolu** : `IngestionSource` dans le domaine |
| INFO 28, 31, 32, 33, 25 | **Réduits** (voir chaque INFO) |
| INFO 4, 5, 6, 8, 9, 10, 11, 12, 14, 16, 17, 18, 19, 20, 22, 23 | Inchangés (lignes mises à jour) ; INFO 4 étendu à `factories.py:138` |
| Nouveaux | INFO 34 (`isinstance` de capacité), 35 (`page_range` sur le port principal), 36 (format de chunks lu hors du module, déprécié), 37 (`store: object`, déprécié) |

**Régressions** : aucune qui fasse basculer un item. La seule à surveiller : le test `isinstance` introduit par la correction de 6.4.2 (INFO 34). Il tient sous la lecture appliquée et tomberait sous une lecture littérale de 6.3.3.

---

## Points non vérifiés

- Comportement à l'exécution au-delà des 15 tests lancés : ni la suite complète, ni l'application, ni le front, ni un type-checker n'ont tourné.
- `tests/test_batch_merge.py` n'a pas tourné ici (docling absent du venv) : que `LocalConverter` satisfasse `PageBatchMerger` à l'exécution repose sur la lecture du code et sur le job CI qui lance ce fichier.
- Les doubles `AsyncMock`/`MagicMock` sans `spec` échappent à l'analyse statique, comme dans la référence.
- `mcp_adapter/apps.py` n'a pas été relu en détail (INFO 9).

---

## Verdict partiel : GO

Score **100/100**, 15/15 items, **0 CRITICAL**, **0 MAJOR**, 0 MINOR, 25 INFO. #428 fait ce qu'il visait sur 6.4.2 : `merge_batches` quitte le port de conversion pour un port optionnel que seul le convertisseur local implémente, avec des tests dans les deux sens. Les passes depuis la validation soldent neuf INFO (dont la façade `ChunkService` et les méthodes de port sans appelant) et n'en ajoutent que quatre. Point d'attention : la correction remplace un drapeau par `isinstance(merger, PageBatchMerger)`. Je le lis comme un test de capacité conforme à 6.3.3, mais à la lettre l'item tomberait (94, toujours GO). Une injection du fusionneur au composition root (effort XS) lèverait l'ambiguïté. Hors code déprécié : 100.
