# Synthèse d'audit — Release 0.7.4, recontrôle complet après #428

**Date** : 2026-12-06
**Branche** : `release/0.7.4` @ `1f13b69`, merge de #428. Son arbre est identique à `dafaa9f`, la tête de `fix/427-audit-majors` après #432.
**Auditeur** : claude-code (12 audits menés en parallèle, puis consolidés et vérifiés par sondage)
**Objet** : audit complet des 12 fiches de `docs/audit/master.md` sur la branche de release, après :
- le lot B (#428, issue #427), qui corrige 8 MAJ d'une ré-audit « freeze » jamais commitée ;
- les tiers 1 et 2 du plan qualité (#372), soit #380, #378, #381 et #382, arrivés par #432.

**Référence** : les derniers rapports commités, résumés dans [`release-0.7.4-plan90/summary.md`](../release-0.7.4-plan90/summary.md) (≈ 93, chaque audit à sa dernière note). La ré-audit « freeze » (19 MAJ) citée par #427 n'a jamais été commitée : elle n'est pas disponible, et ce rapport la remplace.

**Suites et CI**, vérifiées dans les logs des jobs GitHub :
- **Run de push 47694890389 sur `1f13b69`, vert.** Tests frontend et build, backend 1757 passés et 19 ignorés, backend Docling 65 passés, E2E API Karate, E2E UI `@critical` 6/6.
- **Run de PR 47694213287 sur `dafaa9f`, vert.**
- **En local :**
  - backend : pytest 1757 passés et 19 ignorés, `ruff` propre ;
  - frontend : eslint, prettier et `vue-tsc` propres, vitest 530 passés ;
  - `actionlint` : 0 erreur.

**Non exécuté** :
- le Release Gate : il ne tourne que sur une PR vers `main` et n'a aucun run pour 0.7.4 ;
- les 9 features Karate UI `@regression` ;
- Docker, Trivy et `pip-audit`.

**Code déprécié** (CHANGELOG `[Unreleased]` › Deprecated : ingestion, stores, graphe, chunking, retirés en 0.8.0) : il est livré en 0.7.4, donc audité et compté. Chaque rapport donne aussi un score qui l'exclut. Cette lecture est présentée à titre indicatif ; ce n'est pas le score officiel.

---

## Tableau de bord

| #  | Audit                  | Référence | Score | Hors code déprécié | CRIT | MAJ | MIN | INFO | Verdict |
|----|------------------------|-----------|-------|--------------------|------|-----|-----|------|---------|
| 01 | Hexagonal Architecture | 97        | **84** | 97                | 0    | 2   | 1   | 15   | GO |
| 02 | DDD                    | 89        | 89    | 89                 | 0    | 1   | 2   | 17   | GO |
| 03 | Clean Code             | 94        | **78** | 78                | 0    | 0   | 4   | 7    | GO CONDITIONNEL |
| 04 | KISS                   | 100       | 100   | 100                | 0    | 0   | 0   | 10   | GO |
| 05 | DRY                    | 100       | **83** | 83                | 0    | 1   | 0   | 23   | GO |
| 06 | SOLID                  | 100       | 100   | 100                | 0    | 0   | 0   | 25   | GO |
| 07 | Decoupling             | 94        | 94    | 100                | 0    | 1   | 0   | 15   | GO |
| 08 | Security               | 97        | 97    | 97                 | 0    | 0   | 6   | 7    | GO, si le Trivy du gate est vert |
| 09 | Tests                  | 93        | 93    | 93                 | 0    | 1   | 0   | 10   | GO |
| 10 | CI / Build             | 85        | **100** | 100              | 0    | 0   | 0   | 11   | GO |
| 11 | Documentation          | 72        | 72 (100 après le freeze) | 72 | 1 | 1   | 0   | 16   | NO-GO avant le freeze |
| 12 | Performance            | 95        | **81** | 81                | 1    | 0   | 3   | 21   | NO-GO (CRIT) |

**Score global** : **≈ 89 / 100** (89,25, moyenne simple des 12 scores, comme aux cycles précédents). La référence était à ≈ 93.
**Hors code déprécié** : ≈ 91 (90,8).
**Écarts CRITICAL** : 2. **Écarts MAJOR** : 7, dont 3 dans du code déprécié.

### Pourquoi la note baisse alors que le code s'améliore

Aucun item corrigé par #428, #380, #378 ou #381 ne régresse. Le recul vient de trois sources.

1. **Des constats nouveaux sur du code inchangé**, que les contrôles précédents n'avaient pas regardés. La référence de 01 ne contrôlait que le diff ; celles de 05 et de 12 n'avaient pas relevé ces cas.
   - 01 : invariants de `Store` dans le service et route d'ingestion qui orchestre deux services (code déprécié).
   - 05 : copie dans le presse-papiers et construction de `AnalysisResponse`, chacune répétée 3 fois.
   - 12 : CRIT 12.1.4. Ask valide le document Docling sur la boucle d'événements. Ce code n'a pas bougé depuis `a744f48`.
2. **Des régressions du lot B et de #381**, toutes de poids 1 ou 2 :
   - 03 : 10 fonctions nommées par leur résultat (dont 6 lecteurs de réglages et 2 lecteurs de #381), 4 fonctions passées à 31 lignes, et `_run_batched_conversion` à 5 paramètres ;
   - 05 : le spinner n'est factorisé qu'à moitié, puisque seul `@keyframes` est partagé ; le cœur JSON d'un chunk est écrit 3 fois dans `domain/chunk_serialization.py`.
3. **Le changement de règle de comptage de 05** : sa référence notait 5.1 conforme avec 14 MIN. Ici, l'item est non conforme. Le rapport 05 détaille ce changement de lecture.

10 monte à 100 : la CI est verte sur la tête de release, ce qui lève le CRIT de procédure 10.1.1.

---

## Écarts CRITICAL

1. **[11] 11.1.1, le CHANGELOG n'est pas figé.** Il est toujours en `## [Unreleased]` (`CHANGELOG.md:7`). Le commit de freeze n'est pas fait. C'est un écart de procédure attendu.
2. **[12] 12.1.4, Ask bloque la boucle d'événements.**
   - `POST /api/documents/{id}/reasoning` appelle `ReasoningService.run`, puis `DoclingAgentReasoningRunner.run`, puis `_parse_document`.
   - `_parse_document` fait `DoclingDocument.model_validate_json` du document entier, en synchrone, sur la boucle (`infra/docling_agent_reasoning.py:161`, `:191-195`). Seul l'agent passe en thread (`:198-202`).
   - Coût mesuré : 1,2 s sur un document synthétique de 300 pages.
   - Ask est éteint par défaut (`REASONING_ENABLED=false`, paquets absents de l'image par défaut), mais il s'active dans Settings. Ce code n'est pas déprécié.
   - Constat vérifié dans le code par le coordinateur. Correction XS : `asyncio.to_thread`.

## Écarts MAJOR

| Audit | Item | Écart | Déprécié |
|-------|------|-------|----------|
| 01 | 1.2.3 | Invariants de `Store` et règles du diff de push dans les services (`services/store_service.py:107-204`, `services/chunk_push_service.py:83-113`) | oui |
| 01 | 1.3.3 | La route d'ingestion enchaîne deux services et vérifie l'état de l'analyse (`api/ingestion.py:34-49`) ; `api/document_versions.py:30-36` décode `chunks_snapshot` | oui |
| 02 | 2.3.1 | Un concept, plusieurs noms : `AnalysisJob` et `_load_completed_job` pour une analyse, *current* contre *active*, `version_id` qui porte un id d'analyse (`services/parse_loader.py:50`). `job_id` / `jobId` a bien disparu du code de production (94 → 0 et 19 → 0) | non |
| 05 | 5.1 | Blocs répétés 3 fois ou plus : règles du spinner (13, dont 3 copies exactes de `.spinner-sm`), copie dans le presse-papiers ×3, construction de `AnalysisResponse` ×3, cœur JSON du chunk ×3 (`domain/chunk_serialization.py`, déprécié) | en partie |
| 07 | 7.4.2 | `dict` non typés dans les réponses : `StoreResponse.config` (`api/schemas.py:585`), `GraphNode` en `extra: "allow"` (`api/graph.py:28-33`) | oui |
| 09 | 9.1.3 | Karate UI : `@critical` passe 6/6 sur `1f13b69`, mais les 9 features `@regression` (#382) n'ont jamais tourné | non |
| 11 | 11.2.1 | `frontend/package.json` est encore en `0.7.3` | non |

---

## Ce qui est vérifié comme corrigé

**Lot B (#428)** :
- 1.4.2 : réglages lus via `settings` ;
- 2.3.1 : identifiant `analysis_id` partout ;
- 5.1 : 12 → 1 `@keyframes`, 8 interrupteurs → `PipelineOptionToggle`, `analysisId` partagé ;
- 5.3 : une table de couleurs, défauts de réglages écrits une fois ;
- 6.4.2 : `PageBatchMerger` est un port optionnel ;
- 7.1.3 : appels HTTP du front par `api.ts`, sauf `graphApi.ts`, déprécié ;
- 7.3.3 : SQL dans `persistence/` ;
- 12.1.1 : `show_sources` passe d'environ 105 à 6-8 requêtes pour 50 citations.

**#380** : le garde `Host` est actif par défaut.
- 52/52 tests passent.
- Essayé sur l'application : 421 sur un nom étranger, 200 sur loopback, coupé avec `*` ou sur Hugging Face.
- La CI e2e est verte avec le garde actif.
- 0,97 µs par requête.

**#378** : les justifications Pillow tiennent dans le code. libxml2 n'a pas été revérifié : le tracker Debian est injoignable.

**#381** :
- les services ne construisent plus de dicts camelCase, sauf l'alias `indexName`, déprécié ;
- contrat HTTP inchangé ;
- le document OpenAPI est identique octet pour octet à celui de `3072da2`.

**#382** : le job `e2e-ui` du gate couvre `@critical,@regression`. Il n'a pas encore tourné.

**Corrections à faire sur le travail de cette campagne** (relevées par les audits 02, 06 et 11) :
- `domain/chunk_serialization.py` et `docs/architecture/coding-standards.md:55` disent que le format JSON des chunks est « construit et lu uniquement » dans ce module. C'est vrai pour l'écriture. En lecture, `api/analyses.py`, `services/analysis_service.py`, `services/ingestion_service.py`, `infra/neo4j/chunk_writer.py` et le front (`chunksJson`) le lisent aussi.
- `e2e/CONVENTIONS.md:167` et `:170` contredisent #382.

---

## Verdict final : NO-GO

- 2 CRITICAL.
- 7 MAJOR, au-dessus du seuil de 3.
- Le score global, 89, est au-dessus de 80.

## Chemin vers GO

| Étape | Effet | Effort |
|-------|-------|--------|
| 1. `_parse_document` dans `asyncio.to_thread`, avec un test | 12 : 81 → 95, −1 CRIT | XS |
| 2. Commit de freeze : CHANGELOG daté, `package.json` en 0.7.4 | 11 : 72 → 100, −1 CRIT, −1 MAJ | XS, mais demande une date du mainteneur |
| 3. PR `release/0.7.4` → `main` pour obtenir un run du Release Gate (`@critical,@regression`, Trivy), puis corriger ce qui échoue | 09 : 93 → 100, −1 MAJ ; confirme 08 | S |
| 4. Factoriser les 4 blocs de 5.1 | 05 : 83 → 100, −1 MAJ | S |
| 5. Régressions de 03 : 10 renommages, 4 extractions, retirer `merger` | 03 : 78 → 94 | S (≈ 45 min estimées) |

Après les étapes 1 à 5 :
- score global ≈ 96 ;
- 0 CRIT ;
- **4 MAJ** : 3 dans du code déprécié (01 ×2, 07) et 2.3.1. C'est encore au-dessus du seuil de 3.

Pour passer sous le seuil, deux voies :
- **(a)** corriger 2.3.1 : renommer `AnalysisJob` et `_load_completed_job`, choisir entre *current* et *active*, renommer `version_id` dans `parse_loader` et MCP. Effort M.
- **(b)** acter par écrit que le code déprécié et retiré en 0.8.0 sort du périmètre de l'audit, comme cela avait été proposé pour `infra/neo4j/` au contrôle final. Avec cette décision : 1 MAJ, GO, score ≈ 98 (01 à 97, 07 à 100).

---

## Après l'audit (même jour)

Corrigé sur `claude/nifty-turing-fmn3wo`, dans le commit qui suit ce rapport. Re-vérifié item par item, sans refaire les audits :

- **12.1.4 (CRIT)** : `_parse_document` passe dans `asyncio.to_thread` (`infra/docling_agent_reasoning.py`). Le test `test_parses_the_document_off_the_event_loop` échoue sans la correction et passe avec. L'audit 12 passe à **95** (20 / 21), le global à ≈ **90** (90,4). Il reste 1 CRIT, le freeze.
- **Textes corrigés** (INFO 02, 06, 09 et 11) :
  - le docstring de `domain/chunk_serialization.py` et `docs/architecture/coding-standards.md` ne disent plus que le format JSON des chunks est « lu uniquement » dans ce module ; ils nomment les lecteurs dépréciés et `AnalysisResponse.chunksJson` ;
  - `e2e/CONVENTIONS.md` décrit le périmètre du gate de #382 ;
  - le CHANGELOG ne contient plus de consigne (libxml2).
- **Version de docling pour Pillow 13** (MIN 08) : #361 vise docling 2.140.0. Or `docling-slim` 2.140.0 plafonne encore `pillow<13`, et c'est la version 2.142.0 qui passe à `pillow<14` (vérifié sur PyPI). `.trivyignore.yaml` et le CHANGELOG disent maintenant « docling 2.142 ou plus récent ». Il faut recadrer #361.

---

## Décision de release (2026-12-06)

**Freeze fait** (#434) : `[0.7.4] - 2026-12-06` dans le CHANGELOG, `frontend` en 0.7.4. 11.1.1 (CRIT) et 11.2.1 (MAJ) sont levés : 11 passe à **100**.

**État après #433 et #434** :
- 0 CRIT.
- Score global ≈ **93** (92,75).
- 6 MAJ :
  - 01 1.2.3, 01 1.3.3 et 07 7.4.2, tous trois dans du code déprécié ;
  - 02 2.3.1 ;
  - 05 5.1 ;
  - 09 9.1.3, qui attend le Release Gate de la PR vers `main`.

**Décision du mainteneur** : les 3 MAJ du code déprécié ne bloquent pas la release. Ce code (ingestion, stores, graphe, chunking) est retiré en 0.8.0 (#421, #422). C'est l'option (b) du chemin vers GO.

Avec cette décision :
- score ≈ **94** (94,3), avec 01 à 97 et 07 à 100 ;
- 0 CRIT ;
- 3 MAJ : 2.3.1, 5.1 et 9.1.3 ;
- **GO**, au seuil de 3 MAJ.

9.1.3 tombe si le job `@critical,@regression` du gate passe. 2.3.1 et 5.1 restent en dette pour 0.8.0.

---

## Release Gate (PR #435)

**1er run (47701986404) : NO-GO**, sur 2 checks :
- **Security scan — local** : CVE-2026-128138 (CRITICAL) dans nltk 3.10.3, que `mellea` amène par `rouge-score` (groupe `reasoning`).
- **E2E UI (`@critical`, `@regression`)** : 3 échecs sur 23. C'était le premier run des scénarios `@regression`, et les trois erreurs sont dans les tests eux-mêmes :
  - `mcp-config` (×2) : `retry().until` n'existe pas dans Karate ;
  - `doc-parse-properties` : la vue Parse n'est plus sur `/docs/:id` depuis #352.

**Correction : #436.** nltk passe en 3.10.4, et les trois scénarios passent par `waitUntil(js)` et `/analyses/:id`. Avant le merge :
- `mcp-config` a été joué en local : 3/3 ;
- `doc-parse-properties` aussi : 1/1, sur une analyse importée.

**2e run (47704544147) : GO, 9/9** :
- les deux scans Trivy sont verts ;
- Karate UI 23/23 et Karate API 38/38.

**Effet sur l'audit** : 9.1.3 est levé. Le verdict final est **GO**, avec 0 CRIT et 2 MAJ, toutes deux reportées en dette sur 0.8.0 : 2.3.1 (nommage) et 5.1 (DRY).

**Merge** : #435 est entré dans `main` en merge commit (`211e1ac`), parce que GitHub refuse le rebase d'une branche qui contient des merges.

**Reste à faire, hors de portée de cette session** : le push du tag `v0.7.4` (refusé en 403 par le proxy git) et la création de la GitHub Release (non autorisée pour ce type de session).
