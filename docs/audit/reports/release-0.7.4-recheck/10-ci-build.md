# Rapport d'audit : CI / Build

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f) ; merge fait : `release/0.7.4` @ `1f13b69` (arbre `58aded4`, identique à `dafaa9f` et au checkout local `34c3097`)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-validation/10-ci-build.md` (`efc0bc5`, 2026-11-19) : 85/100, 10/11, 1 CRIT (10.1.1, aucune CI sur la tête de release), 0 MAJ, 0 MIN, 15 INFO

Méthode :

- **GitHub en lecture seule** (`gh api`, REST) : runs, jobs et journaux de jobs ; relevés entre
  19:55 et 20:06 UTC le 2026-12-06 ;
- **en local** : `ruff check`, `ruff format --check`, `eslint src/`, `prettier --check src/`,
  `vue-tsc --noEmit`, `actionlint` 1.7.12 sur les 6 workflows ; lecture des Dockerfiles, compose,
  gabarits nginx et `.dockerignore`.
- **Non disponible** : Docker (aucun `docker build` ni `docker compose` local) ; `shellcheck` et
  `pyflakes` absents, donc actionlint n'a pas analysé le contenu des blocs `run:`.

---

## Score de compliance

| Métrique | Valeur |
|----------|--------|
| Items conformes | 11 / 11 (20 / 20 en poids) |
| Score | **100 / 100** |
| Écarts CRITICAL | 0 |
| Écarts MAJOR | 0 |
| Écarts MINOR | 0 |
| Écarts INFO | 11 |

`score = 20 / 20 × 100 = 100`.

Lecture stricte de 10.2.3, la même qu'à la référence (la variante `local` doit avoir été
construite sur cet arbre, telle que publiée) : 10 / 11, **90 / 100**, 1 MAJ, verdict GO
inchangé.

**Lecture alternative hors code déprécié** : **100**. Aucun item de cette fiche ne porte sur le
code déprécié pour 0.8.0.

### Détail par item

| # | Item | Poids | Conforme | Justification | vs référence |
|---|------|-------|----------|---------------|--------------|
| 10.1.1 | Toutes les GitHub Actions passent sur la branche de release | 3 | **oui** | Tête `1f13b69` : CI `push` run `47694890389` **success**, 5 jobs sur 5 (terminé 20:05:31Z), et `Auto-close issues` `47694890457` success. PR #428 sur `dafaa9f` : run `47694213287` success (3 jobs verts, 2 sautés par conception). Tête précédente `3072da2` : run `47303729895` success, 5/5. Release Gate non lancé (il ne tourne que sur la PR vers `main`) : INFO | **Corrigé** (CRIT levé) |
| 10.1.2 | Warnings ESLint résolus | 1 | oui | `npx eslint src/` : aucune sortie, code 0 (local) ; même étape muette dans le job `Frontend tests & build` de `47694890389` | inchangé, prouvé |
| 10.1.3 | Warnings Ruff résolus | 1 | oui | `ruff check` : « All checks passed! » en local et dans `Backend tests` de `47694890389` | inchangé, prouvé |
| 10.1.4 | Type-check frontend | 2 | oui | `vue-tsc --noEmit` : code 0 en local ; `npm run type-check` puis `npm run build` (`frontend/package.json:8-9`) verts en CI | inchangé, prouvé |
| 10.1.5 | Formatting conforme | 1 | oui | `ruff format --check` : « 250 files already formatted » ; `prettier --check src/` : « All matched files use Prettier code style! » (local). Toujours vérifié par aucun job CI (INFO) | inchangé, prouvé |
| 10.2.1 | `docker compose build` réussit | 3 | oui | sur cet arbre, les jobs e2e (`47694213287`, `47694890389`) lancent `docker compose --profile remote up -d --wait --build` (`ci.yml:157-168`, `:246-257`) : images `document-parser` (cible `remote`) et `frontend` construites. La cible compose par défaut, `local` (`docker-compose.yml:144`), n'est construite par aucun job : voir 10.2.3 | **renforcé** (preuve d'exécution) |
| 10.2.2 | Le container démarre et répond sur `/api/health` | 3 | oui | mêmes runs : « Backend healthy » sur `curl -sf http://localhost:3000/api/health` (`ci.yml:170-182`), via nginx, **avec le garde `Host` actif par défaut** (`API_ALLOWED_HOSTS` absent) ; 38 scénarios API et 6 UI passent ensuite. L'image unique (smoke du gate) n'a pas tourné sur cet arbre | **renforcé** |
| 10.2.3 | Les deux variantes buildent correctement | 2 | oui (provisoire) | `remote` construite sur cet arbre (compose). `local` : le job `Backend tests (docling)` installe `--group dev --group local` du même `uv.lock` et passe 65 tests (`47694890389`) ; l'image racine `local` a été construite le 2026-12-03 sur `main` (run `47157260248`, job `Docker build — local` success) avec un lock identique hors `fpdf2`/`fonttools` (groupe `ci`) et un `Dockerfile` qui ne diffère que par `node:20` → `node:22` dans l'étage frontend, compilé lui aussi en CI par `frontend/Dockerfile:1`. Reasoning, modèles et arm64 : seulement à la publication (`41478041280`, `v0.7.3`). Lecture stricte : non conforme (90) | inchangé (provisoire) |
| 10.2.4 | `.dockerignore` à jour | 1 | oui | `.dockerignore` (racine) exclut `.git/`, `frontend/node_modules/`, `document-parser/.venv/`, `.env*`, `.claude/`, tests et docs ; `document-parser/.dockerignore:5-37` et `frontend/.dockerignore:4-14` idem. `.ruff_cache/` manque seulement côté frontend (étage de build) | inchangé |
| 10.3.1 | Nginx route `/api/*` et sert `/` | 2 | oui | `location /api/` → backend avec `Host $host` (`frontend/nginx.conf.template:36-43`, `nginx.conf.template:36-43`), SPA par `try_files … /index.html` (`:19-21`). Prouvé par les e2e API et UI qui passent par `localhost:3000`. Le contrôle des en-têtes du gate (`release-gate.yml:334-383`) n'a pas tourné | inchangé, prouvé pour le gabarit compose |
| 10.3.2 | Variables d'environnement documentées, défauts cohérents | 1 | oui | `API_ALLOWED_HOSTS` : défaut loopback dans le code (`infra/settings.py:111-113`), vide → défaut (`:324-332`) dans `docker-compose.yml:176`, `document-parser` dans `docker-compose.dev.yml:149` ; documenté (`docs/configuration.md:125,134-141`, `.env.example:40-47`). `DEFAULT_EMBEDDER` (`docs/configuration.md:101`), `DB_PATH`, `STORE_SECRET_KEY` désormais lus par `infra/settings.py` avec les mêmes défauts | inchangé |

