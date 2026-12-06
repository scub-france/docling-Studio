# Rapport d'audit : DDD (Domain-Driven Design)

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-final/02-ddd.md` (arbre `a744f48`, 2026-11-19) : 89/100, 14/17, 0 CRIT / 1 MAJ / 12 MIN / 15 INFO, GO

Arbre audité : checkout local `34c3097`, dont l'arbre (`58aded4`) est identique à celui de `dafaa9f` (vérifié par `git rev-parse`). Référence : fiche `docs/audit/audits/02-ddd.md`, barème `docs/audit/master.md` §2, §3, §5.

Méthode : audit complet des 17 items sur l'arbre actuel (lecture du code, `grep`, `git diff a744f48..HEAD` sur `domain/`, `services/`, `persistence/`, `api/`, `frontend/src/features/`, `git show` des commits de #428 et de #381). Exécuté ici, sans cache (`PYTHONDONTWRITEBYTECODE=1`, `-p no:cacheprovider`) : `tests/test_chunk_serialization.py` (7 passés) ; `tests/test_analysis_service.py -k batch` (8 passés). `tests/test_batch_merge.py` est ignoré ici (docling absent du venv local) ; la CI le lance avec docling (`.github/workflows/ci.yml:85-96`). Rien d'autre n'a tourné : ni la suite complète, ni le front, ni l'application.

Règles de comptage du brief, qui diffèrent de la référence : un item est conforme ou non, sans état intermédiaire. Les réserves que la référence classait « [MIN] » sous un item conforme sont ici des **[INFO]**. Les MIN ne comptent donc plus que les items de poids 1 non conformes. Cela explique la baisse du nombre de MIN (12 → 2) : le code n'y est pour rien.

Code déprécié pour 0.8.0 (CHANGELOG, `[Unreleased]` > Deprecated « Chunking (#422) » et `[0.7.3]` > Deprecated « Ingestion ») : il reste dans le périmètre. Chaque écart qui le touche porte la mention « (code déprécié, retiré en 0.8.0) ». Tout `domain/chunk_serialization.py`, `ChunkPushService` et ses objets valeur, les routes chunk/rechunk/diff, les instantanés de chunks des versions, les stores et l'ingestion sont dépréciés.

---

## Score de compliance

| Métrique | Valeur |
|----------|--------|
| Items conformes | 14 / 17 (32 / 36 en poids) |
| Score | 89 / 100 |
| Écarts CRITICAL | 0 |
| Écarts MAJOR | 1 |
| Écarts MINOR | 2 |
| Écarts INFO | 17 |

Score = 32 / 36 × 100 = 88,9 → **89**. Items non conformes : 2.3.1 (poids 2), 2.2.4 (1), 2.3.3 (1).

**Lecture appliquée pour 2.3.1** : la lecture stricte de la référence. L'item reste **non conforme**. #428 corrige l'identifiant : `job_id`/`jobId` passe de 94 occurrences dans le code de production backend et 19 dans `frontend/src` (à `3072da2`) à **0**. Mais le concept « analyse » garde deux noms pour son instance (`job` ×143 dans `api/` et `services/`, l'entité `AnalysisJob`, `EditorSnapshot.job`). Et rien n'a bougé sur ce qui faisait le MAJ de la référence : les noms « active » et « current », des types de ports coupés selon le contenu, des homonymes dans le front, « version ».

**Lecture alternative** (la barre est la remédiation en quatre étapes de la validation plus un identifiant unique ; le reste passe en INFO) : 2.3.1 conforme, 34/36 → **94**, 0 MAJ.

**Hors code déprécié** (lecture alternative, pas le score officiel) : **89**. Aucun des trois items non conformes ne tient au seul code déprécié.

### Métriques de périmètre (`a744f48` → arbre de `dafaa9f`)

| Mesure | a744f48 | dafaa9f |
|--------|---------|---------|
| Modules `document-parser/domain/*.py` | 28 | 29 (+`chunk_serialization.py`) |
| Dataclasses `frozen=True` dans `domain/` | 68 | 76 |
| Dataclasses mutables dans `domain/` | 7 | 7 (6 entités + `GraphPayload`) |
| `Protocol` dans `domain/ports.py` | 32 | 32 (−`DocumentMerger` au plan 90, +`PageBatchMerger` dans #428) |
| Imports `docling` dans `domain/` + `services/` | 0 | 0 |
| `domain/models.py` | 415 l. | 445 l. |
| `job_id`/`jobId` en production (`document-parser/` hors `tests/`) | 95 | **0** |
| `job_id`/`jobId` dans `frontend/src` | 19 | **0** |
| `jobId` dans `e2e/` (Karate) / `job_id` dans `document-parser/tests/` | 46 / 42 | 46 / 41 |
| `\bjob\b` hors `AnalysisJob` dans `api/` + `services/` | 146 | 143 |
| Classes `*Manager/Handler/Processor/Helper/Util` | 0 | 0 |

---

## Évaluation item par item

| # | Item | Poids | Conforme | Justification |
|---|------|-------|----------|---------------|
| 2.1.1 | Contextes métier identifiés et isolés | 3 | OUI | Document, analyse, édition (`domain/analysis_editing.py`), navigation et citation (`navigation.py`, `source_map.py`, `quote_location.py`), chunking (`chunk_editing.py`, `chunk_serialization.py`), raisonnement, stores et ingestion. Le nouveau `chunk_serialization.py` n'importe que `domain.models` et `domain.value_objects`. Les quatre objets valeur de poussée sont rangés dans le module partagé `value_objects.py` et non dans un module du contexte : INFO 1. |
| 2.1.2 | Pas de god object partagé | 3 | OUI | `models.py` : 445 l. (+30 : `AnalysisOutput`, `ChunkReplacement`, `resolve_selection_after_restore`). `value_objects.py` : 332 l. Aucune classe n'agrège plusieurs contextes. |
| 2.1.3 | Frontières explicites (DTOs, contrats) | 2 | OUI | Amélioré : `ChunkPushService` rend des dataclasses (`ChunkDiff`, `ChunkPushOutcome`, `ChunkPushPage`, `domain/value_objects.py:165-208`) que la route mappe vers `api/schemas.py` (`api/document_chunks.py:207-210`, `:224-227`, `:247-265`), au lieu de dicts en camelCase. `IngestionSource` est passé dans le domaine (`value_objects.py:154`). Restent : `EditorSnapshot.job` forgée (INFO 4), des contrats en tuples (INFO 10), et le format de chunks stocké, que l'API sert tel quel et que le front relit (INFO 2, déprécié). |
| 2.1.4 | Le frontend respecte les mêmes contextes | 2 | OUI | Corrigé depuis la référence : `features/document/api.ts` n'appelle plus `/analysis-editor` (la seule occurrence est `features/analysis-editor/api.ts:17`). Les imports entre features passent par l'index public (`@/features/analysis`, `@/features/document`), par exemple `features/reasoning/store.ts:3` et `features/chunking/ui/ChunkPanel.vue:216`. |
| 2.2.1 | Entités = identité + cycle de vie | 2 | OUI | `Document` (`transition_to`), `AnalysisJob` (`mark_running`/`mark_completed`/`mark_failed`, `domain/models.py:228-262`), `Chunk`, `DocumentVersion`, `DocumentStoreLink`, `Store`. Réserve : `EditorSnapshot` forge un `AnalysisJob` `working:{doc}:{base}` (INFO 4). |
| 2.2.2 | Value objects immutables | 2 | OUI | 76 dataclasses gelées. Les quatre nouveaux VO sont gelés et définis par leurs attributs. Réserves : `SourceHop` est modifié après construction (`domain/source_map.py:196`, `hop.cited.append`) et `GraphPayload` n'est pas gelé (`value_objects.py:319`, déprécié, jamais modifié) (INFO 5). |
| 2.2.3 | Pas de persistence dans les VO | 3 | OUI | Aucune méthode `save`/`update`/`persist` sur un VO ; `AnalysisJob.update_progress` (`models.py:247`) est une transition d'entité. `chunk_serialization.py` ne contient que des fonctions pures, sans I/O. Il fixe un format de stockage dans le domaine (INFO 2). |
| 2.2.4 | Entités porteuses de comportement | 1 | **NON** | `EditStream` (`domain/analysis_editing.py:70-76`) reste un sac de quatre champs sans méthode, et ses règles restent des fonctions libres (`:164-196`, `:227`). Voir [MIN]. |
| 2.3.1 | Vocabulaire cohérent domain / services / API / frontend | 2 | **NON** | Réduit : identifiant unifié (`analysis_id`/`analysisId`), « default » et `workspaceLatestAnalysis` supprimés, `docs/user-guide.md:119` corrigé. Restent : l'instance d'analyse nommée `job`, active/current, les types de ports, des homonymes front, « version ». Voir [MAJ]. |
| 2.3.2 | Noms du domaine, pas génériques | 1 | OUI | 0 classe générique. Les nouveaux noms viennent du domaine : `ChunkDiff`, `ChunkPushOutcome`, `dump_version_chunks`, `version_chunk_to_chunk`. Le terme « chunk core » est défini dans la docstring du module (`chunk_serialization.py:6-11`). |
| 2.3.3 | Statuts métier explicites | 1 | **NON** | Inchangé : `STATUS_PATH/READ/CITED` (`domain/source_map.py:44-46`), `STATUS_UNREAD` (`domain/source_bar.py:20`), `operation: str` (`services/analysis_edit_service.py:301`), `EditorElement.type: str` (`domain/analysis_editing.py:90`). Nouveau : `ChunkDiff.status: str  # "added" \| …` (`value_objects.py:170`, déprécié). Voir [MIN]. |
| 2.4.1 | Chaque agrégat a une racine claire | 2 | OUI | `DocumentAnalysisState` (`models.py:97-141`) pour l'état du document, `AnalysisJob` pour l'analyse, `EditStream` et ses commandes indexés par `analysis_id`. |
| 2.4.2 | Invariants protégés dans le domaine | 3 | OUI | « Terminée et du document » : `AnalysisJob.can_be_current_of` (`models.py:219`), appelée par le résolveur, la restauration, l'arbre et l'export. Les règles de succession (`resolve_selection_after_deleting`, `:129`) et de restauration (`resolve_selection_after_restore`, `:164`) sont dans le domaine. « La source appartient au document » n'est vérifiée que par le dépôt (`persistence/chunk_repo.py:162-163`) : INFO 3. |
| 2.4.3 | Modifications via la racine | 2 | OUI | Les écritures passent par des opérations nommées du dépôt (`complete_and_select`, `delete`, `replace_and_select`, `replace_keeping_selection`), et le SQL de l'état n'existe qu'une fois (`persistence/document_analysis_repo.py:72-103`). La racine n'a pas de méthode d'écriture, et la règle du rechunk n'est écrite qu'en SQL et dans le contrat du port (`domain/ports.py:308-322`) : INFO 3. |
| 2.5.1 | Repositories manipulent des entités | 2 | OUI | Les dépôts rendent des entités ou des VO (`_row_to_job`, `_row_to_state`, `ChunkPush`). `count_sealed_passwords` rend un `int` (`persistence/store_repo.py:58`). Réserve : `AnalysisJob` partiellement hydratée (INFO 6). |
| 2.5.2 | Anti-corruption HTTP (Pydantic → domaine) | 2 | OUI | Les routes construisent les objets du domaine ou des cas d'usage (`EditCommand`, `CommandActivation`, `StoreDraft`, `IngestionSource`). Les options d'analyse passent en dict validé par Pydantic, puis le service les convertit en `ConversionOptions` / `ChunkingOptions`, comme avant. |
| 2.5.3 | Infra ne leake pas ses types vers services | 3 | OUI | 0 import Docling dans `services/` et `domain/`. Le schéma JSON Docling est toujours lu dans le domaine (`domain/document_tree.py:77-142`) : INFO 7. |

---

## Écarts constatés

### [MAJ] 2.3.1 : un identifiant pour l'analyse, mais toujours plusieurs noms pour le concept (réduit)

- **Localisation** :
  - **résolu par #428** : `job_id` → `analysis_id` dans le port, le dépôt et le service (`domain/ports.py:393-423`, `persistence/analysis_repo.py:115-205`, `services/analysis_service.py`) ; `jobId` → `analysisId` dans `features/analysis`, `features/chunking`, `features/ingestion` (`frontend/src/features/chunking/api.ts:5-26`, `features/ingestion/api.ts:14`). Grep à l'arbre audité : 0 `job_id`/`jobId` dans `document-parser/` hors `tests/`, 0 dans `frontend/src`. Le contrat HTTP n'a jamais exposé `jobId` pour les analyses (champ `id`, paramètre `analysisId`), il n'y a donc pas de compatibilité à documenter ;
  - **résolu depuis la référence** : `_resolve_default_analysis` → `_load_exported_analysis` / `_load_current_edited` (`services/export_service.py:128-145`) ; `workspaceLatestAnalysis` et le commentaire faux de `store.ts` supprimés avec le chemin workspace (`1ad4846`) ; `docs/user-guide.md:119` ajoute « that has a Docling document » ;
  - **l'instance d'analyse s'appelle encore `job`** : entité `AnalysisJob` (`domain/models.py:195`) ; 143 `job` dans `api/` + `services/` ; 12 chargements `job = await …find_by_id(analysis_id)` contre 3 `analysis = …` (`services/export_service.py:136`, `services/version_service.py:183`) ; `EditorSnapshot.job` (`domain/analysis_editing.py:139`) ; `_load_completed_job` (`services/analysis_service.py:229`), ajouté par #428 lui-même (`5e62154`, la veille du renommage) ; 8 messages de log « job %s » (`analysis_service.py:226`, `:308`, `:318`, `:325`, `:376`, `:378`, `:542`, `:590`). Les docstrings de routes « analysis job » (`api/analyses.py:51`, `:98`, `:143`, `:200`) deviennent les descriptions OpenAPI (comportement par défaut de FastAPI, non vérifié ici sur le document généré). Aucun glossaire ne dit que `AnalysisJob`/`analysis_jobs` est le nom historique d'une analyse ;
  - **active / current** (inchangé) : « The active analysis is the document's current analysis » (`domain/models.py:102-103`), « current (active) » (`:216`) ; `current_analysis_id` côté API (`api/schemas.py:130`), « no active analysis » côté service (`services/analysis_edit_service.py:112`, `:260`) ;
  - **types de ports coupés selon le contenu** (inchangé) : `CurrentAnalysisReader` rend l'original (`domain/ports.py:213`), `ActiveAnalysisResultReader` l'édité (`:455`), injecté sous le nom `active_result_service` (`services/chunk_service.py:57`, `services/export_service.py:47`, `services/document_tree_service.py:37`) ;
  - **homonymes front** (inchangés) : `workspaceActiveAnalysis` est « The analysis the Parse view shows » (`frontend/src/features/document/store.ts:14-15`), pas l'analyse active du document ; le commentaire `:31` parle de « the active analysis's pagesJson » ; `analysisStore.currentAnalysis` est l'analyse ouverte (`features/analysis/store.ts:32`) ;
  - **« version »** (inchangé) : `version_id` désigne un id d'analyse (`services/parse_loader.py:50`, `:90-118` ; `mcp_adapter/server.py:172`, `:194`), à côté de l'entité `DocumentVersion` (`domain/models.py:411`).
- **Constat** : l'identifiant a désormais un seul nom de bout en bout, ce qui était la cible de #428. Le concept, lui, en garde plusieurs. Dans un même service, la même entité se lit `job` ou `analysis` selon la méthode. Le couple active/current reste déclaré synonyme au lieu d'être tranché. Et les homonymes front et « version » relevés par la référence n'ont pas bougé. C'est précisément le cas que la fiche cite (« pas "job" d'un côté et "analysis" de l'autre »).
- **Règle violée** : 2.3.1 (poids 2). Code qui reste en 0.8.0.
- **Remédiation (la moins chère d'abord)** : (1) renommer les variables `job` → `analysis` dans `api/` et `services/`, `_load_completed_job` → `_load_completed_analysis`, `EditorSnapshot.job` → `analysis`, les logs et docstrings de routes (effort S, sans effet sur le contrat) ; (2) une ligne dans `docs/architecture/coding-standards.md` : « `AnalysisJob` / `analysis_jobs` : nom historique de l'entité Analyse ; renommage en 0.8.0 » ; (3) retenir « active » et renommer `CurrentAnalysisReader` / `ActiveAnalysisResultReader` en `ActiveAnalysisReader` (original) / `ActiveEditedResultReader` (ou fondre les deux) ; (4) `workspaceActiveAnalysis` → `workspaceAnalysis` ; (5) « version » côté MCP : à traiter en 0.8.0, puisque c'est un contrat public.

### [MIN] 2.2.4 : `EditStream` reste anémique (inchangé)

- **Localisation** : `document-parser/domain/analysis_editing.py:70-76` ; règles en fonctions libres `:164-196` (`hash_command`, `get_last_sequence`, `hash_command_stream`), `:227` (`check_expected_sequence`).
- **Constat** : le flux d'édition est l'agrégat durable de l'éditeur (« The edit stream is the durable user intent », `:3`), mais il ne porte aucune des règles qui le gouvernent. Les chunks dépréciés montrent la même chose : `ChunkService.update_chunk` modifie `chunk.text` directement (`services/chunk_service.py:108-110`, déprécié).
- **Règle violée** : 2.2.4 (poids 1). Code qui reste.
- **Remédiation** : `EditStream.append(commands, expected_sequence)` et `EditStream.accepts_base(hash)`.

### [MIN] 2.3.3 : statuts et genres en chaînes nues (inchangé, un cas de plus)

- **Localisation** : `document-parser/domain/source_map.py:44-46`, `:116`, `:137` ; `document-parser/domain/source_bar.py:20-22`, `:33` ; `document-parser/services/analysis_edit_service.py:301` (`operation: str`) ; `document-parser/domain/analysis_editing.py:90`, `:103` (`type: str`) ; nouveau dans #381 : `document-parser/domain/value_objects.py:170` (`ChunkDiff.status: str`) et `:195` (`ChunkPushEntry.store_kind: str | None` au lieu de `StoreKind`) (code déprécié, retiré en 0.8.0).
- **Constat** : #381 a transformé le dict en dataclass sans typer le statut, qui garde ses quatre valeurs dans un commentaire (`"added" | "modified" | "unchanged" | "removed"`).
- **Règle violée** : 2.3.3 (poids 1). Le gros des cas est dans du code qui reste (carte des sources MCP, éditeur).
- **Remédiation** : `SourceStatus`, `OutlineNodeKind` en `StrEnum` ; `Literal["preview", "save", "replay"]` ; `ChunkDiffStatus` en `StrEnum` (ou `Literal`) ; `store_kind: StoreKind | None`.

### [INFO] 1. Les nouveaux objets valeur de poussée sont bien formés mais rangés hors de leur contexte (code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/domain/value_objects.py:162-208` ; producteur `document-parser/services/chunk_push_service.py:83-112`, `:157-159`, `:244-280`, `:322-334` ; consommateur `document-parser/api/document_chunks.py:207-265`.
- **Constat** : `ChunkDiff`, `ChunkPushOutcome`, `ChunkPushEntry` et `ChunkPushPage` sont gelés, comparés par valeur et sans persistance, donc conformes à 2.2.2 et 2.2.3. Trois remarques :
  - ce sont des résultats de cas d'usage (`ChunkPushPage` porte `limit`/`offset`, `ChunkPushEntry` reprend l'`id` de l'entité `ChunkPush`), rangés dans le module partagé dont la docstring dit « for document conversion » (`value_objects.py:1`), et non à côté de `ChunkPush` (`domain/models.py:385`) ;
  - `_build_push_item(push, store: object | None)` lit le store par `getattr` (`chunk_push_service.py:322-330`) alors que `Store` est déjà importé pour le typage (`:27`) : le contrat entre l'entité et la projection n'est pas typé ;
  - `ChunkPushEntry.store_kind` perd le type `StoreKind` (voir le MIN 2.3.3).
- **Remédiation** : à 0.8.0 ces types disparaissent avec la poussée. Pour le principe : un module de contexte (`domain/chunk_push.py`) et `store: Store | None`.

### [INFO] 2. `chunk_serialization` n'est pas le seul lecteur du format stocké, que l'API sert tel quel (code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/domain/chunk_serialization.py:1-15` (« built and read only here », « The API never returns these dicts as they are ») ; `docs/architecture/coding-standards.md:55` (même affirmation) ; lecteurs hors module : `document-parser/api/analyses.py:206-216` (`_stored_chunk_to_response` lit `sourcePage`, `tokenCount`, `bboxes`, `modified`, `deleted`), `document-parser/services/analysis_service.py:238-290` (éditions legacy sur des dicts bruts : `text`, `modified`, `deleted`), `document-parser/services/ingestion_service.py:116-186` (lit `deleted`, `text`, `bboxes`, `headings` ; seuls `chunkType` et `sourcePage` passent par le module), `document-parser/infra/neo4j/chunk_writer.py:74-79` (`tokenCount`, `docItems`, `selfRef`), `document-parser/services/version_service.py:146` (le `json.loads` de la liste est dans le service) ; servi tel quel : `AnalysisResponse.chunks_json` (`api/analyses.py:36`, `api/schemas.py:149`), relu par le front avec les clés de stockage (`frontend/src/features/analysis/store.ts:64-70`, `frontend/src/shared/types.ts:114-122`).
- **Constat** : le module centralise bien l'**écriture** des deux formats (trois écrivains, avec des tests qui figent les clés et relisent une version au format 0.7.3, `tests/test_chunk_serialization.py`, 7 passés ici). Mais la lecture du « chunk core » reste éparpillée dans cinq fichiers. Et le format stocké fait partie du contrat HTTP, puisque `chunksJson` sort tel quel et que le front le parse. Le domaine nomme aussi les colonnes (`analysis_jobs.chunks_json`, `document_versions.chunks_snapshot`) : c'est un savoir de persistance, cohérent toutefois avec des entités qui portent déjà ces champs sérialisés (`AnalysisJob.chunks_json`, `DocumentVersion.chunks_snapshot`).
- **Remédiation** : corriger la docstring et `coding-standards.md` (« écrit ici ; lu aussi par … ») ; si le code survivait à 0.8.0 : `read_chunk_cores(json) -> list[ChunkCore]` utilisé par les cinq lecteurs.

### [INFO] 3. Agrégat `DocumentAnalysisState` : invariants tenus, racine en lecture seule (inchangé ; la moitié « source des chunks » est dépréciée)

- **Localisation** : `document-parser/domain/models.py:97-141` ; `document-parser/persistence/chunk_repo.py:136-175` ; `document-parser/persistence/analysis_repo.py:207-238` ; `document-parser/services/version_service.py:189-198` ; `document-parser/services/analysis_edit_service.py:342-349`.
- **Constat** : la racine ne vérifie pas à la construction que `chunk_source.document_id == document_id` (seul le dépôt le refuse, `chunk_repo.py:162-163`). Elle n'a aucune méthode d'écriture. La règle du rechunk n'existe qu'en SQL (`ON CONFLICT DO NOTHING`) et dans le contrat du port (`domain/ports.py:308-322`). `are_chunks_stale` est réécrite dans le service pour le cas sans source (`analysis_edit_service.py:346-349`). La restauration lit l'état hors transaction (`version_service.py:193`), puis écrit par `write_selection`. Ce qui est résolu depuis la référence : le rechunk dont l'analyse disparaît répond 409 et non plus 500 (`services/chunk_service.py:228-233`).
- **Remédiation** : `__post_init__` sur `DocumentAnalysisState` et `ChunkReplacement` ; décisions d'écriture rendues par la racine (`state.after_restore(...)`).

### [INFO] 4. `EditorSnapshot` fabrique un `AnalysisJob` à identité forgée (inchangé)

- **Localisation** : `document-parser/services/analysis_edit_service.py:324-340` (`id=f"working:{document.id}:{base.id}"`) ; publié par le port `ActiveAnalysisResultReader` (`domain/ports.py:455`) et lu par `.job` dans `services/chunk_service.py:192`, `:216`, `services/export_service.py:143`, `:152`, `services/document_tree_service.py:61`.

### [INFO] 5. Immutabilité des VO : un VO modifié, un VO non gelé

- **Localisation** : `document-parser/domain/source_map.py:196` (`hop.cited.append(anchor.uri)` sur un `SourceHop` gelé, pendant la construction de la carte) ; `document-parser/domain/value_objects.py:319` (`GraphPayload`, `@dataclass` sans `frozen`, jamais modifié ; code déprécié, retiré en 0.8.0). Plus généralement, les listes des VO gelés (`items`, `cited`, `bboxes`) restent modifiables.

### [INFO] 6. `AnalysisJob` partiellement hydratée (inchangé)

- **Localisation** : `document-parser/persistence/analysis_repo.py:17-35` (colonnes absentes → `None`), `:77-100` (résumés sans contenu).

### [INFO] 7. Le schéma JSON Docling est lu dans le domaine (inchangé)

- **Localisation** : `document-parser/domain/document_tree.py:77-142` (`body`, `$ref`/`cref`, `label`, `self_ref`) ; garde d'architecture sur les imports seulement (`tests/test_architecture.py:188-189`).

### [INFO] 8. « Document introuvable » : six classes (inchangé)

- **Localisation** : `document-parser/services/chunk_errors.py:30`, `services/navigation_errors.py:21`, `services/preview_service.py:27`, `services/analysis_service.py:49`, `services/export_service.py:91` (`ExportNotFoundError("Document not found")`), `domain/analysis_editing.py:211` ; plus `VersionServiceError(..., http_status=404)` (`services/version_service.py:203`) et `ValueError` (`services/analysis_service.py:147`).

### [INFO] 9. « Historique » nomme trois choses (inchangé)

- **Localisation** : liste d'analyses (`frontend/src/features/history/api.ts:2-5`, alias `fetchHistory`/`deleteHistoryEntry`) ; commandes d'édition (`domain/analysis_editing.py:62`, `EditHistoryEntry`) ; versions du document dans les commentaires (`services/chunk_service.py:65`, `:183-185`, `services/analysis_service.py:127`, `:546`, `services/version_service.py:7`).

### [INFO] 10. Contrats inter-couches en tuples (inchangé, déplacé)

- **Localisation** : `document-parser/domain/element_reader.py:59-64` (`pick_within_budget` → tuple de quatre, déplacé depuis `navigation.py`) ; `document-parser/services/document_service.py:150-152` (`find_with_store_links`, déprécié) ; `document-parser/services/source_service.py:94-95`, `:179`, `:280`.

### [INFO] 11. Règles de citation dans le service (inchangé)

- **Localisation** : `document-parser/services/citation_service.py:74-90` (contrôle de longueur des citations) ; le reste de la localisation est dans le domaine (`domain/quote_location.py:22`).

### [INFO] 12. `currentAnalysisId` vaut `null` pour deux raisons (inchangé)

- **Localisation** : `document-parser/api/schemas.py:130` ; `frontend/src/shared/types.ts:51` ; `CHANGELOG.md` (« always `null` » sur la liste et l'upload).

### [INFO] 13. Repli du résolveur et rattrapage 0.7.3 ne choisissent pas tout à fait pareil (inchangé)

- **Localisation** : `document-parser/persistence/analysis_repo.py:249-269` (exige un parse) contre `document-parser/persistence/database.py:316-320` (préfère un parse, accepte sans).

### [INFO] 14. « Analyse active » sans écran (inchangé)

- **Localisation** : aucune requête front vers les routes de versions (grep `/versions` dans `frontend/src` : vide) ; seule la doc dit à l'utilisateur ce qu'est l'analyse active (`docs/user-guide.md:104`).

### [INFO] 15. `hash_result` vit dans le module de l'éditeur (inchangé)

- **Localisation** : `document-parser/domain/analysis_editing.py:146`, importé par `services/chunk_service.py:21`.

### [INFO] 16. Les tests parlent encore de `job_id` / `jobId` (hors cible de la fiche)

- **Localisation** : 41 occurrences dans `document-parser/tests/` (par exemple `tests/test_analysis_service.py:43-103`, `tests/navigation_fixtures.py`) ; 46 `jobId` dans `e2e/` (`e2e/api/src/test/resources/common/helpers/analyze.feature:4` « returns { jobId, response } », `e2e/CONVENTIONS.md:41`, `:123`).
- **Constat** : ce sont des noms de variables de test, qui ne touchent pas le contrat. Mais `e2e/CONVENTIONS.md` les enseigne aux nouvelles specs.

### [INFO] 17. Inchangés

`PreviewImageKey` technique (`domain/ports.py:183`) ; statut HTTP porté par les erreurs de service ; ports « service vers service » (`CurrentAnalysisReader` est implémenté dans `services/current_analysis.py`) ; enum du domaine publiée dans le contrat MCP.

---

## Points positifs

- **Un seul nom pour l'identifiant d'analyse**, de la base au front : 0 `job_id`/`jobId` en production, contrat HTTP inchangé, tests adaptés (`0c958f9`, `181540f`).
- **Les services ne rendent plus de dicts en camelCase** pour la poussée : quatre dataclasses gelées, mappées dans la route ; les tests d'API comparent des corps entiers (`7ab290c`).
- **Écriture des formats de chunks stockés en un seul endroit**, avec des tests qui figent les clés et relisent une version au format 0.7.3 (`tests/test_chunk_serialization.py`, 7 passés ici).
- **`IngestionSource` passe dans le domaine** : la dépendance d'exécution `chunk_push_service → ingestion_service` relevée au plan 90 (R5) disparaît (`services/chunk_push_service.py:17-23`).
- **La feature `document` n'appelle plus l'endpoint de l'éditeur**, et le mot « default » a disparu de l'export.
- **La règle de restauration est revenue dans le domaine** (`resolve_selection_after_restore`, `domain/models.py:164`), et le rechunk qui perd son analyse répond 409.

---

## Delta vs rapport de référence (`a744f48`)

**Score** : 89 → **89** (0). Items conformes : 14/17 → 14/17. Écarts : 0 CRIT / 1 MAJ / 12 MIN / 15 INFO → **0 CRIT / 1 MAJ / 2 MIN / 17 INFO**. La baisse des MIN vient de la règle de comptage du brief (réserves sous un item conforme = INFO), pas du code. Aucun item ne bascule.

| Item / écart de la référence | Statut à l'arbre de `dafaa9f` | Preuve |
|------------------------------|-------------------------------|--------|
| 2.1.1, 2.1.2, 2.2.3, 2.4.1, 2.5.2 | Inchangés (OUI) | voir le tableau des items |
| 2.1.3 (OUI, [MIN] tuples, `EditorSnapshot`) | Inchangé (OUI), **amélioré** : services de poussée typés ; nouvelle réserve sur le format servi tel quel (INFO 2) | `api/document_chunks.py:207-265` |
| 2.1.4 (OUI, [MIN] document → éditeur) | **Corrigé** : réserve levée | `features/document/api.ts` (aucun appel à `/analysis-editor`) |
| 2.2.1 (OUI, [MIN] `EditorSnapshot`) | Inchangé, réserve en INFO 4 | `services/analysis_edit_service.py:326` |
| 2.2.2 (OUI, [MIN] `SourceHop`) | Inchangé, réserve en INFO 5 ; 4 nouveaux VO gelés | `domain/source_map.py:196` |
| 2.2.4 (NON) | **Inchangé** | `domain/analysis_editing.py:70-76` |
| 2.3.1 (NON, MAJ) | **Réduit, toujours NON** : identifiant unifié, « default » et `workspaceLatestAnalysis` supprimés, user-guide corrigé ; restent `job`, active/current, types de ports, homonymes front, « version » | `domain/ports.py:213`, `:455` ; `store.ts:14-15` ; `analysis_service.py:229` |
| 2.3.2 (OUI) | Inchangé | — |
| 2.3.3 (NON) | **Inchangé**, un cas de plus (`ChunkDiff.status`, déprécié) | `value_objects.py:170` |
| 2.4.2 (OUI, [MIN] source non vérifiée) | Inchangé, réserve en INFO 3 | `chunk_repo.py:162-163` |
| 2.4.3 (OUI, [MIN] racine sans écriture) | Inchangé ; la règle de restauration revient dans le domaine, celle du rechunk n'est plus qu'en SQL (constaté au plan 90) | `models.py:164` ; `ports.py:308-322` |
| 2.5.1 (OUI, [MIN] hydratation partielle) | Inchangé, INFO 6 | `analysis_repo.py:17-35` |
| 2.5.3 (OUI, [MIN] schéma Docling) | Inchangé, INFO 7 | `document_tree.py:77-142` |
| [MIN] « Historique » ×2 + commentaires | Inchangé, INFO 9 | `features/history/api.ts:2-5` |
| [MIN] « Document introuvable » ×6 | Inchangé, INFO 8 | `services/chunk_errors.py:30` |
| [MIN] Règles de citation dans les services | Inchangé, INFO 11 | `citation_service.py:74-90` |
| [INFO] Rechunk → 500 si l'analyse disparaît | **Résolu** (409) | `services/chunk_service.py:228-233` |
| [INFO] Restauration lit l'état hors transaction | Inchangé (fondu dans INFO 3) | `version_service.py:193` |
| [INFO] `currentAnalysisId` à deux sens | Inchangé, INFO 12 | `api/schemas.py:130` |
| [INFO] Message d'erreur du créneau `current_analysis` | **Résolu** (« Current analysis service not available ») | `api/deps.py:47` |
| [INFO] Repli vs rattrapage 0.7.3 | Inchangé, INFO 13 | `database.py:316-320` |
| [INFO] Restaurer une version : API seule | Inchangé, INFO 14 | — |
| [INFO] `hash_result` dans l'éditeur | Inchangé, INFO 15 | `analysis_editing.py:146` |

**Régressions** : aucune qui fasse basculer un item. Petites : `ChunkDiff.status` en `str` (déprécié) ; `_load_completed_job`, un nouveau nom en « job » introduit par #428 (`5e62154`) ; la docstring de `chunk_serialization.py` et `coding-standards.md:55` affirment une centralisation de la lecture qui n'existe pas (INFO 2).

### Focus #428 et #381

| Point demandé | Constat | Preuve |
|---------------|---------|--------|
| `analysis_id` partout, plus de `job_id`/`jobId` hors compatibilité documentée | **Oui pour l'identifiant** en production (backend 94 → 0, front 19 → 0). Aucune compatibilité à documenter : le contrat HTTP n'a jamais exposé `jobId` pour les analyses (le `jobId` → `pushId` de 0.6.x est documenté dans le CHANGELOG). Restes hors production : 41 dans les tests backend, 46 dans `e2e/` | `git grep` à `3072da2` et à l'arbre audité |
| Un nom par concept | **Non** : l'instance reste `job` (143), et active/current, les ports, les homonymes front et « version » sont inchangés | voir [MAJ] |
| `ChunkDiff`, `ChunkPushOutcome`, `ChunkPushEntry`, `ChunkPushPage` | Gelés, par valeur, sans persistance ; frontière service → API typée. Placement dans le module partagé, `status`/`store_kind` en `str`, `store: object` (INFO 1, MIN 2.3.3) | `value_objects.py:162-208` |
| `domain/chunk_serialization.py` | Pur, sans I/O, dépend du seul domaine ; écriture centralisée et testée. Lecture encore éparpillée, format servi tel quel par l'API (INFO 2) | `chunk_serialization.py:1-115` |

---

## Points non vérifiés

- La suite complète (backend et front) et l'application n'ont pas tourné ici. Seuls `tests/test_chunk_serialization.py` et le sous-ensemble « batch » de `tests/test_analysis_service.py` ont été exécutés.
- Le document OpenAPI n'a pas été généré : que les docstrings « analysis job » y apparaissent repose sur le comportement par défaut de FastAPI.
- Le comportement du front (homonymes `workspaceActiveAnalysis` / `currentAnalysis` à l'écran) est établi par lecture du code.

---

## Verdict partiel : GO

Score **89** ≥ 80, 0 CRIT, 1 MAJ (seuil bloquant : > 3). #428 fait ce qu'il visait sur 2.3.1 : l'identifiant d'analyse a un seul nom du dépôt au front. Mais l'item reste non conforme sous la lecture de la référence, parce que le concept garde plusieurs noms (`job`/`analysis`, active/current, homonymes front, « version »). Les renommages restants sont d'effort S, sauf « version », qui touche le contrat MCP. #381 renforce la frontière service → API avec quatre objets valeur gelés, et centralise l'écriture des formats de chunks. Ces deux apports concernent du code déprécié, et leurs réserves (statut en `str`, lecture du format éparpillée) sont sans effet sur la note. Hors code déprécié : 89. Lecture alternative de 2.3.1 : 94.
