# Rapport d'audit : Documentation & Changelog

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f)
**Rapport de référence** : `docs/audit/reports/release-0.7.4-plan90/11-documentation.md` (`8dc0623`) : 72/100 avant le freeze, 100 après le commit de freeze ; 1 CRIT, 1 MAJ, 13 INFO.
**Nature** : audit complet des 9 items sur l'arbre actuel (checkout local `34c3097`, arbre identique à `dafaa9f`). Le commit de freeze n'est pas fait : `CHANGELOG.md:7` est `## [Unreleased]`, `frontend/package.json:3` est `0.7.3`. Classé tel quel, avec le score au freeze à côté, comme la référence.

**Méthode** (lecture seule) : `git log` et `git show` des 41 commits `8dc0623..HEAD` (dont les 16 de `3072da2..HEAD` : #428 et #378, #380, #381, #382) pour lister chaque changement de comportement et le confronter au CHANGELOG ; `git diff 8dc0623..HEAD -- CHANGELOG.md` ; lecture des pages touchées ou concernées (`docs/configuration.md`, `docs/troubleshooting.md`, `SECURITY.md`, `.env.example`, `docs/maintainers.md`, `docs/getting-started.md`, `docs/release/deployment-checklist.md`, `docs/architecture/coding-standards.md`, `e2e/ui/README.md`, `e2e/CONVENTIONS.md`) et vérification de chaque affirmation dans le code ; les greps de la fiche (11.1.1, 11.2.1, 11.3.1-11.3.3). Pour les valeurs par défaut réécrites par `4a7e363`, `Settings.from_env()` exécuté dans un environnement vide et comparé aux 46 littéraux de `3072da2` : aucune différence (seul `API_ALLOWED_HOSTS` change, volontairement, avec #380).

---

## Score de compliance

| Metrique | Valeur |
|----------|--------|
| Items conformes | 7 / 9 |
| Score | 72 / 100 |
| Ecarts CRITICAL | 1 |
| Ecarts MAJOR | 1 |
| Ecarts MINOR | 0 |
| Ecarts INFO | 16 |

Pondération : poids total 18. Non conformes : 11.1.1 (3), 11.2.1 (2) = 5. `13 / 18 * 100 = 72,2` -> **72**.

**Lecture alternative, hors code déprécié** : 72 également. Les deux écarts tiennent au freeze, pas au code déprécié.

### Score au freeze

| Scénario | Écarts restants | Score | Verdict |
|----------|-----------------|-------|---------|
| Aujourd'hui (pré-freeze) | 11.1.1 CRIT, 11.2.1 MAJ | 72 | NO-GO (CRIT) |
| Après le commit de freeze | aucun | 100 | GO |

Ce que la fiche exige : 11.1.1, la section `[Unreleased]` renommée en `[X.Y.Z] - YYYY-MM-DD` ; 11.2.1, `frontend/package.json` à la version X.Y.Z. Rien d'autre. La procédure publiée en demande un peu plus, et elle est maintenant complète (`docs/maintainers.md:22-24`, corrigée depuis la référence) :

1. `CHANGELOG.md:7` : `## [Unreleased]` devient `## [0.7.4] - AAAA-MM-JJ`, avec une section `## [Unreleased]` vide au-dessus.
2. `frontend/package.json:3` : `"version": "0.7.4"`.
3. `frontend/package-lock.json:3` et `:9` : `"version": "0.7.4"`.

À faire juste avant, dans le texte du CHANGELOG : F5 (une action restée dans les notes de version).

### Détail par item

| # | Item | Poids | Conforme | Justification |
|---|------|-------|----------|---------------|
| 11.1.1 | `[Unreleased]` renommée en `[X.Y.Z] - YYYY-MM-DD` | 3 | **Non** (pré-freeze) | `CHANGELOG.md:7` `## [Unreleased]` |
| 11.1.2 | Modifications significatives listées | 2 | Oui | Chaque changement visible depuis la référence a son entrée : CLI #390 (`:14`), dépréciation du chunking #422 (`:39`), 422 du `PATCH` des stores (`:35`), mots de passe des stores (`:59`, `:67`), upload sur disque (`:60`), CORS `PUT` (`:61`), couleurs des nœuds du graphe (`:62`, `60f79e1`), paquets npm (`:68`), Trivy #378 (`:69`), contrôle `Host` #380 (`:66`, `:73`). Les autres commits de #428 et #381 sont internes, sans changement de contrat : vérifié pour les valeurs par défaut (exécution ci-dessus), les noms `analysis_id` (`181540f`, `0c958f9` : URL et corps inchangés) et le JSON des routes de chunks (`7ab290c`, tests sur les corps entiers). Deux phrases à reprendre (F4, F5) |
| 11.1.3 | Breaking changes identifiés | 3 | Oui | `### BREAKING CHANGES` (`:71-73`) : `/api` ne répond qu'aux noms loopback par défaut (#380). Vérifié dans le code : défaut `localhost`, `127.0.0.1`, `[::1]` (`infra/settings.py:111-113`), `*` sur un Space (`:330-331`), vide = défaut (`:326-332`), 421 et JSON (`infra/host_guard.py:113`), loopback toujours accepté (`:101`), retour au comportement 0.7.3 avec `*` (`main.py:120-121`, `API_ALLOWED_HOSTS` n'existait pas en 0.7.3). Le seul autre durcissement de contrat, le 422 du `PATCH /api/stores/{slug}`, est décrit avec sa parade sous `Changed` (`:35`) et renvoyé depuis `Security` (`:67`) ; il touche une API dépréciée sans écran (F6) |
| 11.1.4 | Format Keep a Changelog | 1 | Oui | `:9` Added, `:16` Changed, `:37` Deprecated, `:42` Removed, `:46` Fixed, `:64` Security, dans l'ordre canonique, une fois chacune ; `### BREAKING CHANGES` en dernier (`:71`), convention du projet depuis 0.6.x (`:104` pour 0.7.3), acceptée par les audits précédents |
| 11.2.1 | `frontend/package.json` en X.Y.Z | 2 | **Non** (pré-freeze) | `frontend/package.json:3`, `frontend/package-lock.json:3`, `:9` = `0.7.3` |
| 11.2.2 | Version SemVer | 2 | Oui | `0.7.3 -> 0.7.4` : SemVer §4 (en 0.y.z, tout peut changer), précédents 0.6.2 et 0.7.3 (INFO reprise 6, aggravée) |
| 11.3.1 | Pas de TODO/FIXME orphelin | 1 | Oui | 0 `TODO|FIXME|HACK|XXX` dans `document-parser` (hors `.venv`, `__pycache__`) et `frontend/src` ; 0 aussi dans `cli/`, `scripts/`, `e2e/` |
| 11.3.2 | Pas de `console.log` de debug | 2 | Oui | 0 `console.log` / `console.debug` / `console.info`. 2 `console.warn` d'abandon de polling (`features/analysis/store.ts:128`, `:183`) et 19 `console.error` dans des `catch` (31 à la référence : les autres sont partis avec le code mort de `3ba8cf9`, `520aaf6`) |
| 11.3.3 | Pas de `print()` de debug | 2 | Oui | 0 `print(` en début de ligne hors `tests/`. Les 4 restants sont dans un commentaire ou un message d'aide (`mcp_stdio.py:25`, `infra/settings.py:46`, `infra/secrets/fernet_box.py:46`, `:133`) |

