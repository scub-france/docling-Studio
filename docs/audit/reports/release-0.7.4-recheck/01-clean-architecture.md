# Rapport d'audit : Hexagonal Architecture (ports & adapters)

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-final/01-clean-architecture.md` (`707a486`, 2026-11-20) : 97/100, 12/13, 0 CRIT / 0 MAJ / 1 MIN / 13 INFO, GO. Complété par `docs/audit/reports/release-0.7.4-plan90/non-regression-01-05-06-09.md` (`8dc0623`, 2026-11-20) : 97, aucun item ne bascule, réductions R1 (règle du rechunk réduite à un contrat de port), R2 (`replace_cache` sans appelant), R3, R4, R5 (`IngestionSource` importé d'un service pair).

Arbre audité : checkout local `34c3097`, dont l'arbre (`58aded4`) est identique à celui de `dafaa9f` (`git rev-parse HEAD^{tree}` = `git rev-parse dafaa9f^{tree}`), commit contenu dans `origin/fix/427-audit-majors` et `origin/release/0.7.4`. Fiche : `docs/audit/audits/01-clean-architecture.md`, cible `document-parser/` (hors `.venv/`, `__pycache__/`, `tests/`). Barème : `docs/audit/master.md` §2, §3, §5.

Méthode : **audit complet des 13 items sur l'arbre actuel**, pas seulement le diff.
- Greps de la fiche (1.1.1, 1.2.1, 1.3.1, 1.4.2) rejoués.
- Script AST en lecture seule (`ast.parse`, aucun import du projet) : graphe des imports runtime de `document-parser/` (hors `TYPE_CHECKING`, imports dans les fonctions compris), sens des couches `domain` / `services` / `api` / `infra` / `persistence` / `bootstrap` / `mcp_adapter`, imports de pairs dans `services/`, paquets tiers importés par `domain/` et `services/`.
- Scan des littéraux de clés camelCase (`"xxYy":`, `.get("xxYy")`, `["xxYy"]`) hors `api/`.
- Lecture de `git diff 707a486..dafaa9f -- document-parser` sur `domain/`, `services/`, `api/`, `infra/`, `persistence/`, `bootstrap/`, en particulier les commits de #428 (`245787a`, `6d82afb`, `18f33c3`, `181540f`, `5e62154`, `4a7e363`, `cb961e2`) et `7ab290c` (#381). Les messages de commit n'ont servi qu'à savoir où regarder.
- Test lancé (seul, sans cache) : `cd document-parser && .venv/bin/python -m pytest -q -p no:cacheprovider tests/test_architecture.py` → **33 passés**. `tests/test_architecture.py` est inchangé depuis `707a486` (`git diff --stat` vide).
- Non lancés : la suite complète, le front, l'application.

Code déprécié pour 0.8.0 (CHANGELOG `[Unreleased]` > Deprecated « Chunking (#422) », `CHANGELOG.md:39` ; `[0.7.3]` > Deprecated « Ingestion », `CHANGELOG.md:97` : envoi vers OpenSearch/Neo4j, stores, recherche de chunks, vue graphe) : il est livré dans 0.7.4, donc dans le périmètre. Chaque écart qui le touche porte la mention « (code déprécié, retiré en 0.8.0) ».

Lecture : la même que la référence. Un item n'est conforme que si toutes ses occurrences ont disparu. Différence de méthode : la référence était un contrôle de delta (« un item que le diff ne touche pas garde son verdict ») ; celui-ci relit chaque item sur tout le code. Deux items (1.2.3, 1.3.3) basculent pour du code **antérieur** à la référence, pas pour une régression.

---

## Score de compliance

| Metrique | Valeur |
|----------|--------|
| Items conformes | 10 / 13 (27 / 32 en poids) |
| Score | 84 / 100 |
| Ecarts CRITICAL | 0 |
| Ecarts MAJOR | 2 |
| Ecarts MINOR | 1 |
| Ecarts INFO | 15 |

Calcul : poids conformes = 3+3+3+2 (1.1.x) + 3+3+2 (1.2.1, 1.2.2, 1.2.4) + 3 (1.3.1) + 3+2 (1.4.x) = **27 / 32**. Non conformes : 1.2.3 (2), 1.3.2 (1), 1.3.3 (2). `27 / 32 × 100 = 84,4`, soit **84**.

**Lecture alternative, hors code déprécié** (pas le score officiel) : toutes les occurrences de 1.2.3 et de 1.3.3 sont dans du code déprécié, 1.3.2 garde des occurrences non dépréciées (éditeur d'analyse) : 31 / 32 = **97**. Si l'on acceptait en plus les formats stockés de l'éditeur comme formats durables (lecture du commit `7ab290c`), 1.3.2 tiendrait hors code déprécié : 32 / 32 = 100.

### Détail item par item

| # | Item | Poids | Conforme | Justification |
|---|------|-------|----------|---------------|
| 1.1.1 | `domain/` sans FastAPI, aiosqlite ni lib infra | 3 | Oui | Grep de la fiche vide. AST : `domain/` n'importe que `domain.*` et la stdlib (`re`, `unicodedata`, `json`, `hashlib`, `urllib.parse`, `enum`, `uuid`, `datetime`, `dataclasses`, `typing`, `collections.abc`). Aucun paquet tiers. |
| 1.1.2 | Modèles, VO et ports sans I/O | 3 | Oui | Aucun module d'I/O importé par le domaine ; `json` sert à (dé)sérialiser des chaînes (`domain/chunk_serialization.py`), pas à lire un fichier. Les ports déclarent l'I/O sans la faire (`domain/ports.py`, `typing.BinaryIO` en annotation seulement). |
| 1.1.3 | Toute interaction externe passe par un protocole | 3 | Oui | Services typés sur les ports. Nouveau port optionnel `PageBatchMerger` (`domain/ports.py:82`, `18f33c3`), testé par `isinstance` (`services/analysis_service.py:463`). Méthodes sans appelant retirées depuis la référence : `DocumentMerger`, `VectorStore.get_chunks` (plan 90), `AnalysisEditRepository.replace_cache` (R2 soldé). Réserve : le flux d'upload est un `typing.BinaryIO` lu par le service ([INFO] n°8). |
| 1.1.4 | Pas de Pydantic dans domain | 2 | Oui | Aucun import `pydantic` dans `domain/`. |
| 1.2.1 | `services/` sans `fastapi`/`starlette` | 3 | Oui | Grep vide ; AST : aucun paquet tiers importé par `services/`. |
| 1.2.2 | Services → dépôts, jamais de SQL | 3 | Oui | Aucun SQL ni `aiosqlite` dans `services/`. #428 a aussi sorti le SQL de `bootstrap/factories.py` et `main.py` vers `persistence/database.py:391` (`probe_database`) et `persistence/store_repo.py:58` (`count_sealed_passwords`) (`6d82afb`). |
| 1.2.3 | Règles métier dans `domain/` | 2 | **Non** | Invariants de `Store` et classification du diff de push écrits dans les services. Toutes les occurrences dans du code déprécié. Voir [MAJ] n°1. Les règles de sélection de l'analyse active restent dans le domaine (`domain/models.py:129`, `:144`, `:164`). |
| 1.2.4 | Dépendances injectées, pas de concrétions | 2 | Oui | Aucun service n'importe `infra` ni `persistence` (AST). Imports runtime de pairs limités à des modules d'erreurs et de configuration (`services.errors`, `chunk_errors`, `navigation_errors`, `navigation_config`, `config_overrides`). Aucun service n'en construit un autre ; injection par setter à la racine (`bootstrap/builder.py:301-302`, `set_version_recorder`). R5 soldé : `IngestionSource` est dans `domain/value_objects.py:154`. |
| 1.3.1 | Routes sans `persistence/` | 3 | Oui | Grep vide ; aucun import runtime `api → infra` ni `api → persistence`. |
| 1.3.2 | camelCase confiné à `api/schemas.py` | 1 | **Non** | Réduit par #381 dans les services de chunks, de versions et de push, mais il reste : le modèle de l'éditeur écrit en forme HTTP par `infra/`, le payload de commande dérivé des alias HTTP (non déprécié), et le format de chunk stocké manipulé hors de `domain/chunk_serialization.py` (déprécié). Voir [MIN]. |
| 1.3.3 | Endpoints qui délèguent toute la logique | 2 | **Non** | `ingest_analysis` orchestre deux services et applique les préconditions métier dans la route (`api/ingestion.py:34-49`) ; `api/document_versions.py:30-36` décode le snapshot de chunks. Toutes les occurrences dans du code déprécié. Voir [MAJ] n°2. |
| 1.4.1 | Chaque adaptateur `infra/` implémente un port | 3 | Oui | `LocalConverter` implémente `DocumentConverter` et `PageBatchMerger`, `ServeConverter` seulement le premier, comme le contrat le permet. Les middlewares HTTP restent dans `infra/` ([INFO] n°10). |
| 1.4.2 | Config issue de `infra/settings.py` | 2 | Oui | #428 (`245787a`) : `DB_PATH` et l'embedder par défaut passent par `settings` (`persistence/database.py:29`, `configure_database`, appelé par `bootstrap/builder.py:117`), la clé Fernet par `read_store_secret_key` (`infra/secrets/fernet_box.py:31`, `:126`). `4a7e363` écrit chaque défaut une fois. Restes en INFO : `mcp_stdio.py:47-50` et les défauts des dataclasses de config des services ([INFO] n°6, n°7). |

---

## Ecarts constates

### [MAJ] n°1 — Invariants de `Store` et règles du diff de push dans les services (code déprécié, retiré en 0.8.0)

- **Localisation** :
  - `services/store_service.py:30` (`_SLUG_PATTERN`), `:107` (`_validate_slug`), `:114` (`_validate_required_fields`), `:121-130` (schémas d'URI par type), `:140` (`_normalise_uri_for_kind`), `:160-171` (`_validate_config_for_kind`), `:191-204` (`_check_password_for_new_server`) ; appliqués par `create_store` (`:250`) et `update_store` (`:291`) ;
  - entité sans comportement : `domain/models.py:266` (`Store`) ;
  - `services/chunk_push_service.py:83-113` (`diff_against_store` : statuts `added` / `modified` / `unchanged` / `removed` décidés par appartenance des ids et `updated_at > pushed_at`) et `:334-349` (`_compute_chunkset_hash`, identité d'un jeu de chunks poussé).
- **Constat** : ce sont des règles du modèle, pas de l'orchestration. Un slug valide, la configuration exigée par chaque type de store, les schémas d'URI admis, « un mot de passe ne suit pas un changement de serveur », la définition d'un chunk modifié depuis un push et l'empreinte d'un jeu de chunks : tout est écrit en fonctions privées de service, et `Store` n'est qu'un porteur de champs. Le code existait à `707a486` sauf `_check_password_for_new_server`, ajouté par `b6d0785` après la référence. La référence ne l'a pas compté : son détail de 1.2.3 ne portait que sur les règles de sélection et de citation. Ce n'est donc pas une régression, c'est une occurrence que l'audit complet trouve.
- **Hors écart** : les gardes applicatives (hash de base de l'éditeur, `services/analysis_edit_service.py:227-228` ; « déjà dans cet état », `:193-195` ; limites d'upload) restent des vérifications de cas d'usage.
- **Regle violee** : item 1.2.3 (poids 2).
- **Remediation** : aucune avant 0.8.0, qui retire stores et push. Si le code survivait : `Store.validate()` / constructeur validant dans `domain/models.py`, et `classify_chunk_diff(canonical, last_push)` et `chunkset_hash(chunks)` dans le domaine. Effort S.

### [MAJ] n°2 — La route d'ingestion orchestre et applique des règles métier (code déprécié, retiré en 0.8.0)

- **Localisation** : `api/ingestion.py:23-55` (`ingest_analysis`) : lecture par `AnalysisService` (`:34`), 404 (`:35-36`), « analyse terminée » (`:37-38`), « analyse avec chunks » (`:39-40`), construction de `IngestionSource` avec le repli `"unknown"` (`:43-45`), appel d'`IngestionService` (`:46`), `except Exception` → 500 avec le texte de l'exception (`:47-49`). Occurrence secondaire : `api/document_versions.py:30-36` (`_to_response` décode `chunks_snapshot` avec `json.loads` pour compter les chunks).
- **Constat** : la route compose deux services et porte les préconditions du cas d'usage « ingérer une analyse ». La règle « seule une analyse terminée a des résultats » existe déjà côté service (`services/analysis_service.py:229-236`, `_load_completed_job`) ; la route la réécrit. Le décodage du snapshot de version dans la route lit le format stocké hors de `domain/chunk_serialization.py`. Les deux existaient à `707a486` (`git show 707a486:document-parser/api/ingestion.py` : mêmes tests, alors `job.status.value != "COMPLETED"`). La référence avait jugé les routes touchées par le diff, pas celles-ci.
- **Regle violee** : item 1.3.3 (poids 2).
- **Remediation** : aucune avant 0.8.0. Sinon : `IngestionService.ingest_analysis(analysis_id)`, qui charge l'analyse terminée et lève des `ServiceError` typées ; `chunk_count` calculé par `VersionService` ou par `domain/chunk_serialization.py`. Effort XS.

### [MIN] camelCase hors `api/schemas.py`

- **Localisation, code non déprécié (éditeur d'analyse)** :
  - modèle de l'éditeur écrit en forme HTTP par l'adaptateur : `infra/docling_projector.py:49` (`"baseAnalysisId"`), `:243-256` (`_to_element_dict` : `self_ref` → `"selfRef"`, `parent_id` → `"parentId"`, `heading_level` → `"headingLevel"`, `supported_operations` → `"supportedOperations"`, `non_editable_reason` → `"nonEditableReason"`), relu à `:95` ;
  - validé tel quel par les alias : `api/analysis_edits.py:69` (`AnalysisEditorModelResponse.model_validate(snapshot.projection.read_editor_model())`) ; le schéma se décrit « as the projector emits it » (`api/schemas.py:244`) ;
  - payload de commande stocké = DTO HTTP : `api/analysis_edits.py:98` (`command.model_dump(by_alias=True, exclude={"type"})`), lu avec les clés HTTP par `domain/analysis_editing.py:47`, `:299` (`targetSequence`) et `infra/docling_editor.py:117`, `:120`, `:127`, `:148`, `:210`, `:265-266` (`elementId`, `elementIds`, `targetElementId`).
- **Localisation, code déprécié (retiré en 0.8.0)** :
  - `services/store_service.py:165`, `:169` (alias `indexName` de la config d'un store) ;
  - `services/analysis_service.py:268-289` : `update_chunk_text` et `delete_chunk` modifient le JSON stocké hors de `domain/chunk_serialization.py` et rendent `list[dict]` en camelCase ; mappés dans la route par `api/analyses.py:206-216` (`_stored_chunk_to_response`, hors `api/schemas.py`) ;
  - `domain/chunk_serialization.py:36-39`, `:53-56`, `:81-90`, `:108-114` (format stocké des chunks, mêmes clés qu'avant #381) ; `infra/neo4j/chunk_writer.py:74`, `:78-79`.
- **Constat** : #381 a retiré les dicts camelCase des services de chunks, de versions et de push, et regroupé le format de chunk stocké dans `domain/chunk_serialization.py` : réduction réelle. Le commit (`7ab290c`) laisse volontairement l'alias `indexName` et les formats stockés de l'éditeur. Je ne retiens pas cette exception pour l'éditeur : la fiche n'en prévoit pas, et le format stocké y **est** le contrat HTTP. Le projecteur fait la transformation snake → camel, l'API valide le dict par alias sans mappage, et le payload stocké est un `model_dump` du DTO. Renommer un champ HTTP change le format persisté, et l'inverse aussi. Deux phrases de la documentation sont inexactes :
  - « The API never returns these dicts as they are » (`domain/chunk_serialization.py:13-14`) : `AnalysisResponse.chunks_json` (`api/schemas.py:149`) sert le JSON stocké tel quel (`api/analyses.py:36`, `api/analysis_edits.py:39`), et le front le parse en `Chunk[]` (`frontend/src/features/analysis/store.ts:65-67`, `frontend/src/pages/DocParseTab.vue:213-215`) ;
  - « Services return dataclasses, never camelCase dicts » (`docs/architecture/coding-standards.md:55`) : `services/analysis_service.py:268-289` le contredit (déprécié).
- **Regle violee** : item 1.3.2 (poids 1).
- **Remediation** : soit amender la fiche pour exclure les formats durables nommés (`chunks_json`, `chunks_snapshot`, payload de commande v1, `editor_model_json`), à condition que l'API les mappe au lieu de les valider par alias ; soit faire rendre au projecteur un `EditorModel` (dataclasses) que `api/schemas.py` mappe, et décrire le payload v1 par des dataclasses du domaine. Corriger les deux phrases de documentation. Effort S.

### [INFO] n°1 — Choix de l'état de cycle de vie dans le service (code déprécié, retiré en 0.8.0)

- **Localisation** : `services/analysis_service.py:518-525` (`CHUNKED if chunks_json is not None else PARSED`).
- **Constat** : petite règle de transition décidée dans le service. Elle dépend du chunking déprécié ; je ne la compte pas dans 1.2.3.

### [INFO] n°2 — Règle du rechunk : contrat de port et SQL (code déprécié, retiré en 0.8.0)

- **Localisation** : `domain/ports.py:308` (`replace_keeping_selection`, contrat), `persistence/chunk_repo.py:140`, `services/chunk_service.py:229`.
- **Constat** : R1 du plan 90, inchangé. Même lecture que celle du plan 90 (conforme). Le cas qui n'était plus testé (R4) l'est de nouveau : `tests/test_document_analysis_repo.py:154`.

### [INFO] n°3 — Routes qui assemblent ou valident un peu

- **Localisation** : `api/documents.py:84-97` (`get_document` : service + port `CurrentAnalysisReader`) ; `:127-128` (garde de l'éditeur sur l'export) ; `:58-62` (refus 413 sur la taille déjà comptée par le parseur de formulaire) ; `api/document_chunks.py:91`, `:108-112` (validation de requête, déprécié).
- **Constat** : même lecture que la référence (mappage et validation d'entrée, pas d'orchestration). La pré-vérification d'upload est réduite : la route ne lit plus le corps elle-même (`7cfe762`).

### [INFO] n°4 — Alias de query hors `api/schemas.py`

- **Localisation** : `api/deps.py:34` (`AnalysisIdQuery`, `5e62154`), `api/documents.py:116`, `api/analyses.py:96`, `:110`.
- **Constat** : `Query(alias="analysisId")` / `alias="documentId"` dans `api/`. C'est la couche HTTP, je l'accepte ; à mentionner si la fiche est précisée.

### [INFO] n°5 — `DocumentTreeService.get_tree` rend des dicts à la forme du DTO

- **Localisation** : `services/document_tree_service.py:47-53`, dicts construits par `domain/document_tree.py:69-124`, mappés par `api/document_chunks.py:193` (`DocTreeNodeResponse(**node)`).
- **Constat** : clés d'un seul mot (`ref`, `type`, `label`, `children`), donc pas de camelCase, mais la docstring dit « (camelCase) » et le service rend un dict, pas une dataclass. Non déprécié (l'arbre reste en 0.8.0).

### [INFO] n°6 — `mcp_stdio.py` lit `DB_PATH` lui-même

- **Localisation** : `mcp_stdio.py:47-50` ; défaut dupliqué de `infra/settings.py:73`.
- **Constat** : antérieur, point d'entrée qui doit résoudre le chemin avant d'importer `settings`. Deux défauts à garder en phase.

### [INFO] n°7 — Défauts des configs de service différents de `settings`

- **Localisation** : `services/analysis_service.py:87` (`conversion_timeout = 600`) contre `infra/settings.py:22` (`900`) ; `services/document_service.py:36` (`max_file_size_mb = 0`) contre `infra/settings.py:29` (`50`).
- **Constat** : le bootstrap passe les valeurs de `settings`, ces défauts ne servent qu'aux tests et aux constructions directes, mais ils disent autre chose que la configuration.

### [INFO] n°8 — Le service lit le flux d'upload

- **Localisation** : `services/document_service.py:112-127` (`_check_upload` : `seek`, `tell`, `read` du nombre magique PDF sur un `typing.BinaryIO`, depuis `7cfe762`).
- **Constat** : I/O sur un objet fichier standard, pas sur un port. `tests/test_architecture.py` ne le voit pas (rien n'est importé). Négligeable, à noter si un stockage distant arrive.

### [INFO] n°9 — Appels disque synchrones sur la boucle d'événements

- **Localisation** : `services/preview_service.py:89`, `:106` (`resolve`) ; `services/export_service.py:119-120` (`resolve`, `has_file`) ; `services/document_service.py:186` (`delete`).
- **Constat** : inchangé depuis la référence (lignes déplacées) ; négligeable sur disque local.

### [INFO] n°10 — Middlewares HTTP dans `infra/`

- **Localisation** : `infra/host_guard.py:89` (`ApiHostGuardMiddleware`, actif par défaut depuis #380, réponse JSON 421 `:113`) ; `infra/body_limit.py:20` ; `infra/rate_limiter.py:43` ; enregistrés `main.py:99-121`.
- **Constat et remédiation** : inchangés (déplacer dans `api/middleware/` ou acter dans la fiche).

### [INFO] n°11 — `persistence` importe `infra.secrets` (code déprécié, retiré en 0.8.0)

- **Localisation** : `persistence/store_repo.py:24` ; entrée legacy `tests/test_architecture.py:67-69`.
- **Constat** : seul écart de couche du graphe des imports, inchangé ; il disparaît avec les stores.

### [INFO] n°12 — Le domaine lit le schéma JSON Docling

- **Localisation** : `domain/parse_index.py`, `domain/document_tree.py` ; port `DocumentTreeReader` (`domain/ports.py:656`), qui prend un dict.
- **Constat** : inchangé.

### [INFO] n°13 — Contrôle service → service limité à cinq modules

- **Localisation** : `tests/test_architecture.py:132-148` (`PEERS` : `navigation_service`, `citation_service`, `citation_image_service`, `parse_loader`, `source_service`).
- **Constat** : inchangé. Le scan AST confirme qu'aucun autre service n'importe un pair hors modules d'erreurs et de configuration, mais aucun test ne le garantit.

### [INFO] n°14 — Frontend : `shared` importe des stores de features

- **Localisation** : `frontend/src/shared/ui/AppSidebar.vue:55-56` (`feature-flags/store`, `ingestion/store`, ce dernier déprécié).
- **Constat** : inchangé, hors barème de cette fiche (voir audit 07).

### [INFO] n°15 — `PdfiumInspector` compte les pages d'un upload avec poppler

- **Localisation** : `infra/pdf_inspector.py:15`, `:52-57`.
- **Constat** : inchangé, choix documenté dans le code.

---

## Delta vs référence (`707a486`, complétée par le plan 90)

**Score : 97 → 84 (Δ −13).** 12/13 → 10/13 items conformes. Aucun item conforme à la référence n'a régressé à cause d'un changement de code. Les deux items qui basculent (1.2.3, 1.3.3) le font sur du code antérieur à la référence, tout entier déprécié, que la référence (contrôle de delta) n'avait pas relu. Hors code déprécié, le score reste 97, comme la référence.

| # | Référence | Ici | Statut | Preuve |
|---|-----------|-----|--------|--------|
| 1.1.1 | Oui | Oui | Inchangé | Grep vide ; stdlib seulement |
| 1.1.2 | Oui | Oui | Inchangé | — |
| 1.1.3 | Oui | Oui | Amélioré | `PageBatchMerger` optionnel (`domain/ports.py:82`) ; `DocumentMerger`, `get_chunks`, `replace_cache` retirés (R2 soldé) |
| 1.1.4 | Oui | Oui | Inchangé | — |
| 1.2.1 | Oui | Oui | Inchangé | — |
| 1.2.2 | Oui | Oui | Inchangé (renforcé hors services) | SQL de `bootstrap/` et `main.py` déplacé dans `persistence/` (`6d82afb`) |
| 1.2.3 | Oui | **Non** | Nouveau constat, pas une régression | Stores et diff de push, code présent à `707a486` sauf `:191-204` (`b6d0785`) ; R1 inchangé (INFO n°2), R4 soldé |
| 1.2.4 | Oui | Oui | Amélioré | R5 soldé : `IngestionSource` dans `domain/value_objects.py:154` |
| 1.3.1 | Oui | Oui | Inchangé | — |
| 1.3.2 | Non | Non | Réduit | #381 : plus de dict camelCase construit dans `chunk_push_service`, `version_service`, `analysis_service:48-51` (lignes de la référence) ; éditeur et code déprécié restent |
| 1.3.3 | Oui | **Non** | Nouveau constat, pas une régression | `api/ingestion.py:34-49`, présent à `707a486` |
| 1.4.1 | Oui | Oui | Inchangé | — |
| 1.4.2 | Oui | Oui | Amélioré | `DB_PATH`, embedder, clé Fernet via `settings` (`245787a`) ; INFO « config hors settings » de la référence réduit à `mcp_stdio.py` |

INFO de la référence : n°1 (payload stocké dérivé des DTO) intégré au MIN ; n°2 (`get_document`) inchangé (INFO n°3) ; n°3 (middlewares) inchangé ; n°4 (`stat` sur la boucle) inchangé ; n°5 (contrôles « analyse terminée » répétés) **résolu** par `_load_completed_job` (`services/analysis_service.py:229-236`). Reportés : poppler inchangé ; `get_chunks` et `DocumentMerger` **résolus** ; `persistence → infra` inchangé ; schéma Docling inchangé ; configuration hors `settings` **réduite** (`DB_PATH`, `DEFAULT_EMBEDDER` passés par `settings`) ; `PEERS` et `AppSidebar` inchangés. R3 du plan 90 : l'enregistrement met à jour `engine_version` du flux (`persistence/analysis_edit_repo.py:215`), vu en lisant le code, non exécuté.

---

## Points positifs

- **Graphe des couches propre** : un seul import contraire au sens des dépendances (`persistence → infra.secrets`, code déprécié), et le test d'architecture passe (33 tests).
- **Plus de SQL hors `persistence/`**, même au bootstrap : sonde de santé et comptage des mots de passe scellés derrière des fonctions de persistance (#428).
- **Configuration lue en un point** : `DB_PATH`, embedder et clé Fernet passent par `infra/settings.py`, chaque défaut écrit une fois.
- **Ports plus étroits** : la fusion de lots de pages devient un port optionnel au lieu d'une méthode imposée à tous les convertisseurs.
- **Format de chunk stocké en un seul module** (`domain/chunk_serialization.py`), figé par des tests, et des dataclasses (`ChunkDiff`, `ChunkPushOutcome`, `ChunkPushEntry`, `ChunkPushPage`) entre services et routes (#381).
- **Règles de sélection de l'analyse active toujours dans le domaine**, avec le cas du rechunk de nouveau testé sur SQLite.

---

## Verdict partiel : GO

84/100, 0 CRITICAL, 2 MAJOR (sous le seuil master de > 3), 1 MINOR, 15 INFO. Les deux MAJ sont entièrement dans du code déprécié (stores, push et ingestion), retiré en 0.8.0. Le MIN 1.3.2 garde une part non dépréciée : le format de l'éditeur, stocké et servi sous la même forme camelCase. Lecture alternative hors code déprécié : 97.

Réserve : seul `tests/test_architecture.py` a été exécuté. Je n'ai lancé ni la suite complète, ni l'application, ni le SQL (triggers, `ON CONFLICT`). La classification de 1.2.3 et de 1.3.3 repose sur la lecture du code cité.
