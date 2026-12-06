# Rapport d'audit : Découplage

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-control/07-decoupling.md` (`a12b744`, 2026-11-18) : 94/100, 15/16, 0 CRIT / 1 MAJ / 0 MIN / 13 INFO, GO.

Arbre audité : checkout local `34c3097`, dont l'arbre (`58aded4`) est identique à celui de `dafaa9f` (`git rev-parse HEAD^{tree}` = `git rev-parse dafaa9f^{tree}`). `a12b744` est 91 commits en amont. Fiche : `docs/audit/audits/07-decoupling.md`, cibles `document-parser/` et `frontend/src/` (hors tests). Barème : `docs/audit/master.md` §2, §3, §5.

Méthode : **audit complet des 16 items sur l'arbre actuel**. Le contrat a été comparé par génération, pas d'après les messages de commit.

- **OpenAPI** : `app.openapi()` généré sur l'arbre actuel, sur `3072da2` (base de `release/0.7.4` avant #428) et sur `a12b744` (référence). Les deux anciens arbres ont été extraits par `git archive` dans le scratchpad, avec le même `.venv`, `env -i`, `PYTHONDONTWRITEBYTECODE=1`, et `DB_PATH`/`UPLOAD_DIR` pointés vers le scratchpad. Le routeur `ingestion` a été ajouté à la main pour qu'il figure dans le document. Résultats :
  - arbre actuel et `3072da2` : JSON triés **identiques octet pour octet** (127 016 octets, 44 chemins, 86 schémas). Ni #428 ni #380/#381 ne changent le contrat déclaré ;
  - contre `a12b744` (45 chemins, 75 schémas) : voir « Contrats ».
- **Types TS ↔ Pydantic** : script de lecture des `interface` de `frontend/src/shared/types.ts` et des `api.ts`, comparé aux propriétés des schémas OpenAPI générés (noms camelCase, optionnalité).
- **Front** : greps des imports inter-features (barrels ou internes), des appels HTTP (`fetch`, `apiFetch`) hors `api.ts`, des accès d'un store à un autre ; lecture de `frontend/eslint.config.js`.
- **Back** : graphe AST des imports runtime (sans importer le projet), greps de SQL et de `fastapi`/`starlette` hors `api/`, `main.py`, `bootstrap/`, `infra/`.
- **Tests** : seul `tests/test_architecture.py` a été lancé (33 passés). Ni la suite complète, ni le front (eslint, vue-tsc, vitest), ni l'application n'ont tourné.

Code déprécié pour 0.8.0 (CHANGELOG `[Unreleased]` > Deprecated « Chunking (#422) », `CHANGELOG.md:39` ; `[0.7.3]` > Deprecated « Ingestion », `CHANGELOG.md:97` : stores, recherche de chunks, vue graphe) : il reste dans le périmètre. Chaque écart qui le touche porte la mention « (code déprécié, retiré en 0.8.0) ».

---

## Score de compliance

| Métrique | Valeur |
|----------|--------|
| Items conformes | 15 / 16 (33 / 35 en poids) |
| Score | 94 / 100 |
| Écarts CRITICAL | 0 |
| Écarts MAJOR | 1 |
| Écarts MINOR | 0 |
| Écarts INFO | 15 |

Calcul : somme des poids = 35 ; non conforme : 7.4.2 (poids 2). `33 / 35 × 100 = 94,3`, soit **94**.

**Lecture alternative, hors code déprécié** (pas le score officiel) : les deux occurrences restantes de 7.4.2 sont dans du code déprécié (stores, vue graphe) : 35 / 35 = **100**.

| Item | Poids | Conforme | Justification |
|------|-------|----------|---------------|
| 7.1.1 REST-only front/back | 3 | Oui | Aucun fichier, base ni import partagés ; le viewer lit le PDF par l'URL d'export (`features/document/api.ts:52`, `getExportUrl`). |
| 7.1.2 Types TS = schémas Pydantic | 3 | Oui | Chaque paire mappée a les mêmes champs et la même optionnalité, y compris les 11 schémas de l'éditeur ajoutés depuis la référence. Écarts sans effet à l'exécution (champs TS orphelins, `GraphNode`) : [INFO] n°2, n°3. |
| 7.1.3 Front mockable (`api.ts` par feature) | 2 | Oui | Amélioré par #428 (`569c906`) : `/api/health` passe par `features/feature-flags/api.ts:29-30`, le téléchargement d'export par `features/document/api.ts:73-79`. Seule exception : `features/analysis/graphApi.ts:58`, un fichier d'API de feature nommé autrement ([INFO] n°4, déprécié). |
| 7.1.4 Back testable sans front | 2 | Oui | Client de test ASGI (`TestClient`, ou `httpx.AsyncClient`/`ASGITransport`) dans 48 fichiers de `tests/` (42 avec `TestClient`) ; `document-parser/conftest.py:5-8` règle `API_ALLOWED_HOSTS=testserver`, donc la garde `Host` (#380) ne bloque pas les tests, et `tests/test_api_host_guard.py:227-237` teste le refus et l'accès. |
| 7.1.5 Pas de logique métier dupliquée | 2 | Oui | Les règles recopiées côté front sont des gardes d'interface, revalidées par le back : fusion d'un seul type (`features/analysis-editor/commands.ts:87-90`) et bornes MCP (`features/mcp-config/types.ts:59-62`) ([INFO] n°14). |
| 7.2.1 Feature = store + api + ui | 2 | Oui | Structure des features inchangée ; `search/index.ts` retiré ; `reasoning` sans barrel (aucun import inter-feature vers elle). |
| 7.2.2 Frontière barrel + ESLint | 3 | Oui | 10 imports inter-features dans `features/`, tous par barrel (`@/features/<f>` ou `../../document`), contre 15 à la référence ; règle `no-restricted-imports` en place (`frontend/eslint.config.js:28-53`). |
| 7.2.3 Types partagés dans `shared/types.ts` | 2 | Oui | Aucun import de `features/*/types` hors de sa feature. |
| 7.2.4 Store n'accède pas au state d'un autre store | 2 | Oui | Appels d'actions seulement : `features/reasoning/store.ts:51`, `:55` (`focusElement`), `features/admin-config/store.ts:80`, `:95` (`reload`). |
| 7.3.1 Repos → objets du domaine | 2 | Oui | Les dépôts rendent des dataclasses du domaine ou des types nommés ; le nouveau `count_sealed_passwords` rend un `int` (`persistence/store_repo.py:58`). |
| 7.3.2 Pas de types `docling.*` dans les services | 3 | Oui | Aucun import `docling`, `pypdfium2`, `pdf2image` ni `PIL` dans `services/` ni `domain/`. |
| 7.3.3 Changement de DB confiné à `persistence/` | 2 | Oui | Aucun SQL ni `aiosqlite` hors `persistence/`. #428 (`6d82afb`) en a sorti les deux derniers cas : sonde de santé (`persistence/database.py:391`, `probe_database`) et comptage des mots de passe scellés (`persistence/store_repo.py:58`), auparavant dans `bootstrap/factories.py` et `main.py`. |
| 7.3.4 Changement HTTP confiné à `api/` + `main.py` | 2 | Oui | Aucun `fastapi`/`starlette` dans `services/` ni `domain/`. Starlette sert aussi dans les middlewares d'`infra/` et dans `bootstrap/mcp_mount.py:41-42` ([INFO] n°15, et audit 01). |
| 7.4.1 Ports = signatures claires, types domaine | 2 | Oui | Nouveau port `PageBatchMerger` (`domain/ports.py:82`) en types du domaine. Exception connue : `GraphDriverPool.get -> Any` (`domain/ports.py:584-598`), handle opaque ([INFO] n°13, déprécié). |
| 7.4.2 Pas de `dict`/`Any` dans les responses | 2 | **Non** | `api/schemas.py:585` (`StoreResponse.config: dict`) et `api/graph.py:28-33` (`GraphNode`, `extra: "allow"`). Réduit : l'éditeur est typé. Voir [MAJ]. |
| 7.4.3 Format de réponse cohérent | 1 | Oui | `{detail}` partout. 421 (garde `Host`, `infra/host_guard.py:113`), 413 (`infra/body_limit.py:85-86`) et 429 répondent en JSON. Erreurs d'édition traduites en un point (`api/errors.py:17-25`). |

---

## Écarts constatés

### [MAJ] `dict` non typé dans les schémas de réponse des stores et de la vue graphe (code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/api/schemas.py:570` (`StoreResponse`), `:585` (`config: dict`) ; `document-parser/api/graph.py:28-33` (`GraphNode`, `model_config = {"extra": "allow"}`), servi par `api/graph.py:66-72`.
- **Constat** : **réduit** depuis la référence. Les quatre occurrences de l'éditeur (`model`, `tree`, `payload` de l'historique) sont typées. L'OpenAPI déclare `AnalysisEditorModelResponse`, `EditorElementResponse`, `EditorTreeNodeResponse`, `EditorProvenanceResponse` et sept `*PayloadResponse`. Restent la configuration d'un store, libre selon son type, et le nœud du graphe, qui accepte des champs non déclarés que le front lit (`features/analysis/graphApi.ts:20-36`). Les deux surfaces sont dépréciées. `StoreCreateRequest.config` et `StoreUpdateRequest.config` (`api/schemas.py:604`, `:626`) et `ImportAnalysisRequest.document` (`:512`) sont des requêtes, hors item.
- **Règle violée** : 7.4.2 (poids 2).
- **Remédiation** : aucune avant 0.8.0, qui retire stores et vue graphe. Sinon : `OpenSearchStoreConfig` / `Neo4jStoreConfig` en union discriminée par `kind`, et un `GraphNode` aux champs déclarés. Effort S.

### [INFO] n°1 — Le format de chunk stocké est le contrat du front (code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/api/schemas.py:149` (`AnalysisResponse.chunks_json: str | None`), servi tel quel (`api/analyses.py:36`, `api/analysis_edits.py:39`) ; parsé en `Chunk[]` par `frontend/src/features/analysis/store.ts:65-67` et `frontend/src/pages/DocParseTab.vue:213-215`.
- **Constat** : le JSON écrit par `domain/chunk_serialization.py` traverse l'API sous forme de chaîne et le front en connaît les clés. L'OpenAPI ne le décrit pas. La docstring de `domain/chunk_serialization.py:13-14` dit l'inverse. #381 garde les mêmes clés, rien ne casse.

### [INFO] n°2 — Écarts sans effet entre `Document` TS et `DocumentResponse`

- **Localisation** : `frontend/src/shared/types.ts:45` (`stores?`) et `:48` (`chunksStale?`), absents de `DocumentResponse` ; `status` (`api/schemas.py:113`) absent du TS ; `currentAnalysisId` déclaré (`shared/types.ts:51`) mais lu nulle part dans `frontend/src` ; `HealthResponse` TS (`features/feature-flags/api.ts:6`) sous-ensemble du Pydantic (`api/schemas.py:63`).
- **Constat** : champs orphelins reconduits, toujours optionnels, donc sans erreur à l'exécution. Le champ `currentAnalysisId` n'a plus de lecteur depuis le retrait du chemin de l'espace de travail : la divergence relevée à la référence a disparu, mais le champ reste.

### [INFO] n°3 — `GraphNode` TS déclare des champs que le schéma ne connaît pas (code déprécié, retiré en 0.8.0)

- **Localisation** : `frontend/src/features/analysis/graphApi.ts:20-36` (`docling_label`, `self_ref`, `prov_page`, `provs`, `level`, `page_no`, `chunk_index`, `title`, `doc_id`, `token_count`, `text`) contre `document-parser/api/graph.py:28-33`.
- **Constat** : le contrat réel passe par `extra: "allow"` ; c'est la cause du MAJ ci-dessus. La réponse du graphe est aussi en snake_case (`GraphResponse.doc_id`, `api/graph.py:44-51`), seule exception à l'alias camelCase de l'API.

### [INFO] n°4 — Appel HTTP dans `graphApi.ts`, pas dans `api.ts` (code déprécié, retiré en 0.8.0)

- **Localisation** : `frontend/src/features/analysis/graphApi.ts:58`.
- **Constat** : isolé dans un fichier d'API de la feature, donc mockable. Seul appel hors d'un `api.ts` depuis #428.

### [INFO] n°5 — Les services portent des codes HTTP (`http_status`), dans 14 modules

- **Localisation** : `document-parser/services/errors.py` et 13 autres modules de `services/` (grep `http_status`).
- **Constat** : 12 → 14 modules depuis la référence. Toujours sans import FastAPI ; un transport non HTTP doit réinterpréter ces codes.

### [INFO] n°6 — Séquence d'historique inconnue → 400, pas 404

- **Localisation** : `document-parser/services/analysis_edit_service.py:193` ; traduction `api/errors.py:21`.
- **Constat** : inchangé.

### [INFO] n°7 — La page de détail reconstruit une `Analysis` à partir d'un summary

- **Localisation** : `frontend/src/pages/AnalysisDetailPage.vue:105-130` (`buildAnalysisFrame`).
- **Constat** : inchangé. Pas de route `GET /api/analyses/{id}/summary`.

### [INFO] n°8 — Un utilitaire de `shared/` réexporté par le barrel d'une feature

- **Localisation** : `frontend/src/features/analysis-editor/types.ts:86`.
- **Constat** : inchangé.

### [INFO] n°9 — Pages, shell et `shared` importent les internes des features

- **Localisation** : 45 imports profonds (hors `index`) dans 13 fichiers de `pages/`, `app/` et `shared/` ; `pages/DocParseTab.vue` en porte 12, `pages/StudioPage.vue` 6, `shared/ui/AppSidebar.vue:55-56` 2.
- **Constat** : inchangé sur le principe. Les pages ne sont pas des features ; la règle de 7.2.2 ne les vise pas.

### [INFO] n°10 — Le motif ESLint ne couvre pas tous les chemins profonds

- **Localisation** : `frontend/eslint.config.js:31-48`.
- **Constat** : inchangé. Les motifs ne prennent que `store`, `api` et `ui` à un ou deux niveaux. `../features/<f>/store` depuis `pages/`, et `../../<f>/<fichier>` (ex. `treeReveal`, `linkedView`), passent.

### [INFO] n°11 — Contrat `Range` du viewer testé, borne FastAPI non resserrée

- **Localisation** : `document-parser/pyproject.toml:10` (`fastapi>=0.115.0,<1.0.0`).
- **Constat** : inchangé depuis la référence.

### [INFO] n°12 — `/export` et `/preview` ne documentent pas leurs réponses

- **Localisation** : `document-parser/api/documents.py:108-120`, `:150-157`.
- **Constat** : inchangé (réponses binaires sans `responses=` dans l'OpenAPI).

### [INFO] n°13 — `GraphDriverPool.get` renvoie `Any` (code déprécié, retiré en 0.8.0)

- **Localisation** : `document-parser/domain/ports.py:584-598`.
- **Constat** : inchangé ; handle opaque, pas de type Neo4j exposé.

### [INFO] n°14 — Règles recopiées côté front

- **Localisation** : `frontend/src/features/analysis-editor/commands.ts:87-90` (un seul type par fusion) ; `frontend/src/features/mcp-config/types.ts:59-62` (bornes MCP).
- **Constat** : inchangé ; gardes d'interface que le back revalide.

### [INFO] n°15 — Le back construit des URL de la SPA ; Starlette hors `api/`

- **Localisation** : `document-parser/services/citation_service.py:230-233` (`build_deep_link`) ; `document-parser/bootstrap/mcp_mount.py:41-42`.
- **Constat** : inchangé.

---

## Contrats : vérification

| Surface | Méthode | Résultat |
|---------|---------|----------|
| OpenAPI, arbre actuel vs `3072da2` | `app.openapi()` aux deux arbres, JSON trié, `cmp` | **Identique** (127 016 octets, 44 chemins, 86 schémas). #428 (renommage `job_id` → `analysis_id`, requête `analysisId` partagée, port optionnel) et #380/#381 ne changent rien de déclaré. |
| OpenAPI, arbre actuel vs `a12b744` | idem, diff des chemins, schémas, propriétés et paramètres | Chemin retiré : `POST /api/documents/{doc_id}/analysis-edits/rebuild`. 11 schémas ajoutés, ceux de l'éditeur. `AnalysisEditorResponse` perd `referenceChanges` et `warnings`, et `model`/`tree` sont typés. `MoveElementEditRequest` perd `beforeElementId`. `DocumentResponse` gagne `currentAnalysisId`. `GET /api/analyses/summaries` prend `documentId`. Bornes ajoutées aux requêtes de l'éditeur. Tout touche l'éditeur, nouveau en 0.7.4 et donc jamais publié, ou figure au CHANGELOG `[Unreleased]` (`CHANGELOG.md:18`, `:24`, `:25`). Le front n'utilise aucun champ retiré (grep de `beforeElementId`, `referenceChanges`, `rebuild` vide côté API). |
| Formats JSON stockés (#381) | lecture de `domain/chunk_serialization.py` et de `git show 3072da2:` des services | Mêmes clés qu'avant (`sourcePage`, `tokenCount`, `docItems`, `selfRef`, `documentId`, `createdAt`, `updatedAt`). Les champs de push, de diff et d'historique servis par `api/document_chunks.py` sont inchangés (OpenAPI identique). |
| Garde `Host` (#380) | lecture de `infra/host_guard.py`, `main.py:118-121`, `conftest.py:5-8` | Changement de comportement par défaut, documenté en BREAKING CHANGES ; le refus est un JSON `{detail}` 421, cohérent avec 7.4.3. |

Non vérifié : les réponses réelles en exécution (aucune app lancée), le catalogue MCP (non régénéré pour ce recheck), le comportement de nginx.

---

## Delta vs référence (`a12b744`)

**Score : 94 → 94 (=).** Aucun item n'a changé d'état. Le seul non conforme, 7.4.2, est réduit : il ne reste que du code déprécié.

| # | Référence | Ici | Statut | Preuve |
|---|-----------|-----|--------|--------|
| 7.1.1 | Oui | Oui | Inchangé | — |
| 7.1.2 | Oui | Oui | Inchangé (contrat de l'éditeur étendu et typé) | Paires TS/Pydantic alignées |
| 7.1.3 | Oui | Oui | Amélioré | Santé et export par `api.ts` (#428) ; reste `graphApi.ts:58` (déprécié) |
| 7.1.4 | Oui | Oui | Inchangé | `conftest.py:8` adapté à la garde `Host` |
| 7.1.5 | Oui | Oui | Inchangé | — |
| 7.2.1 | Oui | Oui | Inchangé | — |
| 7.2.2 | Oui | Oui | Amélioré | 15 → 10 imports inter-features, cycle `document` ↔ `analysis` disparu |
| 7.2.3 | Oui | Oui | Inchangé | — |
| 7.2.4 | Oui | Oui | Inchangé | — |
| 7.3.1 | Oui | Oui | Inchangé | — |
| 7.3.2 | Oui | Oui | Inchangé | — |
| 7.3.3 | Oui | Oui | Renforcé | SQL du bootstrap et de `main.py` déplacé dans `persistence/` (`6d82afb`) |
| 7.3.4 | Oui | Oui | Inchangé | — |
| 7.4.1 | Oui | Oui | Inchangé | Port optionnel `PageBatchMerger` typé |
| 7.4.2 | Non | Non | **Réduit** | Éditeur typé ; restent `api/schemas.py:585`, `api/graph.py:33` (déprécié) |
| 7.4.3 | Oui | Oui | Amélioré | 421 en JSON (#380) |

INFO de la référence :
- **résolus** : client de l'éditeur dupliqué dans `document` (plus de route `analysis-edits` dans `features/document/api.ts`) ; `except` génériques de `/preview` (la route ne traduit plus que les `ServiceError`, `api/documents.py:160-163`) ; `/pages` 500 → 422 (`api/documents.py:176-179`, une erreur non PDF remonte en 500) ; cycle de barrels `document` ↔ `analysis` ;
- **inchangés** : `Range`, page de détail, `http_status` (étendu, 12 → 14), séquence 400, règles de fusion, `/preview` sans réponse documentée, imports profonds des pages, `GraphDriverPool`, `parseAnalysisPages`, bornes MCP, URL SPA, Starlette dans `mcp_mount`, champs orphelins, motif ESLint ;
- **nouveaux INFO** : n°1 (format de chunk stocké exposé par `chunksJson`, déprécié), n°3 (`GraphNode` TS), n°4 (`graphApi.ts`, séparé de 7.1.3).

Aucun nouvel écart CRIT, MAJ ou MIN.

---

## Points positifs

- **Contrat déclaré figé par #428 et par les quatre commits du plan qualité** : OpenAPI identique octet pour octet à `3072da2`, malgré le renommage transverse `job_id` → `analysis_id`.
- **Éditeur entièrement typé dans l'OpenAPI** : modèle, arbre et payloads d'historique ont leurs schémas, et les requêtes sont bornées.
- **Tous les appels HTTP du front passent par un fichier d'API de feature**, santé et export compris.
- **Moins de couplage entre features** : 10 imports inter-features, tous par barrel, plus de cycle.
- **Base de données confinée à `persistence/`**, bootstrap compris.
- **Erreurs homogènes** : même les middlewares (421, 413, 429) répondent `{detail}` en JSON.

---

## Verdict partiel : GO

Score **94/100** (inchangé), 15/16 items conformes, **0 CRIT**, **1 MAJ** (7.4.2, entièrement dans du code déprécié, sous le seuil master de > 3), **0 MIN**, 15 INFO. Lecture alternative hors code déprécié : 100.

Réserve : contrat vérifié par génération de l'OpenAPI et par lecture. Je n'ai exécuté ni l'application, ni la suite backend complète, ni les outils du front (eslint, vue-tsc, vitest).