---

## Ecarts constates

### [CRIT] `[Unreleased]` non figée (attendu pré-freeze)

- **Localisation** : `CHANGELOG.md:7`
- **Constat** : inchangé depuis la référence. Le commit de freeze n'est pas fait.
- **Regle violee** : 11.1.1 (poids 3).
- **Remediation** : commit de freeze décrit plus haut, après F5.

### [MAJ] `frontend/package.json` encore en 0.7.3 (attendu pré-freeze)

- **Localisation** : `frontend/package.json:3` ; `frontend/package-lock.json:3`, `:9`
- **Constat** : inchangé.
- **Regle violee** : 11.2.1 (poids 2).
- **Remediation** : `0.7.4` aux trois emplacements, dans le commit de freeze.

### [INFO] F1. `e2e/CONVENTIONS.md` contredit #382

- **Localisation** : `e2e/CONVENTIONS.md:167`, `:170`
- **Constat** : `:167` dit « UI: no CI job » pour `@regression` ; `:170` fait passer `release-gate.yml` par `UIRunner#testCritical`. Depuis `34c3097`, le gate lance `UIRunner#testAll` avec `--tags @critical,@regression` (`.github/workflows/release-gate.yml:721-724`). `e2e/ui/README.md:102-110` et `docs/maintainers.md:65` ont été mis à jour dans le même commit, pas ce fichier, que `docs/architecture/coding-standards.md:98` désigne comme la règle complète.
- **Remediation** : `:167` « UI: `release-gate.yml` on pull requests to `main`, through `UIRunner#testAll` » ; `:170` « `ci.yml` on pushes to `main` and to `release/*` through `UIRunner#testCritical`, and `release-gate.yml` on pull requests to `main` through `UIRunner#testAll` ».

