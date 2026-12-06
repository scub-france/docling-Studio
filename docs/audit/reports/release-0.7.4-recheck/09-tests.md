# Rapport d'audit : Tests

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-final/09-tests.md` (93/100, `a744f48`), complété par le contrôle de non-régression `docs/audit/reports/release-0.7.4-plan90/non-regression-01-05-06-09.md` (93, `8dc0623`, 1773 tests backend passés).
**Nature** : audit complet des 14 items sur l'arbre actuel (checkout local `34c3097`, arbre identique à `dafaa9f` : `git rev-parse dafaa9f^{tree} HEAD^{tree}` donne le même `58aded4`).

**Mise à jour après rédaction** (coordinateur, vérifiée dans les logs des jobs) : le push du merge de #428 sur `release/0.7.4` (`1f13b69`, arbre identique) a lancé le run CI 47694890389, vert à 20:05:31Z. `backend-docling` : **65 passed**. `e2e-ui` `@critical` : **6 tests, 0 échec**. Cela règle l'INFO 1 et le point 3 du MAJ 9.1.3 pour les scénarios `@critical`. Le verdict de 9.1.3 ne change pas : les 9 features `@regression` n'ont toujours tourné dans aucun workflow.

**Exécution des suites** (par l'auditeur, une fois, machine au calme, aucune installation) :

- Backend : `cd document-parser && .venv/bin/python -m pytest -q -p no:cacheprovider -rs` (Python 3.13.18, groupe `dev` seul) : **1757 passed, 19 skipped, 0 failed** en 40,5 s, code de sortie 0. Aucun avertissement pytest.
- Frontend : `cd frontend && npx vitest run` (vitest 4.1.12) : **530 passed en 70 fichiers**, 0 failed, 7,9 s. Une trace `Not implemented: HTMLCanvasElement.prototype.getContext` sur stderr (axe-core dans jsdom), sans échec (INFO 7).
- Couverture : non mesurée. Aucun outil n'est installé ni déclaré (`pytest-cov` absent de `.venv` et de `pyproject.toml`, aucun `@vitest/coverage-*` dans `node_modules` ni `package.json`). La fiche ne demande pas de pourcentage : les items 9.2 portent sur l'existence de tests, vérifiée par lecture.
- Karate API et UI : non exécutables ici (pas de Docker). État établi par les workflows et les runs GitHub (`gh api`, REST).

**Runs CI consultés** (`scub-france/docling-studio`) :

| Run | Commit | Déclencheur | Résultat |
|-----|--------|-------------|----------|
| CI `47694213287` | `dafaa9f` (arbre audité) | PR #428 vers `release/0.7.4`, 2026-12-06 | Backend **1757 passed / 19 skipped** (identique au local) ; Frontend **530 passed / 70 fichiers**, lint, type-check et build verts ; E2E API **36 scénarios + 2 (health) passés** ; Backend (docling) **skipped** ; E2E UI **skipped** |
| CI `47303729895` | `3072da2` (base `release/0.7.4`) | push, 2026-12-04 | Backend 1726 / 19 ; Backend (docling) **64 passed** ; Frontend 517 ; E2E API 36 + 2 ; E2E UI `@critical` **6 scénarios / 6 passés** (`UIRunner#testCritical`) |
| Release Gate | aucun sur `release/0.7.4` | — | Derniers runs : `47157260248` (2026-12-03, `hotfix/site-url-case`, job « E2E UI tests (@critical) » vert). Aucun run depuis #382 : le périmètre `@critical,@regression` n'a jamais tourné |

**Méthode** (lecture seule) : `git archive` de `document-parser/tests` à `8dc0623`, `3072da2` et `HEAD` dans le scratchpad, puis script AST sans import du projet (fonctions de test et cas `parametrize` littéraux, par fichier) ; comptage des `it(` / `it.each` frontend aux trois commits ; rapport JUnit du run local (tests par fichier, skips) ; script qui associe chaque route FastAPI (`@router.*` + préfixe, plus `/api/health`) aux appels HTTP des tests ; script qui vérifie chaque sélecteur `data-e2e` des specs Karate UI contre `frontend/src` (préfixes dynamiques compris) ; `git log` / `git show` de chaque commit qui touche un fichier de test.

