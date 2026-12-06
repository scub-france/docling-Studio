# Rapport d'audit : KISS (Keep It Simple, Stupid)

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-plan90/04-kiss.md` (troisième recontrôle sur `520aaf6`, 100/100, GO)

Arbre audité : checkout local `claude/nifty-turing-fmn3wo` @ `34c3097`, dont l'arbre est identique à celui de `dafaa9f`. Delta depuis la référence : `520aaf6..3072da2` (#390, #405, #426, #423) puis `3072da2..dafaa9f` (#428, 12 commits, et #378, #380, #381, #382). Périmètre de la fiche : `document-parser/` (hors `.venv/`, `__pycache__/` ; `tests/` exclu des constats) et `frontend/src/` (hors `*.test.ts`, `*.d.ts`). `cli/` et `scripts/` (ajoutés par #390) sont hors de la cible de la fiche.

**En bref** : rien de neuf ne viole un item. #428 retire du code mort (méthode `merge_batches` de `ServeConverter`, drapeau `supports_page_batching`, doublon front `rechunkAnalysis`) et factorise de vraies répétitions : chaque abstraction ajoutée sert au moins deux fois, sauf le port optionnel `PageBatchMerger`, qui a une implémentation par nature. Les points de vigilance sont en INFO : défauts de réglages lus par introspection, défauts encore écrits en double hors de `settings.py`, une poignée d'options jamais passées en production (surtout dans du code déprécié), et du code lu seulement par des tests. **Score 100, 8/8, inchangé.**

---

## Score de compliance

| Metrique | Valeur |
|----------|--------|
| Items conformes | 8 / 8 |
| Score | 100 / 100 |
| Ecarts CRITICAL | 0 |
| Ecarts MAJOR | 0 |
| Ecarts MINOR | 0 |
| Ecarts INFO | 10 |

Poids total : 12. Poids conformes : 12 (4.1=2, 4.2=2, 4.3=1, 4.4=1, 4.5=1, 4.6=2, 4.7=2, 4.8=1).
`score = 12 / 12 × 100 = 100`. Référence (`520aaf6`) : 100.

**Lecture alternative, hors code déprécié** (pas le score officiel) : **100** aussi. Aucun écart n'est compté, déprécié ou non. Plusieurs INFO portent sur du code déprécié ; ils sont marqués.

| # | Item | Poids | Conforme | Justification |
|---|------|-------|----------|---------------|
| 4.1 | Pas de design pattern complexe superflu | 2 | Oui | Grep de la fiche : `AppStateBuilder` seul (`bootstrap/builder.py:88`), comme à la référence. Nouveau port optionnel `PageBatchMerger` (`domain/ports.py:81-95`) : un `Protocol` vérifié par `isinstance` (`services/analysis_service.py:463`), le même procédé que les 12 autres ports `@runtime_checkable` du fichier. Il remplace un drapeau et une méthode qui ne pouvait que lever (INFO 5) |
| 4.2 | Résout le problème actuel, pas hypothétique | 2 | Oui (limite) | 0 fichier front hors d'atteinte depuis `app/main.ts`. Code sans lecteur de production : 4 exports front (dont 3 alias de type), 4 clés i18n par langue, 3 définitions Python, une règle CSS orpheline, tous lus seulement par des tests ou par rien, aucun ajouté depuis la référence (INFO 4). Options jamais passées en production : 7 cas, surtout dans du code déprécié (INFO 3). Pas de généricité prématurée nouvelle : les abstractions de #428 servent 2 à 8 fois (section « Code partagé ») |
| 4.3 | Pas de wrapper sans valeur ajoutée | 1 | Oui | Script de relais : 22 candidats (23 à `520aaf6`), aucun nouveau. Un seul relais pur, justifié par écrit (`services/parse_loader.py:81-88`) ; les autres sont des façades de service lues par l'API, des adaptateurs de port ou des appels qui convertissent, classés comme à la référence. Les accesseurs `core_source_page` / `core_chunk_type` (#381, `domain/chunk_serialization.py:65-72`) enferment les clés stockées dans un module : valeur ajoutée écrite (INFO 7) |
| 4.4 | Outils standard avant solutions maison | 1 | Oui | Copie d'upload par `shutil.copyfileobj` (`infra/document_file_store.py:32`, `7cfe762`) ; caches sur `OrderedDict` (`infra/preview_cache.py:24`, `services/parse_loader.py:75`). Contrôle `Host` maison inchangé, raison écrite (`infra/host_guard.py:89-96`) |
| 4.5 | Configuration simple | 1 | Oui | Toujours des variables d'environnement lues dans une dataclass (`infra/settings.py`). #428 écrit chaque défaut une fois, sur le champ, mais le relit par introspection (INFO 1). Restent des défauts en double hors de `settings.py` et deux canaux pour `STORE_SECRET_KEY` (INFO 2). #380 : une variable (`API_ALLOWED_HOSTS`), `*` pour couper, défaut loopback, `*` sur le Space (`infra/settings.py:324-332`) : simple |
| 4.6 | Pas d'indirection inutile | 2 | Oui (limite) | Chemin des requêtes inchangé (route → service → port). #381 ajoute une conversion dataclass → schéma pour les routes de push de chunks, sans couche de plus (INFO 7, code déprécié). `configure_database` remplace la lecture de l'environnement par la persistance (INFO 2). Les dataclasses de transport de `bootstrap/builder.py:271-422` restent (INFO 9) |
| 4.7 | Pas de méta-programmation / magie | 2 | Oui | Grep de la fiche : un faux positif (`domain/document_tree.py:66`, appel `_make_node(ref, _get_label_type(item), …)`). `create_model`, `__getattr__`, `exec`, `eval` : rien en production ; `setattr` (`main.py:59`) publie l'état sur `app.state`, `importlib.metadata` (`infra/docling_agent_reasoning.py:96`) lit des versions. Seule introspection nouvelle : `fields(Settings)` / `MISSING` dans `_default` (`infra/settings.py:250-252`), trois lignes de la bibliothèque standard, sans décorateur ni métaclasse (INFO 1) |
| 4.8 | Structures de données les plus simples | 1 | Oui (limite) | `ParseMemo` (#428) : un `dict` par requête qui garde la parse chargée ou l'erreur (INFO 6). Objets valeur qui déplacent des paramètres inchangés : `_DocumentNode`, `PageBatching`, `AnalysisRun`, dataclasses de `builder.py`, `PdfLoaderState`. `AnalysisDetailPage` télécharge toujours tous les résumés pour en trouver un (`pages/AnalysisDetailPage.vue:123`) |

---

## Méthode

- Lecture de l'arbre, `rg` / `grep`, `git diff` / `git show` / `git archive` en lecture seule. Lus en entier : le diff de production `3072da2..dafaa9f` (Python +669 / −416, front +455 / −614) et la partie backend de `520aaf6..3072da2`. Aucune suite de tests lancée. `ruff check .` et `npx eslint src/` passent sans remarque (voir le rapport 03).
- **Scripts reconstruits.** Les scripts de la référence (graphe d'imports, relais, `pyunused.py`) ne sont ni dans le dépôt ni sur la machine. Je les ai réécrits, dans le scratchpad, avec la méthode que décrit la référence :
  - graphe d'imports du front depuis `app/main.ts` (imports statiques, ré-exports de barrels, `import()` du routeur) ;
  - exports sans lecteur, **résolus par module** (import nommé, ré-export, import d'espace de noms). La recherche par nom seul ratait un doublon de nom (`rechunkAnalysis`, défini dans deux modules à `3072da2`) ;
  - clés i18n par lecture littérale ;
  - définitions Python sans référence de production (AST) ;
  - relais purs : corps réduit à un appel qui reprend les paramètres dans l'ordre ;
  - en plus de la référence, options jamais passées : champs de dataclass à défaut et paramètres nommés seulement (`*`) jamais nommés par le code de production.
- **Étalonnage** sur des extractions `git archive` de `520aaf6` et `3072da2`. Mêmes résultats que la référence sur ce qu'elle mesure : 0 fichier front hors d'atteinte ; `ALL_MODES`, `RouteName`, `StorageKey`, `ElementType` sans lecteur ; les 4 clés lues seulement par `i18n.test.ts`. Les scripts trouvent en plus, à `520aaf6`, trois choses que la référence ne cite pas :
  - le doublon mort `rechunkAnalysis` (`features/analysis/api.ts:39`) ;
  - `evict` et `list_keys` des deux pools, et `DEFAULT_INDEX_NAME`, lus seulement par des tests ;
  - la règle CSS `.config-input` orpheline de `StudioPage.vue`.
  
  Seuils et critères inchangés ; seul le périmètre des recherches est plus large.

## Métriques de périmètre

| Mesure | Réf. `520aaf6` | `3072da2` | `dafaa9f` |
|--------|----------------|-----------|-----------|
| Lignes Python de production, net depuis la colonne précédente | 23 612 | −8 (+133 / −141) | **+253** (+669 / −416) |
| Lignes front de production, net depuis la colonne précédente | 23 267 | 0 | **−159** (+455 / −614) |
| Code front hors d'atteinte depuis `app/main.ts` | 0 | 0 | 0 |
| Exports front sans lecteur de production (résolus par module) | 5 (dont `rechunkAnalysis`) | 5 | **4** |
| Clés i18n par langue / lues seulement par des tests | 441 / 4 | 441 / 4 | 441 / 4 |
| Définitions Python lues seulement par des tests | 5 | 3 | 3 |
| Candidats du script de relais / relais purs retenus | 23 / 1 (justifié) | 23 / 1 | **22** / 1 (justifié) |
| Ports `@runtime_checkable` dans `domain/ports.py` | 12 | 12 | 13 |
| Création dynamique de classes en production | 0 | 0 | 0 |
| Paramètres du constructeur d'`AnalysisService` | 8 | 8 | 8 |
| `infra/host_guard.py` | 104 l. | 104 l. | 114 l. |
| `infra/settings.py` | — | 340 l. | 400 l. |

---

## Ecarts constatés

Aucun écart CRITICAL, MAJOR ni MINOR.

### [INFO 1] Défauts de réglages relus par introspection (nouveau, `4a7e363`)

- **Localisation** : `document-parser/infra/settings.py:246-280` (`_default`, `_str`, `_int`, `_float`, `_flag`, `_list`) ; 39 appels de la forme `"conversion_timeout": _int("CONVERSION_TIMEOUT", "conversion_timeout")`.
- **Constat** : chaque défaut n'est plus écrit qu'une fois, sur le champ de `Settings` (la référence relevait des « défauts écrits deux fois »). En échange :
  - `_default` retrouve le champ par son nom dans `fields(Settings)` et lit `default` ou `default_factory` selon `MISSING` ;
  - le nom du champ est écrit deux fois par réglage, en clé et en argument ;
  - une faute de frappe n'est vue qu'au démarrage, par un `StopIteration` à l'import, pas par le typage ;
  - les familles `dict[str, Any]` restent.
  
  Trois lignes de bibliothèque standard, pas de magie au sens de 4.7.
- **Remédiation (facultative)** : ne mettre dans le `dict` que les variables présentes et laisser la dataclass appliquer ses défauts (`Settings(**présents)`). Le nom du champ ne serait plus répété et `_default` disparaîtrait.

### [INFO 2] Défauts et lectures encore en double hors de `settings.py` (nouveau en partie, `245787a`)

- **Défauts du module de persistance.** `persistence/database.py:22-36` garde des globales de module avec défauts, `DB_PATH = "./data/docling_studio.db"` et `_DEFAULT_EMBEDDER = "bge-m3"`, que `configure_database` remplace au démarrage (`bootstrap/builder.py:117`, `mcp_stdio.py:62`). Ces deux défauts répètent `infra/settings.py:73` et `:49`. Le chemin est écrit une troisième fois dans `mcp_stdio.py:49`, qui lit `DB_PATH` avant d'importer `settings`, à dessein (`:54`). Avant #428, la persistance lisait l'environnement ; la règle 1.4.2 est maintenant respectée, au prix d'un état de module.
- **Défauts d'`AnalysisConfig`** (`services/analysis_service.py:84-88`). Ils répètent ceux de `Settings`, avec un écart : `conversion_timeout = 600` contre 900 (`infra/settings.py:22`). La production passe toujours les valeurs (`bootstrap/factories.py:211-216`) ; seuls les tests voient 600. Antérieur à la référence.
- **Deux canaux pour `STORE_SECRET_KEY`.** L'instantané `settings.store_secret_key` sert au contrôle de démarrage (`bootstrap/factories.py:141`), alors que `read_store_secret_key()` relit l'environnement à chaque appel (`infra/settings.py:350-353`, appelé par `infra/secrets/fernet_box.py:126`). Le docstring justifie le second canal par les tests. **(code déprécié, retiré en 0.8.0 : stores)**
- **`DEPLOYMENT_MODE` lu trois fois.** Il est lu dans le champ (`infra/settings.py:236`), puis relu brut à `:330` et `:383` pour les défauts du Space.
- **Remédiation (facultative)** : globales de persistance sans défaut (ou défauts importés de `Settings`) ; `AnalysisConfig` sans défauts propres ; défauts du Space calculés après la lecture de `deployment_mode`.

### [INFO 3] Options sans usage nommé en production

| Option | Où | Lecture en production | Statut |
|--------|----|-----------------------|--------|
| `AnalysisConfig.neo4j_required` | `services/analysis_service.py:86`, branche `:581` | Aucun lecteur d'environnement, aucune fabrique ne la règle : branche morte. Le docstring (`:568-569`) dit que le drapeau « garde son nom historique pour compatibilité avec la variable d'environnement », mais aucune variable ne le lit ; `infra/neo4j/graph_adapter.py:43` y renvoie aussi | **(code déprécié, retiré en 0.8.0)** |
| `ChunkDiff.text_diff` | `domain/value_objects.py:171` (ajouté par #381) | Jamais renseigné par les cinq constructions (`services/chunk_push_service.py:98-112`) ; toujours `None` dans la réponse (`api/document_chunks.py:208`, champ de schéma `api/schemas.py:720`) | **(code déprécié, retiré en 0.8.0)** |
| `core_chunk_type` | `domain/chunk_serialization.py:70-72` | Lit une clé que « aucun écrivain ne pose aujourd'hui » (son docstring) : rend toujours `"text"`. Logique antérieure, déplacée par #381 | **(code déprécié, retiré en 0.8.0)** |
| `shift_sequences(by=1)`, `find_for_document(include_deleted=False)` | `domain/ports.py:333`, `:340` ; `persistence/chunk_repo.py:186`, `:206` | Jamais passées ; seuls les tests les nomment | **(code déprécié, retiré en 0.8.0)** |
| `RateLimiterMiddleware(exclude_paths=…)` | `infra/rate_limiter.py:59` | Défaut seul : `main.py:112-117` ne la passe pas | Non déprécié |
| Défauts jamais pris en production | `ParseLoader.load_once(version_id=None)` (`services/parse_loader.py:121`) ; `downloadExport(…, analysisId?, edited = false)` (`frontend/src/features/document/api.ts:73-77`) | Les deux appelants de `load_once` et l'unique appelant de `downloadExport` (`features/document/ui/DownloadDropdown.vue:169`) passent tout ; seuls les tests prennent les défauts | Non déprécié |
| Champs de `NavigationConfig` | `services/navigation_config.py:28-61` | Dix champs jamais passés en production (`bootstrap/factories.py:283` construit `NavigationConfig()`). Les tests les font varier (20 constructions) ; chacun porte sa raison en commentaire. Inchangé depuis la référence | Non déprécié |

Chaque cas est petit, et aucun ne crée de mécanisme pour un besoin futur. Ce ne sont pas des violations de 4.2. Les deux premiers sont du code mort de fait (une branche, un champ).

### [INFO 4] Code lu seulement par des tests, ou par rien (antérieur ; non relevé en partie par la référence)

- **Python** :
  - `OpenSearchClientPool.list_keys` (`infra/opensearch_pool.py:100`) et `Neo4jDriverPool.list_keys` (`infra/neo4j/driver_pool.py:140`) ;
  - `DEFAULT_INDEX_NAME` (`domain/vector_schema.py:31`), dont le littéral est répété dans `services/ingestion_service.py:39`.
  
  Tous lus seulement par leurs tests, et présents à `520aaf6` (la référence ne les cite pas). **(code déprécié, retiré en 0.8.0)**
- **Front** (inchangé depuis la référence) :
  - `ALL_MODES` (`shared/routing/modes.ts:28`), lu par son test ;
  - les alias de type `RouteName` (`shared/routing/names.ts:32`), `StorageKey` (`shared/storage/keys.ts:16`) et `ElementType` (`shared/types.ts:143`), sans lecteur ;
  - 4 clés par langue lues seulement par `shared/i18n.test.ts` : `nav.studio`, `nav.history`, `history.tabAnalyses`, `history.tabDocuments`.
- **CSS orpheline** : `.config-input` (`pages/StudioPage.vue:1154-1170`, style `scoped` ouvert `:582`). Aucun élément de la page ne porte la classe ; `features/chunking/ui/ChunkPanel.vue:395` a sa propre règle. La règle est présente depuis `79f083e` (2026-08-21), donc à `520aaf6`, et n'est pas relevée par la référence.

Volume négligeable, sans coût d'exécution sauf la règle CSS. Laissé en INFO, comme à la référence.

### [INFO 5] `PageBatchMerger` : port optionnel à une implémentation (nouveau, `18f33c3`)

- **Localisation** :
  - déclaration : `domain/ports.py:81-95` ;
  - implémentation : `infra/local_converter.py:187`, `:203` ;
  - test et appel : `services/analysis_service.py:462-466` ;
  - signature de l'appelé : `services/analysis_service.py:291-298`.
- **Constat** : avant, le port `DocumentConverter` imposait `supports_page_batching` et `merge_batches` ; `ServeConverter` portait un `merge_batches` que le drapeau rendait inatteignable. Le port optionnel retire ce code mort, et `ServeConverter` dit pourquoi il ne l'implémente pas (`infra/serve_converter.py:73`). C'est plus simple qu'avant. Une seule implémentation est normale pour une capacité optionnelle.
- **Réserve** : `merger` est passé en paramètre alors qu'il est `self._converter`. Le seul effet est de rétrécir le type pour le vérificateur, au prix d'un cinquième paramètre (voir le rapport 03, 3.2.3).

### [INFO 6] `ParseMemo` : mémo par requête qui garde aussi les erreurs (nouveau, `cb961e2`)

- **Localisation** :
  - définition : `services/parse_loader.py:56`, `:120-135` ;
  - appelants : `services/source_service.py:103-109`, `services/citation_service.py:100`, `:111-112`.
- **Constat** : `show_sources` charge chaque parse une fois par appel. Un `dict` clé `(document_id, version_id)` garde la parse chargée, ou l'exception levée, qui est relancée au besoin.
  - Ce mémo s'ajoute au cache LRU d'instance (`:75`) : le LRU garde l'index, la partie coûteuse ; le mémo évite de refaire les lectures du document et de l'analyse.
  - Ranger l'exception comme valeur est peu courant, mais tient en six lignes et a un usage nommé (« une carte qui cite dix passages d'une parse la cherche une fois »).
  - `verify_citation` sans mémo en crée un vide à chaque appel (`citation_service.py:111-112`).
  
  Recevable.

### [INFO 7] #381 : sérialisation des chunks et dataclasses de push (nouveau, `7ab290c`)

- **Localisation** :
  - sérialisation : `domain/chunk_serialization.py` (115 l.) ;
  - dataclasses `ChunkDiff`, `ChunkPushOutcome`, `ChunkPushEntry`, `ChunkPushPage` : `domain/value_objects.py:162-208` ;
  - conversions vers les schémas : `api/document_chunks.py` (`_push_entry_to_response`).
- **Constat** : la demande vient de l'audit 01 (1.3.2 : pas de `dict` camelCase dans les services). Le chemin de la requête ne gagne pas de couche, seulement une conversion explicite, et le JSON renvoyé ne change pas.
  - Chaque fonction de `chunk_serialization` a un appelant de production.
  - `core_source_page` / `core_chunk_type` sont des accesseurs d'une ligne, mais ils enferment les clés stockées dans un module, ce qui est leur raison écrite. Ce ne sont pas des relais sans valeur.
  - Coût : environ 170 lignes de production pour des routes et des instantanés de chunks retirés en 0.8.0.
  
  **(code déprécié, retiré en 0.8.0)**

### [INFO 8] Code partagé front : utilisé, deux restes mineurs (nouveau, `dd75d80`, `60f79e1`, `569c906`)

Voir la section « Code partagé du front : vérification ». Restes :
- `shared/ui/AppSidebar.vue:86` garde le tracé de `DocumentIcon` en donnée : la barre latérale dessine ses icônes depuis une table de chemins. Recevable.
- `getExportUrl` construit son propre `&analysisId=` (`features/document/api.ts:58`), parce qu'il l'ajoute à une requête qui a déjà `?format=` ; `analysisIdQuery` ne produit que `?…`. Recevable.

### [INFO 9] Reconduits de la référence (inchangés)

- **Dataclasses de transport du démarrage** : `bootstrap/builder.py:271-422`, consommées une fois par `build()` (`:116`).
- **Composables découpés en fabriques à usage unique** :
  - `shared/composables/usePagination.ts:19`, `:32` ;
  - `shared/ui/accordion.ts:70`.
- **Objets valeur qui déplacent des paramètres** :
  - `_DocumentNode` (`infra/neo4j/tree_writer.py:72`, **déprécié**) ;
  - `PageBatching` (`services/analysis_service.py:73`) ;
  - `AnalysisRun` (`:62`) ;
  - `PdfLoaderState` (`features/document/ui/usePdfDocument.ts:9`).
- **Deux grammaires pour deux listes d'hôtes** : `infra/settings.py:103-113`, `:324-332`, `:384-389`. #380 ajoute le défaut loopback ; `host_guard.py` passe de 104 à 114 lignes.
- **Cache d'aperçu et carte de citation** : `infra/preview_cache.py`, 42 l. ; la carte reste une option documentée.
- **Version du moteur estampillée à la sauvegarde** : `services/analysis_edit_service.py:172`, `persistence/analysis_edit_repo.py:215`.
- **Trois propriétés `:Document` écrites en constantes** : `infra/neo4j/tree_writer.py:155-176`. **(code déprécié, retiré en 0.8.0)**
- **Relais gardé, raison écrite** : `services/parse_loader.py:81-88`.

### [INFO 10] API sans client front : la question laissée ouverte est tranchée

- **Localisation** :
  - API de chunks de document : `api/document_chunks.py` (266 l., 11 routes), `services/chunk_service.py` (296 l.), `services/chunk_push_service.py` (349 l.) ;
  - versions : `api/document_versions.py:54-78` ;
  - `/api/stores/*` : `api/stores.py`.
- **Constat** : la référence classait l'API de chunks de document comme une API légitime, mais « prochaine candidate à une décision API publique ou reste ». #422 la déprécie (CHANGELOG `[Unreleased]` > Deprecated : routes chunk, rechunk et diff, instantanés de chunks des versions), et `/api/stores/*` relève de l'ingestion dépréciée. La décision est prise : retrait en 0.8.0. Pas 4.2 pour 0.7.4. **(code déprécié, retiré en 0.8.0)**

---

## Code partagé du front : vérification

Demandé par la tâche : le code partagé ajouté par #428 (lot B3, `dd75d80`, `60f79e1`, `569c906`) est-il utilisé ?

| Élément | Où | Usages en production | Verdict |
|---------|----|----------------------|---------|
| `DocumentIcon` | `shared/ui/icons/DocumentIcon.vue` | 8 balises dans 7 fichiers | Utilisé |
| `ChevronRightIcon` | `shared/ui/icons/ChevronRightIcon.vue` | 4 dans 4 fichiers | Utilisé |
| `UploadIcon` | `shared/ui/icons/UploadIcon.vue` | 3 dans 3 fichiers | Utilisé |
| `TrashIcon` | `shared/ui/icons/TrashIcon.vue` | 3 dans 3 fichiers | Utilisé |
| `CheckIcon` | `shared/ui/icons/CheckIcon.vue` | 3 dans 2 fichiers (`ResultTabs.vue`, `StudioPage.vue`) | Utilisé |
| Barrel `shared/ui/icons/index.ts` | — | Importé par 12 fichiers (`@/shared/ui/icons`, ou `./icons` depuis `PaginationBar.vue:43`) | Utilisé |
| Tracés en ligne restants | recherche du début de chaque tracé | 0 hors des composants, sauf la table de `AppSidebar.vue:86` (INFO 8) | Duplication levée |
| Spinner : `@keyframes spin` | `app/App.vue:302` (style global, `:75`) | 13 `animation: … spin` dans 12 fichiers ; plus aucune redéclaration (elle était dans 12 composants) | Utilisé |
| `PipelineOptionToggle` | `features/analysis/ui/PipelineOptionToggle.vue` (`defineModel` + `label` + `hint`, les deux props passées partout) | 8 dans `pages/StudioPage.vue` (import `:417`) | Utilisé ; un seul écran, mais huit répétitions |
| `analysisIdQuery` | `shared/api/query.ts:5` | 6 appels (`features/document/api.ts:89`, `features/analysis-editor/api.ts:16`, `:28`, `:40`, `:51`, `:62`) | Utilisé |
| Table de couleurs des nœuds | `features/analysis/graphColors.ts` (45 l.) | `legendFilters.ts`, `GraphView.vue`, `NodeDetailsPanel.vue` (trois tables avant `60f79e1`) | Utilisé **(code déprécié, retiré en 0.8.0 : vue graphe)** |
| Appels HTTP via `api.ts` | `569c906` | `fetch` brut restant : `shared/api/http.ts:12` (le client) et `features/document/api.ts:79` (`downloadExport`, raison écrite `:71-72`) | Conforme à l'annonce |
| Côté backend : `AnalysisIdQuery` | `api/deps.py:34` | 6 routes (`api/analysis_edits.py` ×5, `api/document_chunks.py:182`) | Utilisé |
| Côté backend : gardes et réponse de chunk | `services/analysis_service.py:229`, `:238` ; `api/analyses.py:206` | `_load_completed_job` ×2, `_load_chunks` ×2, `_stored_chunk_to_response` ×2 | Utilisés **(code déprécié, retiré en 0.8.0 : chunking)** |

Aucun fichier, export ou composant du lot B3 sans lecteur. Les trois scripts (atteignabilité, exports résolus par module, i18n) ne trouvent rien de nouveau.

---

## Delta vs rapport de référence (`520aaf6`, 100)

Score : **100 → 100 (inchangé)**. Items conformes : 8/8 → 8/8. CRIT 0 → 0, MAJ 0 → 0, MIN 0 → 0, INFO 13 → 10 (regroupés autrement ; voir plus bas).

| # | Référence | Ici | Évolution |
|---|-----------|-----|-----------|
| 4.1 | Oui | Oui | Inchangé. Port optionnel ajouté, dans le style des ports existants |
| 4.2 | Oui (limite) | Oui (limite) | Inchangé. Le code sans lecteur diminue (exports front 5 → 4, définitions Python 5 → 3) et rien n'est ajouté. La recherche par module et par AST trouve trois restes antérieurs non cités par la référence : `evict` ×2, retirés depuis par `dc15d13` ; `list_keys` ×2 et `DEFAULT_INDEX_NAME`, toujours là, dépréciés ; le doublon `rechunkAnalysis`, retiré par `0c958f9`. Elle trouve aussi `.config-input`. Trois sont retirés depuis ; les quatre autres ne pèsent pas. Nouveau en INFO : options jamais passées |
| 4.3 | Oui | Oui | Inchangé. 23 → 22 candidats (`ServeConverter.merge_batches` retiré), relais justifié déplacé `:72-79` → `:81-88` |
| 4.4 | Oui | Oui | Inchangé ; `shutil.copyfileobj` en plus |
| 4.5 | Oui | Oui | Inchangé. INFO « défauts écrits deux fois » **partiellement levé** (une fois dans `settings.py`, mais par introspection ; doubles restants hors du module) |
| 4.6 | Oui (limite) | Oui (limite) | Inchangé ; conversion #381 en plus (déprécié) |
| 4.7 | Oui | Oui | Inchangé ; introspection de dataclass notée en INFO |
| 4.8 | Oui (limite) | Oui (limite) | Inchangé ; `ParseMemo` en plus |

**Corrections faites depuis la référence (vérifiées dans le code)** :
- `OpenSearchClientPool.evict` et `Neo4jDriverPool.evict` sans appelant, supprimés (`dc15d13`, #426).
- Drapeau `supports_page_batching` et `ServeConverter.merge_batches` inatteignable supprimés (`18f33c3`).
- Doublon mort `rechunkAnalysis` de `features/analysis/api.ts` supprimé (`0c958f9`).
- Trois tables de couleurs de nœuds → une ; douze `@keyframes spin` → un ; cinq icônes répétées de 3 à 8 fois → composants ; huit interrupteurs → un composant ; six `?analysisId=` → `analysisIdQuery` ; six `Query(alias="analysisId")` → `AnalysisIdQuery` ; gardes de chunks et réponse de chunk stocké écrites une fois.
- Défauts de réglages écrits une fois dans `settings.py` (`4a7e363`).

**INFO de la référence** : tous reconduits (INFO 9) ou précisés, sauf trois. L'API de chunks de document sans client est tranchée par #422 (INFO 10). La lecture de l'environnement par familles est partiellement levée (INFO 1). Les restes front lus par des tests sont inchangés (INFO 4).

---

## Code déprécié

Aucun écart compté ; le score hors code déprécié est donc le même : **100**. Les INFO qui portent sur du code déprécié sont marqués :
- INFO 2 : canal Fernet ;
- INFO 3 : 4 lignes sur 7 ;
- INFO 4 : partie Python ;
- INFO 7 ;
- INFO 9 : `_DocumentNode` et `:Document` ;
- INFO 10 ;
- code partagé : table de couleurs, gardes de chunks.

Ils disparaissent avec le retrait de 0.8.0. Ce qui reste en 0.8.0 :
- l'introspection des réglages ;
- les défauts en double ;
- `exclude_paths` et les défauts inutilisés ;
- les restes front lus par des tests ;
- `.config-input` ;
- `PageBatchMerger` ;
- `ParseMemo` ;
- les reconduits non dépréciés.

---

## Points positifs

- **#428 retire plus qu'il n'ajoute côté front** (−159 lignes nettes) et chaque abstraction nouvelle a au moins deux usages. Le port optionnel fait exception, par nature.
- **Code mort retiré au passage**, y compris des restes que la référence n'avait pas vus (`evict` ×2, `rechunkAnalysis`).
- **Un drapeau remplacé par un type** : la capacité de fusion par lots n'est plus une méthode qui lève derrière un booléen.
- **Composant d'interrupteur minimal** : un `v-model` et deux props, toutes passées ; aucune option spéculative.
- **Commentaires de raison** sur les choix non évidents : `fetch` direct de `downloadExport`, relais gardé de `parse_loader`, lecture différée de la clé Fernet.

---

## Non vérifié

- Comportement réel : rien n'a été exécuté hormis `ruff` et `eslint`.
- L'atteignabilité suit les imports écrits en clair. Un composant enregistré globalement ou chargé par un chemin calculé lui échapperait ; il n'y a ni `app.component(` ni `import.meta.glob` dans `frontend/src`.
- Clés i18n : recherche littérale. Les constructions dynamiques connues (`docsNew.*`, `analysisEditor.commandType.*`) ont toutes leurs clés.
- Qu'aucun consommateur hors dépôt n'appelle les API sans client front, ni ne passe `exclude_paths` ou `neo4j_required` en important le code.
- Le détail de `cli/` et `scripts/` (hors cible de la fiche).

---

## Verdict partiel : GO

**À `dafaa9f`** : aucun écart CRITICAL, MAJOR ni MINOR. Score **100 / 100**, 8/8 items conformes (4.2, 4.6 et 4.8 à la limite), comme la référence. Lecture hors code déprécié : 100.

Points de vigilance, en INFO :
- les défauts de réglages relus par introspection, et ceux encore écrits en double hors de `settings.py` ;
- deux options mortes dans du code déprécié (`neo4j_required`, `text_diff`) ;
- les restes lus seulement par des tests.

Aucun ne demande d'action avant la release.