### [INFO] F2. `coding-standards.md:55` : le JSON de chunks stocké n'est pas lu « seulement » dans `chunk_serialization.py` (code déprécié, retiré en 0.8.0)

- **Localisation** : `docs/architecture/coding-standards.md:55` ; contre-exemples `document-parser/services/analysis_service.py:243`, `:272-276`, `:284-287` ; `services/ingestion_service.py:116-121` ; `api/analyses.py:211-212` ; `infra/neo4j/chunk_writer.py:74-79`
- **Constat** : la page (et le message de `7ab290c`) dit que le JSON stocké de `analysis_jobs.chunks_json` est « built and read only in `domain/chunk_serialization.py` ». Le code le lit et le réécrit encore ailleurs : `AnalysisService.update_chunk_text` et `delete_chunk` font `json.loads`, modifient `["text"]`, `["modified"]`, `["deleted"]` et `json.dumps` ; `IngestionService` lit `c["text"]` et `c.get("deleted")` ; la route des chunks d'analyse lit `sourcePage` et `tokenCount` ; l'écrivain Neo4j lit `tokenCount`, `docItems`, `selfRef`. Tout est dans le chunking et l'ingestion, dépréciés.
- **Remediation** : « … is built in `domain/chunk_serialization.py`; the chunk edit routes of `/api/analyses` and the ingestion still read its keys directly until their removal in 0.8.0. »

### [INFO] F3. `coding-standards.md` : pytestarch et tableau des couches (antérieur, non relevé jusqu'ici)

- **Localisation** : `docs/architecture/coding-standards.md:13`, `:41-48` ; `document-parser/tests/test_architecture.py:3`, `:20`, `:56-63`, `:186-197` ; `document-parser/pyproject.toml:32`
- **Constat** : la ligne `:13` attribue les règles de couches à pytestarch ; le test n'importe plus pytestarch, il scanne les imports avec `ast` depuis la réécriture de 0.7.4. pytestarch ne reste qu'en dépendance de dev inutilisée. Le tableau `:41-48` omet `mcp_adapter/` (règle `:61`) et ne cite que `fastapi` pour les paquets interdits aux services, alors que le test en interdit dix (`:186-197`). Rien de faux sur les couches citées.
- **Remediation** : `:13` « `tests/test_architecture.py` (AST import scan) | Layer rules, run as a test » ; ajouter `mcp_adapter/` au tableau et « fastapi, httpx, docling and the other adapter packages listed in the test » ; retirer pytestarch des dépendances (audit 10).

### [INFO] F4. `CHANGELOG.md:29` cite un composant supprimé (code déprécié, retiré en 0.8.0)