---

## Score de compliance

| Metrique | Valeur |
|----------|--------|
| Items conformes | 13 / 14 |
| Score | 93 / 100 |
| Ecarts CRITICAL | 0 |
| Ecarts MAJOR | 1 |
| Ecarts MINOR | 0 |
| Ecarts INFO | 10 |

Calcul : poids conformes 25 / poids total 27 = 92,6 -> **93**. Seul item non conforme : 9.1.3 (poids 2).

**Lecture alternative, hors code déprécié** : 93 également. Le seul écart (9.1.3) ne tient pas au code déprécié : il porte sur toute la suite UI, dont deux scénarios `@critical` de chunking seulement.

### Détail par item

| # | Poids | Conforme | Justification |
|---|-------|----------|---------------|
| 9.1.1 | 3 | Oui | 1757 passed / 0 failed / 19 skipped, en local et en CI sur `dafaa9f`. Les 19 skips sont tous justifiés par l'environnement : 15 Neo4j (aucun serveur sur `bolt://localhost:7687`, `tests/neo4j/conftest.py:36`) et 4 entrées Docling (groupe `local` non installé) qui cachent **65 tests** : `test_batch_merge.py:17` (6), `test_pipeline_options.py:14` (33), `test_robustness.py:157` (25), `test_serve_converter.py:755` (1). Ces 65 tests n'ont tourné nulle part sur cet arbre (INFO 1). |
| 9.1.2 | 3 | Oui | 530/530 en 70 fichiers, en local et en CI (`npm run test:run`, eslint, `vue-tsc`, `vite build` verts sur `dafaa9f`). Baisse de 589 à 530 entièrement expliquée (section « Écart des compteurs »). |
| 9.1.3 | 2 | **Non** | Aucune spec UI n'a tourné sur cet arbre : `e2e-ui` de `ci.yml` ne tourne que sur push (`ci.yml:215`), il est « skipped » sur la PR #428. Les `@critical` ont passé (6/6) sur `3072da2`, avant 16 commits dont un refactoring de 30 fichiers frontend (`dd75d80`). Les 9 features `@regression` n'ont tourné dans aucun workflow ; le périmètre du gate (#382) n'a jamais été exécuté. Voir MAJ. |
| 9.2.1 | 2 | Oui | Les 57 routes HTTP (56 routes `@router` de `api/*.py` + `GET /api/health`, `main.py:150`) ont chacune au moins un appel dans les tests (script : 57/57). Aucune route ajoutée ni retirée depuis la référence. |
| 9.2.2 | 2 | Oui | 400 (33 assertions, dont `Content-Length` malformé, `test_body_limit.py:59`), 404 (37), 413 (`test_body_limit.py:45`, `:59`, `test_api_endpoints.py:327`), 429 (`test_rate_limiter.py:70`, `:88`), 421 et corps JSON exact (`test_api_host_guard.py:62`, `:85`, `:121`, `:231`), 409 (9). |
| 9.2.3 | 2 | Oui | Logique d'orchestration nouvelle testée : convertisseur sans fusion converti en un appel (`test_analysis_service.py:489`) ; `show_sources` charge chaque parse une fois, échec mémorisé (`test_source_service.py:365`, `:370`) ; garde de démarrage `STORE_SECRET_KEY` (`test_boot_checks.py:47`, `:54`) ; résultats de push et diff en dataclasses comparés en entier (`test_document_chunks_api.py`, `test_chunk_service.py`). Les régressions R3, R4, R6 du contrôle plan 90 sont couvertes (`test_analysis_editing.py:1073`, `:1099` ; `test_document_analysis_repo.py:154` ; `test_neo4j_statements.py:470`). |
| 9.2.4 | 1 | Oui | Nouveau module de domaine `domain/chunk_serialization.py` : 7 tests qui figent les clés stockées et relisent un chunk de version au format 0.7.3 (`test_chunk_serialization.py:63-104`). |
| 9.2.5 | 2 | Oui | 14 stores sur 15 et les 3 composables ont un fichier de test voisin. Nouveaux : table de couleurs des nœuds (`graphColors.test.ts`, 6 tests), `downloadExport` (`document/api.test.ts:127-167`), `fetchHealth` (`feature-flags/api.test.ts:10`), `analysisIdQuery` (`shared/api/query.test.ts`). Seul `features/settings/store.ts` (thème et langue, 49 lignes) n'a pas de test, comme à la référence (INFO 9). |
| 9.3.1 | 3 | Oui | 0 `.only`, `fdescribe`, `fit(`, `xit(`, `xdescribe`, `.skip(`, `.todo(` dans `frontend/src` et `e2e/`. |
| 9.3.2 | 1 | Oui | Chaque skip a une `reason` : docling (`test_batch_merge.py:17`, `test_pipeline_options.py:14`, `test_robustness.py:157`, `test_serve_converter.py:755-757`), poppler (`test_page_raster_real.py:19-22`, `test_document_service.py:173`, `test_api_endpoints.py:275-278`), Neo4j (`tests/neo4j/conftest.py:17`, `:36`). Les `@ignore` Karate marquent des features appelées (`common/helpers/*`) et un fragment de démo (`demo/ask-demo.feature:246`). |
| 9.3.3 | 2 | Oui | Les tests ajoutés depuis `3072da2` n'utilisent ni horloge, ni réseau, ni `sleep` (grep des lignes ajoutées). Base SQLite par test (`test_boot_checks.py:17-21`). Réserve : `conftest.py:8` ne pose `API_ALLOWED_HOSTS` que s'il est absent du shell (INFO 2). |
| 9.3.4 | 2 | Oui | Contrôle `Host` testé sur `main.app` réel (`test_api_host_guard.py:221-238`) ; sonde et comptage des mots de passe scellés sur SQLite réel (`test_boot_checks.py`) ; `show_sources` sur le vrai `ParseLoader` instrumenté (`test_source_service.py:348-363`). Les mocks restent cantonnés aux tests de routes et au convertisseur. |
| 9.3.5 | 1 | Oui | Les deux `is not None` ajoutés sont suivis d'assertions précises (`test_analysis_service.py:511-513`, `test_store_repo.py:72-73`). Un `pytest.raises(Exception)` large, commenté (INFO 6). |
| 9.3.6 | 1 | Oui | Noms descriptifs (`test_a_converter_that_cannot_merge_converts_in_one_call`, `test_a_failed_load_is_remembered`, `test_the_space_keeps_an_explicit_list`). Deux noms promettent plus ou autre chose que le test (INFO 6 et 10). |

---

## Écart des compteurs avec la référence

### Backend : 1773 passés (plan 90) contre 1757 ici

Les deux chiffres ne se comparent pas directement : la référence avait le groupe `docling` installé (15 skips, tous Neo4j), cet environnement non. Un `importorskip` au niveau d'un module compte pour **un** skip, quel que soit le nombre de tests du module.

| Commit | Tests collectés (avec docling) | Passés | Ignorés | Source |
|--------|-------------------------------:|-------:|--------:|--------|
| `8dc0623` (plan 90) | 1788 | 1773 | 15 | mainteneur ; AST 1731 cas + 57 cas de `parametrize` non littéraux = 1788 |
| `3072da2` (base) | 1805 | 1726 + 64 = 1790 | 15 | CI `47303729895` (backend + backend-docling) |
| `dafaa9f` (audité) | 1837 | 1757 ici, **1822 attendus** avec docling | 15 | 1757 + 65 tests Docling ; AST 1780 + 57 = 1837 |

Écart : **+49 tests** depuis le plan 90 ; ici, 1773 + 49 - 65 (Docling non installé) = **1757**, exactement le chiffre observé. Les 5 fichiers à `parametrize` non littéral (`test_architecture.py`, `test_lifecycle.py`, `test_mcp_surface.py`, `test_models.py`, `test_schemas.py`) n'ont pas changé de paramètres sur la période, ce qui rend le calcul exact.

| Période | Δ | Commits (fichier de test : Δ fonctions) |
|---------|---|------------------------------------------|
| `8dc0623..3072da2` | +17 cas (+12 fonctions) | `7cfe762` copie de l'upload sur disque (`test_api_endpoints.py` +6 cas, `test_document_file_store.py` +1, `test_document_service.py` +3 avec `47ba94a`) ; `b6d0785` et `47ba94a` mots de passe des stores (`test_store_service.py` +6 cas, `test_opensearch_pool.py`) ; `dc15d13` évictions de pool sans appelant (-6) ; `8e1560b` corrections des contrôles (`test_analysis_editing.py` +1, `test_document_analysis_repo.py` +1, `test_neo4j_statements.py` +1) |
| `3072da2..dafaa9f` | **+32** | `6c8b3e1` #380 (`test_api_host_guard.py` +8) ; `7ab290c` #381 (`test_chunk_serialization.py` +7) ; `6d82afb` (`test_boot_checks.py` +6) ; `245787a` et `4a7e363` (`test_settings.py` +5, `test_store_repo.py` +1, `test_mcp_apps.py` +1) ; `cb961e2` (`test_source_service.py` +2) ; `18f33c3` (`test_analysis_service.py` +1, `test_batch_merge.py` +1 Docling, `test_serve_converter.py` un test remplacé) |

Aucune fonction de test supprimée sur `3072da2..dafaa9f` hors remplacement : `test_api_host_guard.py` perd 3 tests de l'ancien défaut « hors service » (remplacés par `TestOnOff` et `TestSetting`, `:146`, `:194`), `test_serve_converter.py` perd `test_merge_batches_merges_without_a_document`, qui visait une méthode supprimée par `18f33c3` (remplacé par `test_is_not_a_page_batch_merger`).

### Frontend : 589 (plan 90) contre 530 ici

| Période | Δ | Détail |
|---------|---|--------|
| `8dc0623..3072da2` | **-72** (71 -> 67 fichiers) | `3ba8cf9` supprime `features/store` sans écran depuis 0.7.0 (`store/api.test.ts` -8, `connectionForm.logic.test.ts` -22 dont deux `it.each`) ; `520aaf6` supprime `features/chunks` que rien n'importe (`chunks/api.test.ts` -17, `chunks/store.test.ts` -15, `document/api.test.ts` -1) ; `513e8f9` retire 4 fonctions sans appelant (`analysis/api.test.ts` -1, `legendFilters.test.ts` -4, `document/store.test.ts` -4). Vérifié : `fetchAnalyses`, `partitionByHiddenChips`, `rechunkDocument`, `pushToStore` n'existent plus dans `frontend/src` |
| `3072da2..dafaa9f` | **+13** (67 -> 70 fichiers) | `60f79e1` `graphColors.test.ts` +6 ; `569c906` `document/api.test.ts` +3, `feature-flags/api.test.ts` +1 ; `dd75d80` `shared/api/query.test.ts` +3 |

589 - 72 + 13 = **530**, le chiffre de vitest (517 en CI sur `3072da2`, 530 sur `dafaa9f`). Aucun test frontend supprimé dans le lot audité : les autres fichiers modifiés (`analysis/store.test.ts`, `pipelineOptions.test.ts`, `chunking/api.test.ts`, `ingestion/*.test.ts`) renomment `jobId` en `analysisId` à nombre de tests égal.

---

## Écarts constatés

### [MAJ] Karate UI : rien n'a tourné sur l'arbre audité, et le périmètre `@regression` du gate n'a jamais été exécuté

- **Localisation** :
  - `.github/workflows/ci.yml:210-215` (job `e2e-ui`, push seulement), `:277-284` (`UIRunner#testCritical`, `--tags @critical`)
  - `.github/workflows/release-gate.yml:3-6` (pull requests vers `main` seulement), `:647-648`, `:715-724` (`UIRunner#testAll`, `--tags @critical,@regression`, #382)
  - `e2e/ui/src/test/java/UIRunner.java:6-9` (`testAll` : `documents`, `analyses`, `navigation`, `workflows`)
  - les 9 features `@regression` : `analyses/analysis-detail.feature`, `analysis-parse-hide-boxes.feature`, `analysis-parse-show-all.feature` ; `documents/doc-legacy-mode-links.feature`, `doc-new-analysis-opens-analysis.feature`, `doc-parse-properties.feature`, `doc-viewer.feature`, `docs-batch-analysis.feature` ; `navigation/mcp-config.feature`
- **Constat** :
  1. **Fait (#382, `34c3097`)** : le job `e2e-ui` du Release Gate lance `UIRunner#testAll` avec `--tags @critical,@regression`. Le scénario PDF.js (`doc-viewer.feature`, `@regression`) et les 8 autres features `@regression` entrent dans un workflow bloquant ; `testAll` couvre aussi `navigation/`, que `testCritical` ignorait (`mcp-config.feature`). C'est la remédiation (a) du MAJ de référence, sur le papier.
  2. **Preuve CI sur la base** : sur `3072da2` (push, 2026-12-04), les 6 scénarios `@critical` ont passé : `analyses/analysis-editor.feature`, `analysis.feature`, `batch-progress.feature`, `rechunk.feature` (code déprécié, retiré en 0.8.0), `documents/delete.feature`, `doc-tab-chunk-mode.feature` (code déprécié, retiré en 0.8.0).
  3. **Reste** : sur `dafaa9f`, `e2e-ui` est « skipped » (PR vers une branche `release/**`, `ci.yml:215`). Entre `3072da2` et `dafaa9f`, 16 commits touchent le frontend (`dd75d80` : 30 fichiers, `StudioPage.vue` -308 lignes, `PipelineOptionToggle.vue` nouveau ; `569c906` : export et santé via `api.ts`). Aucune spec UI n'a tourné dessus. Les 9 features `@regression` n'ont tourné dans aucun workflow, ni avant ni après #382 : aucun run du Release Gate n'existe depuis `34c3097` (dernier : 2026-12-03, autre branche, `@critical` seul). Le commit #382 le dit lui-même : le premier run dira si elles passent avec `STUDIO_MODE_ENABLED=true`.
  4. **Vérifié statiquement** : les 132 sélecteurs `data-e2e` des specs UI existent dans `frontend/src` (préfixes dynamiques `nav-`, `preview-page-`, `settings-group-`, `analysis-editor-*-` compris). L'extraction des 8 interrupteurs en `PipelineOptionToggle` garde le même DOM et les mêmes `data-e2e` (`PipelineOptionToggle.vue:3-5` contre `git show 3072da2:frontend/src/pages/StudioPage.vue:302-304`) que vise `analyses/pipeline-options.feature:22-25`. Cela ne prouve pas que les scénarios passent.
- **Regle violee** : 9.1.3 (les tests e2e Karate UI passent).
- **Remediation** : (a) après le merge de #428, laisser tourner le CI de push sur `release/0.7.4` (`e2e-ui` `@critical` et `backend-docling`) ; (b) ouvrir tôt la PR `release/0.7.4` -> `main` pour obtenir un run du Release Gate avec `@critical,@regression` avant le tag (le gate n'a pas de `workflow_dispatch`), ou lancer `mvn test -f e2e/ui/pom.xml -Dtest='UIRunner#testAll' -DbaseUrl=http://localhost:3000 -Dkarate.options="--tags @critical,@regression"` sur la stack (`e2e/ui/README.md:106-110`) ; (c) corriger ou retirer ce qui échoue parmi les 9 features au premier run. Effort S.

### [INFO] 1. 65 tests Docling n'ont tourné nulle part sur l'arbre audité

- **Localisation** : `document-parser/tests/test_batch_merge.py:17`, `:117` ; `test_pipeline_options.py:14` ; `test_robustness.py:157` ; `test_serve_converter.py:755` ; `.github/workflows/ci.yml:62-64`.
- **Constat** : ici, le groupe `local` n'est pas installé ; en CI, `backend-docling` ne tourne que sur push ou PR vers `main` (`ci.yml:64`), donc « skipped » sur la PR #428. Il a passé 64/64 sur `3072da2`. Le 65e, `test_the_local_converter_is_a_page_batch_merger` (`test_batch_merge.py:117`, ajouté par `18f33c3`), est la seule garde qui prouve que `LocalConverter` reste découpé en lots depuis que le découpage dépend d'un `isinstance(converter, PageBatchMerger)` (`services/analysis_service.py:463`). Il n'a jamais tourné. Vérifié par lecture : `PageBatchMerger` est `@runtime_checkable` (`domain/ports.py:81-82`) et `LocalConverter.merge_batches` existe (`infra/local_converter.py:203`).
- **Remediation** : vérifier le job `backend-docling` du push qui suivra le merge de #428 (65 passés attendus).

### [INFO] 2. Contrôle `Host` : l'application réelle est testée ; la branche « hors service » et l'environnement du shell ne le sont pas

- **Localisation** : `document-parser/tests/test_api_host_guard.py:221-238` ; `document-parser/main.py:120-122` ; `document-parser/conftest.py:8`.
- **Constat** : `TestTheAppMountsTheCheck` construit `main.app` et vérifie 421 pour un hôte étranger et 200 pour `localhost:8000` et `testserver`. Cela ferme l'INFO de la référence « `main.py:120` non testé au niveau de l'application » pour la branche active. La branche `*` (middleware non monté) n'est testée qu'à travers `is_host_check_on` (`:150-152`). Par ailleurs, `conftest.py:8` utilise `os.environ.setdefault` : lancé depuis un shell où `API_ALLOWED_HOSTS=*` est exporté, `test_a_foreign_host_is_refused` échoue. Pas de dépendance en CI (variable non posée).
- **Remediation** (optionnelle) : forcer la valeur dans `conftest.py` (`os.environ["API_ALLOWED_HOSTS"] = "testserver"`) ; un test qui construit l'application avec `*` et attend 200 pour un hôte étranger.

### [INFO] 3. `e2e/CONVENTIONS.md` contredit #382

- **Localisation** : `e2e/CONVENTIONS.md:167`, `:170`.
- **Constat** : `:167` dit « UI: no CI job » pour `@regression` ; `:170` dit que `release-gate.yml` passe par `UIRunner#testCritical`. Depuis `34c3097`, le gate lance `UIRunner#testAll` avec `@critical,@regression` (`release-gate.yml:721-724`). `e2e/ui/README.md:102` et `docs/maintainers.md:65` ont été mis à jour, pas ce fichier. Relevé aussi par l'audit 11.
- **Remediation** : `:167` « UI: `release-gate.yml` on pull requests to `main`, through `UIRunner#testAll` » ; `:170` « … and `release-gate.yml` on pull requests to `main` through `UIRunner#testAll` with `@regression` ».

### [INFO] 4. Les tests du CLI et des scripts Colab ne tournent dans aucun workflow

- **Localisation** : `cli/tests/test_cli.py` (9 tests), `scripts/tests/test_docling_cloud.py` (7 tests) ; `.github/workflows/*.yml` (aucune mention de `cli/` ni `scripts/tests`).
- **Constat** : le CLI `docling-studio` est une nouveauté de 0.7.4 (`CHANGELOG.md:14`, #390). Ses tests ne sont lancés par aucun job, et je ne les ai pas lancés (hors cible de la fiche, dépendances propres non installées). Hors barème : la fiche cible `document-parser/tests`, `frontend/src` et `e2e/`.
- **Remediation** : un job `cli` dans `ci.yml` (`uv run --directory cli pytest`), ou noter dans `cli/README.md` qu'ils se lancent à la main.

### [INFO] 5. Pas d'outil de couverture

- **Constat** : ni `pytest-cov` ni `@vitest/coverage-*` ne sont déclarés ou installés. Les items 9.2 sont jugés par lecture (routes, services, domaine, stores) ; aucun pourcentage n'est disponible pour suivre une régression de couverture d'une release à l'autre.

### [INFO] 6. Assertions et noms : trois réserves mineures

- `test_boot_checks.py:34` : `pytest.raises(Exception)` (commentaire : aiosqlite lève `sqlite3.OperationalError`). `pytest.raises(sqlite3.OperationalError)` serait plus précis.
- `frontend/src/shared/api/query.test.ts:5` : « is empty without an analysis so the backend uses the latest one ». Le backend lit l'analyse **active** (`query.ts:2-3`, `CHANGELOG.md:22`), pas la plus récente.
- Après le renommage 2.3.1, 41 occurrences de `job_id` restent dans 8 fichiers de test (variables locales et identifiants `"job-1"`, par exemple `test_analysis_service.py:50-53`, `:510`). Sans effet sur les tests ; relève des audits 02 et 03.

### [INFO] 7. Trace jsdom sur stderr pendant vitest

- **Constat** : axe-core appelle `HTMLCanvasElement.prototype.getContext`, que jsdom n'implémente pas. Trace visible en local et dans les deux runs CI consultés ; aucun test n'échoue. Bruit qui peut masquer une vraie erreur dans les logs.

### [INFO] 8. Le scénario PDF.js n'a toujours jamais été exécuté (référence INFO 7, réduit)

- **Localisation** : `e2e/ui/src/test/resources/documents/doc-viewer.feature:1`, `:46`.
- **Constat** : il entre dans le périmètre du gate (#382) mais n'a pas encore tourné. La mesure de pixels sombres reste une bonne preuve si `medium.pdf` porte du texte noir.

### [INFO] 9. `features/settings/store.ts` sans test unitaire (antérieur)

- **Localisation** : `frontend/src/features/settings/store.ts` (thème, langue, `localStorage`).
- **Constat** : seul store sans fichier de test ; non modifié depuis `0c4d701`. Le changement de langue est couvert en e2e par `navigation/i18n.feature` (`@ui`, hors CI). Store non critique : 9.2.5 reste conforme.

### [INFO] 10. Inchangés depuis la référence

- `test_delete_elements_of_a_long_document_stays_linear` garde le résultat, pas la complexité (`test_analysis_editing.py:261`).
- Cas limites de `ChunkService` (chunk déjà supprimé, mise à jour des seuls titres) sans test de service (code déprécié, retiré en 0.8.0).
- Trous PDF.js (`usePdfDocument.test.ts:60-81`) ; `LocalChunker` sans test pytest (`test_chunking.py:486-490`) ; `editor-provenance.pdf` et `editor-readonly.pdf` sans scénario ; pas d'e2e API pour l'éditeur ; Neo4j hors CI (code déprécié, retiré en 0.8.0) ; `test_create_passes_pipeline_options_to_run` promet plus qu'il ne vérifie (`test_pipeline_options.py:368`).

---

## Delta vs référence

Score : **93 -> 93** (=). Items conformes 13/14 -> 13/14. CRIT 0 -> 0, MAJ 1 -> 1, MIN 0 -> 0, INFO 10 -> 10. Verdict GO -> GO.

| # | Référence (`a744f48`, puis plan 90 `8dc0623`) | Ici (`dafaa9f`) | Évolution |
|---|----------------------------------------------|-----------------|-----------|
| 9.1.1 | Oui (1773/15, mainteneur) | Oui (1757/19, auditeur et CI) | **Inchangé**, mieux prouvé : exécuté ici et en CI sur l'arbre audité. +49 tests (voir plus haut) ; 65 tests Docling non exécutés (INFO 1) |
| 9.1.2 | Oui (604, puis 589) | Oui (530) | **Inchangé** ; -72 avec le code mort retiré, +13 avec #428 |
| 9.1.3 | Non | Non | **Inchangé, réduit** : `@regression` (dont PDF.js) ajouté au gate (#382) ; `@critical` 6/6 en CI sur la base ; specs obsolètes corrigées avant le plan 90. Reste : rien d'exécuté sur l'arbre audité, `@regression` jamais exécuté |
| 9.2.1 | Oui | Oui | Inchangé (57/57 routes) |
| 9.2.2 | Oui | Oui | Inchangé ; 421 sur l'application réelle ajouté |
| 9.2.3 | Oui (R4 en perte INFO) | Oui | **Amélioré** : R3, R4, R6 du plan 90 couverts par `8e1560b` |
| 9.2.4 | Oui | Oui | Inchangé ; `chunk_serialization` testé |
| 9.2.5 | Oui | Oui | Inchangé ; 4 nouveaux fichiers de test |
| 9.3.1 | Oui | Oui | Inchangé |
| 9.3.2 | Oui | Oui | Inchangé |
| 9.3.3 | Oui | Oui | Inchangé (réserve `conftest.py:8`, INFO 2) |
| 9.3.4 | Oui | Oui | Inchangé |
| 9.3.5 | Oui | Oui | Inchangé |
| 9.3.6 | Oui | Oui | Inchangé |

INFO de la référence :

| INFO (final + plan 90) | Statut |
|------------------------|--------|
| 1. Test à 3 000 éléments | Inchangé (INFO 10) |
| 2. Joker `*` du contrôle `Host` | Réduit : `*` testé comme réglage, l'application réelle testée sur la branche active (INFO 2) |
| 3. Cas limites des chunks | Inchangé (INFO 10, code déprécié) |
| 4. Commentaire du « promoter » | **Résolu** (`8e1560b` ; `rg promot services/analysis_service.py` : 0) |
| 5. `HistoryDrawer.vue` mort | **Résolu** au plan 90 |
| 6. `backend-docling` jamais exécuté | **Résolu sur la base** (64/64 sur `3072da2`) ; pas sur l'arbre audité (INFO 1) |
| 7. Pixels PDF.js jamais exécutés | Réduit : dans le périmètre du gate (INFO 8) |
| 8. Trous PDF.js, skips poppler | Inchangé (poppler présent ici : aucun skip poppler) |
| 9. Aucun run CI sur l'arbre contrôlé | **Résolu** : CI complète sur `dafaa9f` hors UI et Docling |
| 10. Divers | Inchangés (INFO 10) |
| Plan 90 R2 `replace_cache` sans appelant | **Résolu** (supprimé, `8e1560b`) |
| Plan 90 R3 cache jamais rafraîchi | **Résolu** et testé (`test_analysis_editing.py:1099`) |
| Plan 90 R4 sélection NULL après rechunk | **Résolu** (`test_document_analysis_repo.py:154`) |
| Plan 90 R6 adaptateur `Neo4jGraphWriter` | **Résolu** (`test_neo4j_statements.py:470`) |
| Plan 90 : `main.py:120` non testé | Réduit (INFO 2) |

Nouveaux : INFO 3 (`CONVENTIONS.md`), 4 (CLI et scripts hors CI), 5 (couverture), 6 (assertions et noms), 7 (trace jsdom), 9 (store `settings`).

---

## Points positifs

- **Les suites tournent ici et en CI avec les mêmes chiffres** : 1757/19 et 530/70 sur `dafaa9f`, local et GitHub identiques ; E2E API 36 scénarios verts avec le contrôle `Host` actif par défaut, ce qui prouve que la stack Compose et nginx envoient un `Host` accepté.
- **L'écart de compteurs s'explique au test près** : 1773 + 49 - 65 = 1757 ; 589 - 72 + 13 = 530, chaque delta rattaché à un commit.
- **Chaque correction de #428 arrive avec son test** : convertisseur sans fusion, chargement unique des parses (échec compris), sonde de base et garde de clé, valeurs par défaut des réglages (`test_an_empty_environment_gives_the_dataclass_defaults`, `test_settings.py:312`), clés des formats JSON stockés.
- **Le changement cassant #380 est testé de bout en bout** : défaut loopback, `*`, chaîne vide, Space Hugging Face, et application réelle.
- **Aucun test retiré sur du code vivant** dans le lot audité ; les tests supprimés avant visaient du code supprimé (vérifié par `rg`).
- **Les trois régressions de test du plan 90 (R3, R4, R6) sont fermées.**

---

## Points non vérifiés

- Karate UI et API sur la stack : non exécutables ici (pas de Docker). L'état vient des runs GitHub cités.
- Les 65 tests Docling et les 15 tests Neo4j : non exécutés ici (groupe `local` absent, pas de serveur Neo4j).
- Les tests du CLI et des scripts (16 tests) : non lancés.
- Couverture en pourcentage : pas d'outil.

---

## Verdict partiel : GO

Score **93/100**, 0 CRITICAL, 1 MAJOR (9.1.3), 0 MINOR, 10 INFO. Le MAJ ne bloque pas seul (seuil : plus de 3 MAJ). Avant le tag : vérifier `backend-docling` (65 passés) et `e2e-ui` `@critical` sur le push qui suivra le merge de #428 ; obtenir un run du Release Gate avec `@critical,@regression` et traiter ce qui échoue ; corriger `e2e/CONVENTIONS.md:167`, `:170`.
