# Rapport d'audit : Performance & Ressources

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `release-0.7.4-final/12-performance.md` (arbre `a744f48` : 95/100, 12/13,
0 CRIT, 0 MAJ, 3 MIN, 16 INFO)

Méthode : lecture complète des items sur l'arbre actuel (`document-parser/` hors `.venv/`,
`frontend/src/`, templates nginx), `git log` / `git diff` sur `a744f48..HEAD` (dont
`3072da2..HEAD` : #428, #380, #378, #381, #382), lecture (sans les modifier) de FastAPI 0.141.1,
pydantic 2.13.4, aiosqlite 0.22.1 et docling-core 2.92.0 installés dans `document-parser/.venv`
(mêmes versions dans `uv.lock` qu'à `a744f48`). Lancé : `pytest tests/test_source_service.py`
seulement (33 passés), et quatre micro-mesures sur des documents **synthétiques** construits avec
docling-core (scripts hors dépôt, machine à 4 CPU, donc pool de threads par défaut
`min(32, 4 + 4) = 8`). Pas lancé : suites complètes, ruff, outillage node, Docker, uvicorn.
« Mesuré » = ces micro-mesures ; tout le reste est **estimé** à la lecture.

Document synthétique de référence : 300 pages, 15 000 éléments texte avec provenance, JSON Docling
de 10,6 Mo, Markdown 2,9 Mo, HTML 3,0 Mo (mesuré).

---

## Score de compliance

| Métrique | Valeur |
|----------|--------|
| Items conformes | 11 / 13 (17 / 21 en poids) |
| Score | 81 / 100 |
| Écarts CRITICAL | 1 |
| Écarts MAJOR | 0 |
| Écarts MINOR | 3 |
| Écarts INFO | 21 |

### Détail par item

| # | Item | Poids | Référence (`a744f48`) | Conforme | Justification (arbre de `dafaa9f`) |
|---|------|-------|-----------|----------|---------------|
| 12.1.1 | Pas de requête N+1 | 2 | Oui | Oui | **#428 vérifié** : `show_sources` crée un mémo `ParseMemo` par appel (`services/source_service.py:103-104`) et le passe à chaque vérification (`:191-194` → `services/citation_service.py:110-113`) ; `ParseLoader.load_once` charge chaque `(document, version)` une seule fois, échecs compris (`services/parse_loader.py:120-135`) ; la carte réutilise ce chargement (`source_service.py:109`). Pour 50 citations d'une même épingle : 2-3 requêtes (parses courantes, `:162-175`) + 2-3 (premier chargement) + 2 (`get_outline`, `services/navigation_service.py:121`) = **6 à 8 requêtes, contre ~105** à la référence. Tests `tests/test_source_service.py:344-386` relancés (33 passés dans le fichier). Ailleurs : résolveur groupé (`services/current_analysis.py:36-67`), sauvegarde de l'éditeur en un `executemany` (`persistence/analysis_edit_repo.py:197-214`), chunks en `executemany` (`persistence/chunk_repo.py:88,169`), stores par `GROUP BY` et liens par `IN` (`services/store_service.py:227,397`), MCP `find_documents` borné (`services/navigation_service.py:93-98`). Seule boucle à requête unitaire : `list_pushes`, une lecture par store distinct de la page (code déprécié, INFO). |
| 12.1.2 | Fichiers temporaires supprimés | 2 | Oui | Oui | Upload copié par blocs de 64 Kio depuis le fichier temporaire du formulaire, fichier partiel supprimé en cas d'échec (`infra/document_file_store.py:26-37`) ; PDF supprimé si la limite de pages refuse (`services/document_service.py:130-140`) ou si l'insertion échoue (`:105-110`) ; le formulaire (et son `SpooledTemporaryFile`) est fermé par FastAPI après la réponse (`fastapi/routing.py:430-431`). Aucun `tempfile` dans le code. |
| 12.1.3 | `MAX_CONCURRENT_ANALYSES` respectée | 2 | Oui | Oui | `asyncio.Semaphore(settings.max_concurrent_analyses)` (`bootstrap/factories.py:215` → `services/analysis_service.py:117`), pris autour de toute l'analyse (`:421-422`), valeur ≥ 1 validée (`infra/settings.py:157-160`) ; en local, conversions en plus sérialisées par `_converter_lock` (`infra/local_converter.py:105-122`). Hors sémaphore : imports, projections, rendus, Ask (INFO). |
| 12.1.4 | Opérations longues hors event loop | 3 | Oui | **Non** | Conversion, fusion de lots, chunking, import, projections de l'éditeur, réponse de l'éditeur, rendus, tailles de pages, index MCP, marques de citation : en thread (`infra/local_converter.py:201,204`, `infra/local_chunker.py:123`, `services/analysis_service.py:185,441`, `services/analysis_edit_service.py:278,305`, `api/analysis_edits.py:62`, `services/preview_service.py:90,107,112`, `services/parse_loader.py:146`, `services/source_service.py:160`, `services/citation_image_service.py:73`). **Mais** Ask valide le `DoclingDocument` entier **sur la loop** à chaque question (`infra/docling_agent_reasoning.py:161,191-195`) : **1,2 s mesuré** à 300 pages. Chemin opt-in, présent à l'identique à `a744f48` : constat nouveau, pas une régression. Voir CRIT. |
| 12.1.5 | Pas de fichier entier en mémoire | 2 | Oui | Oui | **Amélioré** : l'upload n'est plus lu en entier (avant : PDF tenu deux fois en mémoire), il est copié par blocs dans un thread et compté par chemin (`services/document_service.py:84-96,190-196`, `infra/pdf_inspector.py:52-56`, commit `7cfe762`). Rendu poppler et pdfium par chemin (`infra/page_raster.py:26-41`, `infra/pdf_inspector.py:27-50`), export PDF en `FileResponse` (`api/documents.py:138-143`), PDF.js par plages de 256 Kio (`frontend/src/features/document/ui/usePdfDocument.ts:6-23`). Restent en mémoire par nécessité : le corps de l'import (≤ 200 Mo, `infra/body_limit.py:68-82`) et le PDF envoyé à Docling Serve (`infra/serve_converter.py:113`). |
| 12.2.1 | Watchers avec cleanup | 2 | Oui | Oui | `watch` déclarés dans `setup` (arrêtés au démontage) ou dans des stores singletons ; observers déconnectés (`BboxCanvas.vue:318-321`, `PdfPageCanvas.vue:93-97`, `PagePreviewWithOverlay.vue:565-566`, `BboxOverlay.vue:235-236`) ; tâche PDF.js détruite (`usePdfDocument.ts:57-60`) ; horloge arrêtée (`AnalysisProgressBar.vue:38-39`). Aucun nouveau `watch` depuis la référence. Petit minuteur de recherche non annulé (INFO). |
| 12.2.2 | Listeners retirés au démontage | 2 | Oui | Oui | `DocumentActionsMenu.vue:98-99`, `DownloadDropdown.vue:206-213`, `TableModal.vue:46-47`, `AnalysisEditor.vue:416-425`, `StudioPage.vue:453-454,468-469,575-579`. |
| 12.2.3 | Annulation / debounce | 1 | Oui | Oui | Aperçu de l'éditeur différé et annulé (`features/analysis-editor/previewScheduler.ts:15-34`, `store.ts:217-227`) ; recherche différée de 300 ms (`pages/DocsLibraryPage.vue:234-241`) ; chargement PDF.js abandonné au changement de document (`usePdfDocument.ts:26-45`). |
| 12.2.4 | Pas de re-render excessif | 1 | Oui | Oui | Données dérivées en `computed` (`DocParseTab.vue:295`, `features/analysis/store.ts:64-71`, `DocsLibraryPage.vue:258`), fenêtre de rendu des pages (`PagePreviewWithOverlay.vue:228`). Les icônes partagées de #428 sont des composants SFC : une instance par icône, négligeable. |
| 12.2.5 | Assets lourds optimisés | 1 | Oui | Oui | Inchangé : logo 256×256 de 61 510 octets, chunk PDF.js chargé à la demande (`usePdfDocument.ts:35`), gzip JS/CSS/SVG (`nginx.conf.template:4-8`). |
| 12.3.1 | Cache nginx des statiques | 1 | Oui | Oui | Inchangé : `/assets/` un an, `immutable` (`nginx.conf.template:26-35`, `frontend/nginx.conf.template:26-35`). |
| 12.3.2 | Réponses API de taille raisonnable | 1 | Non | **Non** | Le double chargement au workspace a disparu avec son chemin (`1ad4846`). Restent : réponse de l'éditeur complète, avec un `result` qui porte `contentHtml` (jamais lu par le front) et `chunksJson` (non lu par l'éditeur), renvoyée à chaque aperçu ; la page d'analyse charge l'analyse complète puis l'éditeur la recharge. Voir MIN. |
| 12.3.3 | Health check léger | 1 | Oui | Oui | `SELECT 1` (`persistence/database.py:391-394`, `main.py:150-191`), hors rate limiter (`infra/rate_limiter.py:59`). Le garde `Host` (#380) s'applique à `/api/health` : ~1 µs, voir INFO middlewares. |

Poids total = 21. Non conformes : 12.1.4 (3) + 12.3.2 (1). Poids conformes = 17.
`17 / 21 × 100 = 80,95` → **81 / 100**. Un CRIT : verdict **NO-GO** malgré un score ≥ 80.

Lecture alternative hors code déprécié : **81 / 100, identique** (aucun des deux items non
conformes ne porte sur du code déprécié ; les écarts dépréciés sont tous des INFO).
Seconde lecture, non officielle : en excluant le chemin opt-in Ask (absent de l'image par
défaut), 12.1.4 redeviendrait conforme : 20 / 21 = 95, GO.

---

## Écarts constatés

### [CRIT] Ask valide le document Docling complet sur l'event loop, à chaque question (item 12.1.4)

- **Localisation** : `document-parser/infra/docling_agent_reasoning.py:161` (`doc = _parse_document(deps, document_json)`, appel synchrone dans la coroutine `run`) → `:191-195` (`DoclingDocument.model_validate_json(document_json)`) ; seul l'agent passe en thread (`:198-202`). Appelé par `services/reasoning_service.py:103-115`, route `POST /api/documents/{id}/reasoning` (`api/reasoning.py:29-34`).
- **Constat** :
  - Chaque question Ask relit le `document_json` de l'analyse courante et le valide en
    `DoclingDocument` sur la loop. Mesuré sur le document synthétique (10,6 Mo, 15 000
    éléments) : `model_validate_json` **1 185 ms**, contre 66 ms pour un simple `json.loads`.
    Le coût est à peu près linéaire : environ 0,11 s par Mo. Un document importé de 200 Mo
    (plafond de l'import) bloquerait la loop de l'ordre de 20 s (**estimé**, extrapolation
    linéaire). Pendant ce temps, aucune autre requête n'est servie : plages PDF.js, aperçus de
    l'éditeur, MCP, health check.
  - C'est l'opération qui avait valu le CRIT 12.1.4 du premier audit 0.7.4 (validation du
    document entier sur la loop dans l'éditeur, corrigée par #394). Le seuil retenu ensuite par
    le re-audit (« sous 120 ms pour 300 pages ») est dépassé d'un facteur 10.
  - Chemin **opt-in** : `REASONING_ENABLED=false` par défaut (`infra/settings.py:53`), paquets
    absents de l'image par défaut (groupe `reasoning`, `pyproject.toml:48-61`, image construite
    avec `WITH_REASONING=true`, `Dockerfile:87-103`), Ask masqué par défaut (`ASK_MODE=hidden`).
    Mais la fonction est livrée, documentée (`docs/configuration.md:37-44,166-173`) et
    activable à chaud dans **Settings** quand les paquets sont présents (#317).
  - Pas une régression : le même appel est à `a744f48`
    (`infra/docling_agent_reasoning.py:162`). Aucun rapport précédent ne l'avait relevé.
- **Règle violée** : 12.1.4 (poids 3).
- **Remédiation** : `doc = await asyncio.to_thread(_parse_document, deps, document_json)`, ou
  valider le document dans le même thread que `run_with_trace` ; test qui vérifie que la
  validation ne tourne pas sur la loop, sur le modèle de celui de l'éditeur. Effort XS.
  À considérer aussi : un sémaphore pour les questions Ask (voir INFO concurrence).

### [MIN] Réponses de l'éditeur volumineuses ; résultat chargé deux fois sur la page d'analyse (item 12.3.2) — modifié

- **Localisation** : `document-parser/api/schemas.py:141-156` (`AnalysisResponse`, dont
  `content_html` et `chunks_json`), `:287-295` (`AnalysisEditorResponse.result`) ;
  `frontend/src/pages/AnalysisDetailPage.vue:121-151` ;
  `frontend/src/features/analysis-editor/store.ts:83-91,217-227` ;
  `frontend/src/shared/types.ts:75` (seule mention de `contentHtml` côté front).
- **Constat** :
  - Partie workspace de la référence : **supprimée** avec le chemin de chargement du store
    document (`1ad4846`).
  - Restent : chaque réponse de l'éditeur (chargement, aperçu à chaque pause de 400 ms,
    activation) porte le résultat complet : Markdown, HTML, pages, chunks. L'éditeur ne lit que
    `pagesJson` et `contentMarkdown` ; `contentHtml` n'est lu nulle part dans le front, il pèse
    autant que le Markdown (3,0 Mo contre 2,9 Mo sur le document synthétique, mesuré) et voyage
    aussi dans `GET /api/analyses/{id}`.
  - `AnalysisDetailPage` télécharge les 200 derniers résumés pour en garder un (`:121-128`),
    puis l'analyse complète (`:131-151`) ; en mode édition, l'éditeur recharge le même résultat
    dans sa réponse (`store.ts:91`).
- **Règle violée** : 12.3.2 (poids 1).
- **Remédiation** : retirer `contentHtml` (et `chunksJson` pour l'éditeur) des réponses que le
  front lit, ou une vue légère `?fields=` ; ne renvoyer que `pagesJson` et `contentMarkdown` dans
  `AnalysisEditorResponse.result` ; résumé par id (`GET /api/analyses/{id}/summary`). Effort M.

### [MIN] Suivi des analyses à 3 s sans plafond de durée — inchangé (hors checklist)

- **Localisation** : `frontend/src/features/analysis/store.ts:177-189`.
- **Constat** : inchangé ; un `setInterval` asynchrone sans garde « requête en cours ».
- **Remédiation** : plafond de durée, comme le polling unitaire (`MAX_POLLING_DURATION`,
  `:39`). Effort S.

### [MIN] Suppression et fusion en masse : la part de Docling reste quadratique — inchangé (hors checklist)

- **Localisation** : `document-parser/infra/docling_editor.py:142-166` (`_delete_elements`),
  `:225`, `:227-254` (`_gather_merge_run`), `:290` (`_move_subtree`) ; docling-core 2.92.0
  `docling_core/types/doc/document.py:1011,1062,1076,1200` (mêmes lignes qu'à la référence) ;
  rejeu à chaque aperçu `services/analysis_edit_service.py:130-143`.
- **Constat** : inchangé. Les refactorings de longueur de fonction (`ccfa928`, `b1d6495`) ne
  changent pas la complexité ; la seconde forme de déplacement a été retirée (`0ac6ee2`).
- **Remédiation** : celle de la référence (aperçu incrémental depuis le cache, contournement
  de la recherche linéaire de Docling, test du cas plat). Effort M.

### [INFO] Sérialisation finale de la réponse de l'éditeur sur la loop — inchangé

- **Localisation** : `document-parser/api/analysis_edits.py:59-75` ; FastAPI 0.141.1.

### [INFO] Reliquat de CPU et d'I/O sur la loop, hors éditeur et hors Ask — chiffré

- **Localisation et coûts** :
  - Arbre du document : `json.loads` + `build_tree_nodes` (`services/document_tree_service.py:66-71`) : 67 ms à 300 pages (mesuré au re-audit).
  - Moteur Docling Serve, une fois par conversion : `response.json()` puis `_parse_response`
    (`infra/serve_converter.py:129-131,218-248`) : 67 + 125 ms sur une réponse de 16,6 Mo
    (mesuré).
  - Import : FastAPI décode le corps JSON sur la loop (`fastapi/routing.py:433-446`) avant la
    route (`api/analyses.py:75-90`) : 66 ms par 10,6 Mo (mesuré), ~1,25 s au plafond de 200 Mo
    (**estimé**).
  - `pages_json` en fin d'analyse (`services/analysis_service.py:479`) ; hachage du
    `document_json` (`services/analysis_edit_service.py:80,348`) ; `stat`/`realpath`/`unlink`
    des chemins (`services/preview_service.py:89`, `services/export_service.py:119-120`,
    `services/document_service.py:186`) : µs à quelques ms.
- **Suggestion** : `build_tree_nodes` et `_parse_response` en `to_thread`.

### [INFO] Concurrence : projections, imports, rendus et questions Ask sans borne, pool partagé — étendu

- **Localisation** : `services/analysis_edit_service.py:300-309` ; `services/analysis_service.py:169-199` (import hors sémaphore) ; `services/preview_service.py:109-114` ; `infra/docling_agent_reasoning.py:198-202`.
- **Constat** : tout passe par le pool par défaut, `min(32, CPU + 4)` threads (8 sur cette
  machine, 20 sur celle de la référence). Une question Ask occupe un thread pendant toute la
  boucle LLM (dizaines de secondes, **estimé**) ; en local, deux analyses en attente du
  `_converter_lock` occupent chacune un thread jusqu'à 300 s (`infra/local_converter.py:105`).
  Sans risque en usage mono-utilisateur ; le scénario de famine reste celui du rejeu Docling.

### [INFO] Verrou pdfium partagé avec Docling — inchangé

- **Localisation** : `document-parser/infra/pdf_inspector.py:27-50`, `infra/page_text.py:24-25`.

### [INFO] `index.html` sans en-tête de cache explicite — inchangé

- **Localisation** : `nginx.conf.template:19-21`, `frontend/nginx.conf.template:19-21`.

### [INFO] Logo de 256×256 utilisé en favicon ; `favicon.svg` non référencé — inchangé

- **Localisation** : `frontend/public/logo.png` (61 510 octets), `frontend/index.html:7`.

### [INFO] Cache mono-slot `_unedited_projection` — inchangé

- **Localisation** : `services/analysis_edit_service.py:71,79-83,100-101`.

### [INFO] Cache de previews sans coalescence — inchangé

- **Localisation** : `services/preview_service.py:91-96`.

### [INFO] PDF.js : un document par visionneuse — inchangé

- **Localisation** : `frontend/src/features/document/ui/usePdfDocument.ts:48-63`.
- **Constat** : chaque plage de 256 Kio est une requête `/api/` comptée par le rate limiter,
  global derrière nginx (MIN de l'audit 08).

### [INFO] Réactivité profonde sur les réponses de l'éditeur — inchangé

- **Localisation** : `frontend/src/features/analysis-editor/store.ts:30,32` (`saved`, `preview` en `ref`).

### [INFO] SQLite : connexion par appel, pas de WAL — inchangé

- **Localisation** : `persistence/database.py:373-388`.
- **Constat** : inchangé (chaque `aiosqlite.connect` démarre un thread). La transaction de
  sauvegarde de l'éditeur gagne un `UPDATE` de `engine_version` (`persistence/analysis_edit_repo.py:214-217`), négligeable.

### [INFO] Lectures de la ligne d'analyse complète pour quelques champs — inchangé

- **Localisation** : `persistence/database.py:78-94` (colonnes de résumé après les colonnes
  lourdes) ; `services/version_service.py:183` (vérifie deux champs) ;
  `services/current_analysis.py:74` ; `services/document_tree_service.py:56`.

### [INFO] `nest_by_heading` : constante plus élevée — inchangé

- **Localisation** : `document-parser/domain/heading_tree.py:51-91`.

### [INFO] Historique : union de payloads sans discriminant — inchangé

- **Localisation** : `document-parser/api/schemas.py`, `api/analysis_edits.py:78-89`.

### [INFO] Middlewares — garde `Host` désormais actif par défaut (#380)

- **Localisation** : `infra/host_guard.py:89-114`, `main.py:96-122`, `infra/body_limit.py`.
- **Constat** : le garde est un middleware ASGI pur, le plus externe ; il ne lit que les
  en-têtes, ne touche pas à la réponse et ne s'installe pas avec `*`. Coût mesuré : **0,97 µs**
  par requête `/api` (construction de `Headers`, regex, recherche dans un ensemble). Une requête
  refusée ne passe ni par le rate limiter ni par les routes ; le refus est journalisé en DEBUG.

### [INFO] Mémoire des caches de processus — nouveau constat

- **Localisation** : `services/navigation_config.py:36-45`, `services/parse_loader.py:161-173` ;
  `infra/preview_cache.py:21-42` ; `infra/rate_limiter.py:65,74`.
- **Constat** : index de parse MCP borné à 4 entrées et 24 M caractères de JSON source ; la
  mémoire retenue vaut 4 à 15 fois ce JSON (facteur mesuré et documenté par le projet), soit
  jusqu'à ~100-360 Mo (**estimé**). Previews bornées à 16 Mo. Compteurs du rate limiter : un
  par IP cliente, jamais purgés (quelques centaines d'octets chacun ; une seule IP derrière
  nginx).

### [INFO] Pagination — nouveau constat

- **Localisation** : `persistence/document_repo.py:67-81` et `api/documents.py:76-80` ;
  `persistence/analysis_repo.py:87-100` ; `api/document_versions.py:54-63` ;
  `api/document_chunks.py:76-83`.
- **Constat** : `GET /api/documents` plafonne à 200 documents sans `offset` exposé (au-delà, la
  bibliothèque n'affiche que les 200 plus récents) ; résumés par document, versions et chunks
  sans plafond ; seul l'historique des pushes est paginé. Le front affiche toutes les lignes
  reçues (`DocsLibraryPage.vue:90`), légères.

### [INFO] Minuteur de recherche non annulé au démontage — nouveau constat

- **Localisation** : `frontend/src/pages/DocsLibraryPage.vue:234-247`.
- **Constat** : si l'on quitte la page moins de 300 ms après une frappe, le minuteur appelle
  `router.replace({ query })` sur la page suivante. Pas de fuite durable.

### [INFO] Versions : la liste décode tous les instantanés de chunks sur la loop (code déprécié, retiré en 0.8.0)

- **Localisation** : `api/document_versions.py:30-36,54-63` ; `persistence/document_version_repo.py:62-66` (`SELECT *`) ; `services/version_service.py:94-109,149-153`.
- **Constat** : pour compter les chunks, la route lit chaque `chunks_snapshot` et le décode sur
  la loop. Une version est ajoutée à chaque analyse et à chaque re-chunk, jamais purgée : à
  3 000 chunks, ~40 ms par version, 0,4 s pour 10 versions (**estimé**). Aucun écran n'appelle
  la route (tiroir d'historique retiré, `1ad4846`). La restauration décode aussi l'instantané
  sur la loop. #381 ne fait que déplacer ces fonctions dans `domain/chunk_serialization.py`
  (`:75-115`), à coût égal.
- **Suggestion** : compter en SQL (`json_array_length`) ou stocker le nombre.

### [INFO] Pools OpenSearch et Neo4j qui ne font que croître (code déprécié, retiré en 0.8.0)

- **Localisation** : `infra/opensearch_pool.py:43-76`, `infra/neo4j/driver_pool.py:55-106`.
- **Constat** : la clé inclut maintenant le mot de passe (`b6d0785`) et les évictions ont été
  retirées (`dc15d13`) : chaque changement d'adresse ou de mot de passe d'un store ouvre un
  client de plus, gardé jusqu'à l'arrêt. Documenté, voulu (une ingestion peut tourner sur
  l'ancien), borné par les opérations d'administration.

### [INFO] Push de chunks, ingestion et graphe : sérialisations sur la loop (code déprécié, retiré en 0.8.0)

- **Localisation** : `services/chunk_push_service.py:129-135,266-279` ;
  `domain/chunk_serialization.py:60-62` ; `services/ingestion_service.py:116` ;
  `infra/neo4j/tree_writer.py:351`.
- **Constat** : #381 garde l'aller-retour JSON du push (sérialisé par `dump_ingestion_chunks`
  puis relu par `json.loads` dans l'ingestion), sur la loop, comme avant ; le document est lu
  deux fois (`:129,133`) ; l'historique lit un store par store distinct de la page (borné par
  le nombre de stores). Neo4j décode et prépare l'arbre sur la loop quand il est branché. #381
  n'ajoute qu'une copie dataclass → modèle de réponse par entrée, négligeable.

---

## Delta vs rapport de référence

| Item / écart de la référence (`a744f48`) | Statut à `dafaa9f` | Preuve |
|---|---|---|
| 12.1.1 Oui | **Inchangé (Oui), renforcé** : #428 charge chaque parse une fois par carte, ~105 → 6-8 requêtes pour 50 citations | `services/parse_loader.py:120-135`, `services/source_service.py:103-109` |
| 12.1.2 Oui | Inchangé | `infra/document_file_store.py:26-37` |
| 12.1.3 Oui | Inchangé | `services/analysis_service.py:117,421` |
| 12.1.4 Oui | **Oui → Non** : constat nouveau sur du code inchangé (Ask), pas une régression | `infra/docling_agent_reasoning.py:161,191-195` |
| 12.1.5 Oui | **Inchangé (Oui), amélioré** : upload copié par blocs (`7cfe762`) | `services/document_service.py:84-96` |
| 12.2.1 à 12.2.5, 12.3.1, 12.3.3 Oui | Inchangés | — |
| 12.3.2 Non | **Inchangé (Non)**, partie workspace supprimée | `pages/AnalysisDetailPage.vue:121-151` |
| [MIN] 12.3.2 | **Modifié** (double chargement du workspace supprimé ; `contentHtml` inutilisé relevé) | ci-dessus |
| [MIN] `followActive` | Inchangé | `features/analysis/store.ts:177-189` |
| [MIN] Suppression / fusion Docling | Inchangé | `infra/docling_editor.py:142-166,227-254` |
| [INFO] `show_sources` : 2 requêtes par citation | **Résolu** (#428) | `services/source_service.py:103-109` |
| [INFO] Sérialisation finale de l'éditeur | Inchangé | `api/analysis_edits.py:59-75` |
| [INFO] Reliquat CPU sur la loop | Inchangé, **chiffré** (Serve 192 ms, import 66 ms / 10 Mo, mesurés) | ci-dessus |
| [INFO] Projections parallèles, pool, GIL | Inchangé, **étendu** à Ask et aux imports | ci-dessus |
| [INFO] Middlewares | **Mis à jour** : garde `Host` actif par défaut (#380), 0,97 µs mesuré | `main.py:118-122` |
| [INFO] pdfium, `index.html`, logo, mono-slot, previews, PDF.js, réactivité profonde, SQLite, lignes lourdes, `nest_by_heading`, union | Inchangés | — |
| — | **Nouveau [CRIT]** 12.1.4 : Ask valide le document sur la loop | `infra/docling_agent_reasoning.py:161` |
| — | Nouveaux [INFO] : mémoire des caches, pagination, minuteur de recherche ; versions, pools, push (code déprécié) | ci-dessus |

Score : **95 → 81** (20/21 → 17/21). CRIT 0 → 1. MAJ 0 → 0. MIN 3 → 3. INFO 16 → 21
(−1 `show_sources` résolu, +6 nouveaux). Le recul vient d'un constat nouveau sur du code qui
n'a pas bougé, pas de #428, #380 ou #381.

---

## Effets de #428, #380, #381 et des commits depuis `a744f48`

### Requêtes SQL par requête HTTP (estimé à la lecture, seules les lignes qui changent)

| Route | Référence (`a744f48`) | `dafaa9f` | Commentaire |
|---|---|---|---|
| MCP `show_sources`, 50 citations d'une épingle | ~105 | 6-8 | 2-3 parses courantes, 2-3 premier chargement (dont `parse_json` sur un défaut de cache), 2 pour `get_outline` |
| `POST /analysis-edits` | 8-13 + 1 transaction de 4 instructions | 8-13 + 1 transaction de 5 instructions | `UPDATE` de `engine_version` |
| `GET .../chunks/pushes` (déprécié) | 2 + 1 par store distinct | idem | #381 : dataclasses, même accès |

### Event loop, threads et verrous

- **#428** : rien de nouveau sur la loop ; `load_once` mémorise aussi les échecs, sans requête
  de plus. `merge_batches` passe par un `isinstance` sur un `Protocol` `runtime_checkable`, une
  fois par analyse (µs). Les paramètres (`infra/settings.py`) et la clé Fernet sont lus une
  fois.
- **#380** : 0,97 µs par requête `/api` (mesuré), zéro avec `API_ALLOWED_HOSTS=*`.
- **#381** : déplacement des formats JSON de chunks dans `domain/chunk_serialization.py`,
  à complexité égale ; une copie dataclass → modèle Pydantic par entrée dans les routes de
  push et de diff.
- **Depuis `a744f48`** : upload entièrement en thread et par blocs ; refactorings de longueur
  de fonction relus sur les chemins chauds (projecteur, éditeur, chunker, `outline_builder`,
  `parse_index`, `source_map`, `element_reader`) : extractions seulement, même complexité ;
  un cache d'éditeur projeté par une autre `ENGINE_VERSION` est ignoré et le flux rejoué
  jusqu'à la prochaine sauvegarde (`services/analysis_edit_service.py:86-95`), sans effet tant
  que la version ne change pas.

### Ce qu'une mesure seule peut trancher

Le temps de validation Ask sur un vrai document de 300 pages riche en tableaux et images ; le
débit réel de la loop pendant une question Ask concurrente à une navigation PDF.js ; la mémoire
retenue par l'index MCP sur des documents réels ; les points déjà listés par la référence
(suppression Docling sur document plat, sérialisation de 13,8 Mo, connexions aiosqlite).

---

## Points positifs

- #428 : `show_sources` charge chaque parse une seule fois, échecs compris, avec un test qui le
  fixe ; ~105 → 6-8 requêtes pour une carte de 50 citations.
- L'upload ne tient plus le PDF en mémoire (deux copies auparavant) et ne laisse aucun fichier
  orphelin en cas d'échec.
- Le garde `Host` (#380) est en ASGI pur, le plus externe, à ~1 µs par requête, et ne s'installe
  pas quand il est désactivé.
- #381 et les refactorings de structure n'ajoutent aucun coût mesurable.
- Toutes les opérations lourdes du chemin par défaut (conversion, import, chunking, éditeur,
  rendus, index MCP) restent hors de la loop.

---

## Verdict partiel : NO-GO

Score **81/100**, 0 MAJ, 3 MIN, mais **1 CRIT** (12.1.4) : Ask valide le document Docling complet
sur l'event loop à chaque question, 1,2 s mesuré à 300 pages. Le chemin est opt-in et absent de
l'image par défaut, et le défaut existait déjà à `a744f48` ; la correction tient en une ligne
(`asyncio.to_thread`) plus un test (effort XS) et rendrait l'audit GO à 95. Lecture hors code
déprécié : 81, identique. #428 tient sa promesse sur 12.1.1. À traiter ensuite : 12.3.2 (M),
`followActive` (S), WAL + `busy_timeout` (S), compte des versions en SQL (S, code déprécié).