- **Localisation** : `CHANGELOG.md:29` (« the store form's main button … use the accent colour »)
- **Constat** : le formulaire de store n'avait plus d'écran depuis avant 0.7.0 et `3ba8cf9` l'a supprimé (`StoreForm.vue` absent de `frontend/src`). L'entrée décrit un changement que personne ne peut voir et qui n'est plus dans le code.
- **Remediation** : retirer « the store form's main button and » de la phrase.

### [INFO] F5. `CHANGELOG.md:69` contient une action à faire avant la release

- **Localisation** : `CHANGELOG.md:69` (« the Debian security tracker could not be checked again; check it before the release »)
- **Constat** : une consigne pour le mainteneur dans les notes de version, qui partiront telles quelles dans la GitHub Release (`docs/maintainers.md:40-41`). Ce n'est pas un TODO de code (11.3.1), mais c'est un point ouvert.
- **Remediation** : vérifier CVE-2026-6653 sur le tracker Debian avant le freeze, puis réécrire la fin de la puce avec le résultat (« … is extended too; Debian still lists it as unfixed in bookworm on AAAA-MM-JJ »), ou retirer la suppression si un correctif existe (audit 08/10).

### [INFO] F6. 422 du `PATCH /api/stores/{slug}` : candidat à `BREAKING CHANGES`, à arbitrer (code déprécié, retiré en 0.8.0)

- **Localisation** : `CHANGELOG.md:35`, `:67` ; `document-parser/services/store_service.py` (`b6d0785`, `47ba94a`)
- **Constat** : une requête acceptée en 0.7.3 (changer `connectionUri` ou `kind` sans renvoyer le mot de passe) répond maintenant 422. C'est la correction d'une faille (le mot de passe partait vers le nouveau serveur), l'entrée donne la parade, et aucun écran, test e2e ni le CLI n'appelle cette route (`rg api/stores frontend/src cli e2e scripts` : 0). Je la garde hors de 11.1.3 : API dépréciée, sans client connu, changement nommé avec son code d'erreur. Selon la convention du projet (« un changement qui oblige l'opérateur à agir »), une ligne sous `BREAKING CHANGES` lèverait toute ambiguïté. Lecture stricte (11.1.3 non conforme) : 56/100, non retenue.
- **Remediation** : ajouter sous `### BREAKING CHANGES` : « **Stores API** (deprecated): `PATCH /api/stores/{slug}` answers 422 when the address or kind changes without `connectionPassword`. See Changed. »

### [INFO] F7. `docs/configuration.md` : deux précisions sur le contrôle `Host`

- **Localisation** : `docs/configuration.md:123`, `:139` ; `docker-compose.dev.yml:149`
- **Constat** :
  - `:139` dit que `docker-compose.dev.yml` « adds `document-parser` ». C'est la valeur par défaut (`${API_ALLOWED_HOSTS:-document-parser}`) : dès qu'on pose `API_ALLOWED_HOSTS=studio.lan`, `document-parser` disparaît de la liste et le proxy de Vite reçoit 421.
  - `:123` décrit `DEPLOYMENT_MODE=huggingface` comme « shows a demo banner and makes Settings › Reasoning read-only ». Il coupe aussi le contrôle `Host` par défaut (`infra/settings.py:330-331`) et le serveur MCP (`infra/settings.py:383`). La ligne `:125` et `docs/mcp-server.md:25` le disent ; pas celle de la variable elle-même.
  - Le reste de la section (`:130-141`) est exact : défaut loopback, 421 et corps JSON, entrées ignorées et journalisées (`host_guard.py:44-56`, `:79-85`), `*` = hors service, vide = défaut, nginx envoie `Host` sans port (`frontend/nginx.conf.template:38`, `nginx.conf.template:38`), seul `/api/*` contrôlé (`host_guard.py:104`), une ligne au démarrage (`main.py:122`). `.env.example:40-47`, `docs/troubleshooting.md:34-36` et `SECURITY.md:58` concordent.
- **Remediation** : `:139` « `docker-compose.dev.yml` defaults it to `document-parser`, the name the Vite dev server's proxy sends; if you set the variable, list `document-parser` too. » ; `:123` ajouter « It also turns the `/api` Host check and the MCP server off by default. »