### État GitHub Actions (relevé le 2026-12-06, 19:55-20:06 UTC)

| Élément | État |
|---------|------|
| `release/0.7.4` | `1f13b69` (merge de #428), arbre `58aded4` = `dafaa9f` ; `protected=false` (404 sur `/protection`) |
| CI `push` `47694890389` sur `1f13b69` | **success** à 20:05:31Z : `Frontend tests & build` (70 fichiers, 530 tests), `Backend tests` (ruff propre, 1757 passés, 19 ignorés : Neo4j et un test Docling), `Backend tests (docling)` (65 passés), `E2E API tests (Karate)` (38/38, `@smoke,@regression,@e2e`), `E2E UI tests (Karate UI)` (6/6, `@critical`) |
| `Auto-close issues` `47694890457` sur `1f13b69` | success ; n'a rien fermé : les commits disent « (#380) », pas « Closes #380 » (`auto-close-issues.yml:23-26`). #378, #380, #381, #382, #427 restent ouvertes |
| CI `pull_request` `47694213287` sur `dafaa9f` (PR #428) | **success** à 19:59:53Z : `Frontend tests & build`, `Backend tests` (1757 / 19), `E2E API tests` (38/38) ; `Backend tests (docling)` et `E2E UI tests` sautés, comme prévu pour une PR vers une branche de release (`ci.yml:64`, `:215`). Observé `in_progress` à 19:55 et 19:57, terminé à 20:00 |
| CI `push` `47303729905`/`47303729895` sur `3072da2` (tête précédente) | success, 5 jobs sur 5 (docling : 64 passés ; UI : 6/6 ; API : 38/38) |
| Release Gate | 104 runs au total, **aucun pour 0.7.4**. Derniers : `47157260248` et `47147620479` (2026-12-03, branches `hotfix/*` → `main`) en **failure** sur `Dependency audit` seul (npm *critical* `cross-spawn` dans le lock de `main`), tout le reste vert (Trivy `remote` et `local` compris). Dernier gate de release vert : `41468347487`, `release/0.7.3`, 2026-11-02 |
| PR ouvertes vers `release/0.7.4` | #409 (OpenFeature multitenant, OIDC), #403, #371 |
| `actionlint` | 0 erreur sur 6 workflows (sans shellcheck ni pyflakes) |

---

## Écarts constatés

Aucun écart CRIT, MAJ ou MIN.

### [INFO] Le Release Gate n'a pas encore tourné pour 0.7.4

- **Localisation** : `.github/workflows/release-gate.yml:3-6` (`pull_request` vers `main` seulement).
- **Constat [CI]** : aucune des définitions changées depuis la référence n'a tourné : jeton en
  lecture (`:14-15`), build et scan de `local` avec reasoning (`:249-252`, `:385-463`), contrôle des
  en-têtes nginx (`:334-383`), verdict sans run annulé (`:748`, `:798`), UI `@critical,@regression`
  (`:715-724`). Les deux derniers gates (sur `main`) ont échoué au seul `Dependency audit` à cause
  d'un *critical* npm que le lock de 0.7.4 n'a plus : `npm audit` donne ici 0 *critical*, 0 *high*.
- **Remédiation** : ouvrir la PR `release/0.7.4` → `main` et exiger un gate vert avant le tag ; lire
  les artefacts `trivy-local` et `dep-audit-results`.

### [INFO] Les scénarios UI `@regression` tourneront pour la première fois au gate (#382)

- **Localisation** : `release-gate.yml:715-724` (`UIRunner#testAll`, `--tags @critical,@regression`) ;
  `e2e/ui/src/test/java/UIRunner.java:5-9` ; 9 features `@regression` sous `analyses/`,
  `documents/`, `navigation/`.
- **Constat [lu]** : la commande est cohérente (`testAll` sans `.tags()`, la virgule fait un OU dans
  Karate, `-Dtest` écarte `AnalysisEditorRunner` et `DemoRunner`), mais aucun workflow ne lance ces
  scénarios hors du gate (`ci.yml:279-284` reste en `@critical`). Le commit `34c3097` le dit : durée
  et résultat avec `STUDIO_MODE_ENABLED=true` inconnus.
- **Remédiation** : aucune avant le gate ; si un scénario échoue, le gate est rouge, ce qui est voulu.

### [INFO] Image unique et cible compose `local` : jamais construites sur cet arbre

- **Localisation** : `Dockerfile` (racine, image publiée) ; `docker-compose.yml:144`
  (`target: ${CONVERSION_MODE:-local}`) ; `release-gate.yml:249-252` ; `release.yml:55,72-75`.
- **Constat [CI]** : la CI de release n'utilise que `CONVERSION_MODE=remote`. L'image racine n'est
  construite qu'au gate, sans modèles et en amd64 seul ; modèles et arm64 seulement au tag. Base de la
  lecture provisoire de 10.2.3 (voir le tableau).

### [INFO] Le formatage n'est vérifié par aucun job CI — inchangé

- **Localisation** : `.github/workflows/ci.yml:49-50`, `:118-122` ; `release-gate.yml:54-61`.
- **Constat** : propre en local aujourd'hui (10.1.5), mais rien n'empêche une dérive.
- **Remédiation** : `uv run ruff format --check .` et `npx prettier --check src/` dans `ci.yml`.

### [INFO] `Image size check` ne compare jamais rien — inchangé

- **Localisation** : `release-gate.yml:20` (`IMAGE_NAME: ${{ github.repository }}`), `:503-511`.
- **Constat [CI]** : le dépôt s'appelle `scub-france/docling-Studio` (majuscule, lu par l'API) ;
  `docker pull` refuse cette référence, la branche « Could not pull » est toujours prise.
- **Remédiation** : `${IMAGE_NAME,,}`.

### [INFO] `release.yml` reste en fail-fast — inchangé

- **Localisation** : `.github/workflows/release.yml:21-23`.
- **Remédiation** : `fail-fast: false`, comme le gate (`release-gate.yml:209`, `:392`).

### [INFO] Actions épinglées par tag ; avertissement Node 20 — inchangé

- **Localisation** : `ci.yml`, `release-gate.yml`, `release.yml`.
- **Constat [CI]** : chaque job du run `47694890389` signale « Node.js 20 is deprecated » pour
  `actions/checkout@v4` et `actions/setup-node@v4`, forcés sur Node 24 par
  `FORCE_JAVASCRIPT_ACTIONS_TO_NODE24` (`ci.yml:21`). Sans effet aujourd'hui.
- **Remédiation** : épinglage par SHA, montée de version des actions.

### [INFO] Coût du build `local` au gate : cache GHA en `mode=max` — réduit

- **Localisation** : `release-gate.yml:253-254`.
- **Constat [lu]** : la double compression est levée (`compression-level: 0`, `:266-267`) ; le cache
  `mode=max` de `local` (torch compris) peut évincer les caches uv, npm et Maven.

### [INFO] Durcissement Docker — inchangé

- **Localisation** : `Dockerfile:36` et `document-parser/Dockerfile` (`uv` dans les images
  d'exécution) ; pas de `HEALTHCHECK` ; `Dockerfile:65` (nginx maître en root dans l'image unique).

### [INFO] `release/0.7.4` non protégée, trois PR encore ouvertes vers elle

- **Localisation** : `GET branches/release%2F0.7.4/protection` → 404 ; PR #409, #403, #371.
- **Constat [CI]** : un merge de #409 (OIDC, flags multitenant) après ce contrôle changerait
  l'arbre audité. Les issues du lot restent ouvertes, `Auto-close issues` ne reconnaissant que
  « Closes/Fixes #N ».
- **Remédiation** : protéger `release/**` (checks requis : `Backend tests`, `Frontend tests & build`,
  `E2E API tests (Karate)`) ; décider du sort des trois PR avant le gate ; fermer les issues à la main.

### [INFO] Suppressions Trivy : échéance au 2027-03-31

- **Localisation** : `.trivyignore.yaml:22,44,50,56,62`.
- **Constat [lu]** : la menace d'un gate rouge après le 2026-12-31 est levée ; détail et réserves
  (libxml2 non revérifié, #361) dans `08-security.md`.

---

## Delta vs référence (`release-0.7.4-validation`, `efc0bc5`)

| Écart de la référence | Statut sur `dafaa9f` / `1f13b69` | Détail |
|-----------------------|----------------------------------|--------|
| [CRIT] 10.1.1 aucune CI sur la tête de `release/0.7.4` | **Corrigé** | `47694890389` vert 5/5 sur `1f13b69` ; `47694213287` vert sur `dafaa9f` ; `47303729895` vert sur `3072da2` |
| [INFO] Changements CI de la seconde remédiation jamais exécutés | **Corrigé côté `ci.yml`** (docling et UI sur push `release/**` tournent et passent) ; gate : voir INFO « gate non lancé » | — |
| [INFO] Lint, format, type-check, tests non relancés | **Corrigé** | relancés en local et en CI |
| [INFO] `release-gate.yml` : jeton en écriture | **Corrigé** | `permissions: contents: read` (`:14-15`), blocs de `image-size` (`:469-471`) et `release-summary` (`:760-763`) avec `contents: read` |
| [INFO] Résumé du gate « GO » sur un run annulé | **Corrigé** | `!cancelled()` (`:748`), `!= success` bloque (`:798`) |
| [INFO] Image `local` du gate sans modèles, amd64 seul | Inchangé | fusionné dans « image unique et cible `local` » |
| [INFO] Coût du build `local` : cache et double compression | **Réduit** | `compression-level: 0` ; `mode=max` reste |
| [INFO] `Image size check` | Inchangé | — |
| [INFO] Formatage hors CI | Inchangé | propre en local |
| [INFO] `release.yml` fail-fast | Inchangé | — |
| [INFO] PR vers `release/*` sans image unique, Trivy, smoke, UI | Inchangé, voulu | les pushs couvrent docling et UI `@critical` |
| [INFO] Points de détail des nouveaux jobs (poppler, élagage du cache, `+cpu` ignoré par pip-audit) | Sans effet constaté | `Backend tests (docling)` vert (65 tests) sans poppler |
| [INFO] Actions par tag | Inchangé | + avertissement Node 20 |
| [INFO] Durcissement Docker | Inchangé | — |
| [INFO] Trivy au 2026-12-31 | **Re-daté** au 2027-03-31 | #378 |
| [INFO] PR #403 | Toujours ouverte | + #409, #371 ; branche non protégée |
| — | **Nouveaux [INFO]** | gate non lancé pour 0.7.4 ; UI `@regression` jamais exécutés hors gate |

Score : 85 → **100** (+15, par 10.1.1). Lecture stricte de 10.2.3 : 75 → 90.

---

## Revue des changements depuis la référence

| Changement | Lecture | Verdict |
|------------|---------|---------|
| Garde `Host` actif par défaut (#380), effet sur la CI | les healthchecks et les e2e passent par `localhost:3000` → nginx `Host $host` = `localhost`, accepté ; le smoke du gate aussi (`release-gate.yml:298-317`) ; `conftest.py:8` liste `testserver` pour `TestClient` | OK, prouvé en CI (e2e verts sur `dafaa9f` et `1f13b69`) |
| Compose (#380) | `API_ALLOWED_HOSTS: ${API_ALLOWED_HOSTS:-}` (`docker-compose.yml:176`), `${…:-document-parser}` en dev (`docker-compose.dev.yml:149`) : même forme que les voisines, seul service concerné | OK |
| Gate UI `@critical,@regression` (#382) | voir INFO | OK à la lecture, non exécuté |
| Lecture centralisée de la configuration (1.4.2) | `persistence/database.py:22-36` ne lit plus l'environnement, `configure_database()` est appelé par la racine de composition ; `DB_PATH` des images (`Dockerfile:60`) et de compose (`docker-compose.yml:164`) inchangés | OK, couvert par les e2e |
| `merge_batches` en port optionnel (6.4.2) | testé par `Backend tests (docling)` (`test_batch_merge.py`) : 65 passés | OK |
| Dockerfiles, nginx, `.dockerignore`, `release.yml` | inchangés depuis la référence | — |

---

## Points positifs

- **La branche de release a une CI verte à chaque étape** : PR, merge, tête actuelle, avec les tests
  Docling et les parcours UI `@critical` sur le push.
- **Le garde `Host` par défaut ne casse ni la stack compose ni les e2e**, ce que seule une exécution
  pouvait montrer.
- **Lint, format et type-check propres**, en local comme en CI, avec 1757 tests backend, 65 tests
  Docling, 530 tests frontend, 38 scénarios API et 6 UI.
- **Le gate est plus sûr qu'à la référence** : jeton en lecture, pas de verdict sur un run annulé,
  artefact non recompressé, `@regression` UI ajoutés.
- **Le lock npm de 0.7.4 passerait le `Dependency audit`** qui bloque encore les gates de `main`.

---

## Verdict partiel : GO

**100/100**, 0 CRIT, 0 MAJ, 0 MIN, 11 INFO → **GO** (lecture stricte de 10.2.3 : 90, 1 MAJ, GO).
Hors code déprécié : 100.

Conditions avant le tag, hors score : Release Gate vert sur la PR `release/0.7.4` → `main`
(images `remote` et `local` avec reasoning, Trivy, smoke nginx, UI `@critical,@regression`) ;
aucun merge de #409, #403 ou #371 sans nouvelle CI verte ; protection de `release/**`.

**Non vérifié** : tout build Docker local (pas de Docker) ; le contenu des blocs `run:` par
shellcheck ; l'image racine et la cible compose `local` sur cet arbre ; le comportement du gate
0.7.4, qui n'a jamais tourné.