### [INFO] F8. `docs/getting-started.md:7` : « install it on one server » sans le réglage devenu nécessaire

- **Localisation** : `docs/getting-started.md:7`, `:13-17`
- **Constat** : depuis #380, un serveur ouvert par son nom ou son IP répond 421 à tous les appels `/api`. La page de démarrage propose l'image « to install it on one server » et ne cite pas `API_ALLOWED_HOSTS` ; l'utilisateur découvre le réglage par `troubleshooting.md:34`. La checklist de déploiement (`docs/release/deployment-checklist.md:20-28`) vérifie la santé par `localhost`, toujours accepté ; seul le smoke test dans le navigateur (`:60-61`) verrait le 421.
- **Remediation** : après la commande `docker run` (`:13-15`) : « On a server opened by another name than `localhost`, add `-e API_ALLOWED_HOSTS=<that name>`: see [Host check on the API](configuration.md#host-check-on-the-api). »

### [INFO] F9. `e2e/ui/README.md:44` : liste incomplète du dossier `navigation/`

- **Localisation** : `e2e/ui/README.md:44`
- **Constat** : « sidebar, language switch, reasoning flag ». Le dossier contient aussi `mcp-config.feature` (`@regression`, désormais dans le gate) et `settings-accordion.feature`. Le reste du README est à jour avec #382 : `:102` (périmètres de `ci.yml` et du gate) et `:106-110` (commande du gate en local) correspondent à `ci.yml:277-284` et `release-gate.yml:715-724`.
- **Remediation** : « `navigation/`: sidebar, language switch, reasoning flag, Settings sections and the MCP server settings. »

### [INFO] 1 à 7. Reprises de la référence

1. `### Fixed` : #391-#398 corrigent du code jamais publié (inchangé).
2. #398 (`:53`) à part de #401 (`:18`) (inchangé).
3. Puces redondantes autour de l'éditeur (`:11-13`, `:20-21`, `:30`, `:48-57`) ; `analysisEditorEnabled` de `/api/health` (`api/schemas.py:90`) non cité. Réduite : la phrase fausse de F2 de la référence est retirée.
4. `docs/design/pdf-loading-performance.md` sans `Status` (inchangé).
5. Fichiers de travail suivis à la racine : `analysis_editor_path_to_alpha.md`, `orca.yaml`, et `paseo.json` (présent depuis `7ed04cf`, 2026-11-10, manqué par la référence).
6. SemVer : un patch qui livre une fonctionnalité, une API, une migration, et désormais un changement cassant déclaré (#380). **Aggravée**, toujours conforme en 0.y.z.
7. Versions secondaires : `document-parser/pyproject.toml:3` (`0.0.0`), `e2e/api/pom.xml:10` (`0.3.1`), et le nouveau `cli/pyproject.toml:7` (`0.1.0`, paquet à part, version propre).

---

## Delta vs référence

| Item | Plan 90 (`8dc0623`) | Ici (`dafaa9f`) | Évolution |
|------|---------------------|-----------------|-----------|
| 11.1.1 | CRIT | CRIT | = (pré-freeze) |
| 11.1.2 | OK | OK | = ; les entrées des 41 commits suivants sont présentes ; F2 de la référence corrigée, deux nouvelles phrases à reprendre (F4, F5) |
| 11.1.3 | OK | OK | = ; **nouvelle section `BREAKING CHANGES`** (#380), exacte ; F6 à arbitrer |
| 11.1.4 | OK | OK | = |
| 11.2.1 | MAJ | MAJ | = (pré-freeze) |
| 11.2.2 | OK | OK | = (reprise 6 aggravée) |
| 11.3.1 | OK | OK | = |
| 11.3.2 | OK | OK | = (31 -> 19 `console.error`, code mort retiré) |
| 11.3.3 | OK | OK | = |
| **Score** | **72** (100 au freeze) | **72** (100 au freeze) | **=** |

INFO de la référence :

| # | Sujet | Statut |
|---|-------|--------|
| F1 | `.env.example` « a port in an entry is ignored » | **Résolue** (`.env.example:40-47`, réécrit pour #380) |
| F2 | « The JSON returned is unchanged » | **Résolue** (phrase retirée, `CHANGELOG.md:30`) |
| F3a | Liste faite d'entrées ignorées ; entrée avec port | **Résolue** : `CHANGELOG.md:66` dit qu'une entrée qui n'est pas un nom est ignorée et journalisée ; avec le défaut actif, une telle liste vaut « loopback seul », ce que la page dit |
| F3b | 413 de nginx avant le backend | **Résolue** (`docs/configuration.md:31`) |
| F4 | Design doc de l'éditeur (`rebuild`, `beforeElementId`) | **Résolue** par une note d'écart en tête (`docs/design/analysis-editor.md:5`) |
| F5 | Procédure de freeze sans le lockfile | **Résolue** (`docs/maintainers.md:22-24`) |
| F6 | Trois affirmations de `plan-90.md` | **Résolue** (`plan-90.md:65`, `:86`, `:106`) |
| 1-7 | Reprises | 1, 2, 4 inchangées ; 3 réduite ; 5 et 7 complétées ; 6 aggravée |

Nouvelles : F1 à F9 ci-dessus. Total : 9 + 7 reprises = 16 INFO.

---

## Points positifs

- **Le changement cassant de #380 est documenté partout où on le cherche, et juste** : `BREAKING CHANGES` avec le symptôme (421), la parade (`API_ALLOWED_HOSTS=studio.lan`) et le retour arrière (`*`) ; `Security` ; `docs/configuration.md` ; `troubleshooting.md` ; `SECURITY.md` ; `.env.example` ; commentaires de `docker-compose.yml:174-175`. Chaque affirmation se vérifie dans le code.
- **Les sept INFO de la référence sont toutes résolues**, la plupart avec le texte proposé.
- **La procédure de freeze publiée est maintenant complète** (section vide, lockfile).
- **Les refactorings de #428 n'ont rien laissé de périmé dans les pages publiées** : aucune occurrence de `job_id`, `jobId`, `merge_batches`, `supports_page_batching` dans `docs/` hors design docs et rapports ; aucune valeur par défaut de `docs/configuration.md` n'a bougé avec `4a7e363` (vérifié par exécution).
- **0 TODO, 0 `console.log`, 0 `print()` de debug**, y compris dans le nouveau CLI.

---

## Points non vérifiés

- Le rendu du site (`mkdocs build --strict` non lancé) et les liens par script.
- Le statut Debian de CVE-2026-6653 (tracker injoignable ici, comme pour l'auteur de #378).
- L'affirmation « `npm audit` … 7 moderate » de `CHANGELOG.md:68` (`npm audit` non lancé ; relève de l'audit 08).
- Le comportement réel derrière nginx et sur un Space : déduit du code et des templates nginx. Indice favorable : l'E2E API du CI sur `dafaa9f` passe par nginx sur `localhost:3000` avec le contrôle actif (36 scénarios verts).

---

## Verdict partiel : NO-GO (pré-freeze)

72/100, 1 CRITICAL, 1 MAJOR, 0 MINOR, 16 INFO. Le commit de freeze lève les deux : 100, GO.

### Corrections à faire avant le freeze (aucune ne change la note)

1. `CHANGELOG.md:69` : régler le point libxml2 et réécrire la fin de la puce (F5).
2. `CHANGELOG.md:29` : retirer le formulaire de store (F4).
3. Arbitrer F6 et, si retenu, ajouter la ligne `BREAKING CHANGES` des stores.
4. `e2e/CONVENTIONS.md:167`, `:170` (F1).
5. `docs/getting-started.md` : une phrase sur `API_ALLOWED_HOSTS` pour un serveur (F8).
6. `docs/configuration.md:123`, `:139` (F7) ; `docs/architecture/coding-standards.md:13`, `:41-48`, `:55` (F2, F3) ; `e2e/ui/README.md:44` (F9).
