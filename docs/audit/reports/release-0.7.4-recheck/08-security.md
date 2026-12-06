# Rapport d'audit : Sécurité

**Release** : 0.7.4
**Date** : 2026-12-06
**Auditeur** : claude-code
**Branche / commit** : release/0.7.4 après merge de #428 (arbre de dafaa9f) ; le merge est fait depuis : `release/0.7.4` @ `1f13b69`, arbre `58aded4`, identique à `dafaa9f` et au checkout local `34c3097`
**Rapport de référence** : `docs/audit/reports/release-0.7.4-final/08-security.md` (arbre `a744f48`, 2026-11-19) : 97/100, 13/14, 0 CRIT, 1 MAJ, 6 MIN, 8 INFO

Méthode : audit complet des 14 items sur l'arbre actuel, avec un regard appuyé sur ce qui a bougé
depuis la référence (`git diff a744f48..HEAD`, 44 commits jusqu'à `3072da2`, puis les 16 de
`3072da2..34c3097`). Ce qui a été **exécuté** ici :

- `pytest tests/test_api_host_guard.py` : **52 passés** ;
- l'application réelle (`main.app`, `TestClient`, sans lifespan) construite avec
  `API_ALLOWED_HOSTS` vide, `*`, une liste mal formée, et `DEPLOYMENT_MODE=huggingface` :
  résultats dans la revue du garde ;
- `npm audit --omit=dev` et `npm audit` complet dans `frontend/` ;
- `ruff check` et `ruff format --check` (propres) ;
- lecture en REST (`gh api`) des runs CI et du dernier Release Gate qui a tourné (`main`, 2026-12-03).

**Non exécuté** : `pip-audit` (absent de la machine, non installé, conformément à la consigne) ;
Trivy et Docker (absents) ; le tracker Debian et Hugging Face (injoignables). La base
GitHub Advisory (`/advisories`) est refusée à cette session : la gravité des vulnérabilités
Python n'a pas pu être qualifiée.

Convention : **[lu]** = lu dans le code ; **[exéc.]** = observé en exécutant ; **[CI]** = lu dans
un journal de run GitHub ; **[hyp.]** = non vérifié.

---

## Score de compliance

| Métrique | Valeur |
|----------|--------|
| Items conformes | 13 / 14 (35 / 36 en poids) |
| Score | **97 / 100** |
| Écarts CRITICAL | 0 |
| Écarts MAJOR | 0 |
| Écarts MINOR | 6 |
| Écarts INFO | 7 |

Calcul : poids total 36 ; seul 8.5.2 (poids 1) est non conforme. `35 / 36 × 100 = 97,2` → **97**.

Même lecture de 8.5.1 que la référence : conforme **sous réserve du scan Trivy du Release Gate**,
qui n'a pas tourné sur cet arbre (il ne tourne que sur une PR vers `main`). S'il échoue :
`32 / 36` = **89**, 1 CRIT → NO-GO (la référence écrivait `33 / 36` = 92 ; 35 − 3 = 32). La réserve est plus étroite qu’à la référence (voir 8.5.1).

Lecture stricte de 8.5.1, donnée pour information : Pillow 10.4.0 porte 4 CVE CRITICAL
**connues**, acceptées et supprimées dans `.trivyignore.yaml`. Si l'on refuse qu'un risque accepté
compte comme conforme, 8.5.1 tombe : 89, 1 CRIT. Les rapports 0.7.3 et 0.7.4 ont tous compté
l'acceptation datée et justifiée comme conforme ; je garde cette lecture.

**Lecture alternative hors code déprécié** (ingestion OpenSearch/Neo4j, stores, recherche de
chunks, vue graphe, chunking) : **97**. Le seul item non conforme (torch / torchvision) ne
touche pas le code déprécié ; seuls des constats hors grille le touchent, marqués comme tels.

### Détail par item

| # | Item | Poids | Conforme | Justification (arbre `dafaa9f`) | vs référence |
|---|------|-------|----------|----------------------------------|--------------|
| 8.1.1 | Aucun secret en dur | 3 | oui | grep de la fiche sur `document-parser` (hors `.venv`, `tests`) et `frontend/src` : seulement des noms de champs et de paramètres ; motifs `sk-`, `ghp_`, `hf_`, `AKIA`, `PRIVATE KEY` : aucune occurrence hors `docs/audit`. Le seul littéral est le mot de passe de dev Neo4j `changeme` (`infra/settings.py:41`), signalé au démarrage (`bootstrap/factories.py:163-170`) (code déprécié, retiré en 0.8.0). La clé Fernet est lue par `infra/settings.py:350-353` (`read_store_secret_key`), jamais écrite dans le code | inchangé |
| 8.1.2 | `.env` dans `.gitignore` | 3 | oui | `.gitignore:26-28` (`.env`, `.env.local`, `.env.production`) ; seul `.env.example` est suivi (`git ls-files`) ; `.env` et `.env.*` exclus des trois contextes Docker | inchangé |
| 8.1.3 | Secrets Docker par env | 2 | oui | build args : `APP_VERSION`, `BAKE_MODELS`, `WITH_REASONING` seulement (`Dockerfile:13,86,90`, `release-gate.yml:249-252`, `release.yml:72-75`) ; `STORE_SECRET_KEY`, `NEO4J_PASSWORD`, `DOCLING_SERVE_API_KEY` passent par `environment:` (`docker-compose.yml:171,182,187`) | inchangé |
| 8.2.1 | Entrées validées par Pydantic | 3 | oui | requêtes de l'éditeur bornées (`api/schemas.py:173-224`), payloads stockés en `extra="forbid"` (`:237-319`). Le nouveau `deps.AnalysisIdQuery` (`api/deps.py:34`) factorise le même paramètre `Optional[str]` qu’avant ; les réponses de chunks passent par des dataclasses (`api/document_chunks.py:207-266`, `api/analyses.py:206-216`) sans changer le contrat | inchangé |
| 8.2.2 | `MAX_FILE_SIZE_MB` appliqué | 3 | oui | 413 sur la taille spoolée (`api/documents.py:58-62`), puis 400 au contrôle après copie disque (`services/document_service.py:113-127`, réécrit par `7cfe762` sans lire le PDF en mémoire) ; défaut 50 (`infra/settings.py:29`, compose `:173`) | inchangé |
| 8.2.3 | Types de fichiers validés | 2 | oui | magic `%PDF` (`services/document_service.py:29,125`), nom de stockage `uuid4` + `.pdf` (`:195`) | inchangé |
| 8.3.1 | SQL en paramètres liés | 3 | oui | toutes les f-strings SQL n'injectent que des constantes ou des listes de `?` : `persistence/analysis_repo.py:71-150,258`, `document_repo.py:81,106`, `chunk_repo.py:130,211`, `document_analysis_repo.py:135` ; DDL de montée de schéma sur des constantes (`database.py:339`). Nouvelles requêtes de `persistence/` (`store_repo.py:58-65`, `database.py:391-394`) sans paramètre externe | inchangé |
| 8.3.2 | Pas de `eval/exec/os.system` | 3 | oui | grep `eval(`, `exec(`, `os.system(`, `subprocess`, `shell=True`, `pickle.load`, `yaml.load(` dans `document-parser` hors tests : aucune occurrence de code. Le CLI ajouté (`cli/`) envoie du Python à **son propre** runtime Colab (`cli/src/docling_studio_cli/providers/colab.py:128-135`), à partir de la config de l'utilisateur : pas d'entrée d'un tiers | inchangé |
| 8.3.3 | DOMPurify sur rendu HTML/MD | 3 | oui | seul `v-html` : `frontend/src/shared/ui/MarkdownViewer.vue:3`, assaini (`:24`) ; les nouvelles icônes partagées (`frontend/src/shared/ui/icons/*.vue`) sont des SVG statiques ; `analysisIdQuery` encode l'id (`frontend/src/shared/api/query.ts:6`) | inchangé |
| 8.4.1 | CORS explicite | 3 | oui | `main.py:105-111`, origines de `infra/settings.py:78-80` (localhost:3000 et :5173) ; lecture par `_default` équivalente à l'ancienne (`:306-318`) | inchangé |
| 8.4.2 | Rate limiter actif sauf `/api/health` | 2 | oui | monté si `rate_limit_rpm > 0` (`main.py:112-117`), défaut 100 (`infra/settings.py:30`, compose `:172`), exemption `("/api/health",)` (`infra/rate_limiter.py:59,68`) ; le garde `Host`, plus externe, refuse avant le comptage (`main.py:118-121`) | inchangé |
| 8.4.3 | Nginx sans directory listing | 2 | oui | aucun `autoindex` dans `nginx.conf.template` ni `frontend/nginx.conf.template` ; `try_files` termine sur `/index.html` ou `=404` (`:20`, `:33`) | inchangé |
| 8.5.1 | Pas de CVE critique connue | 3 | oui, **sous réserve du gate** | npm : **0** vulnérabilité en production, 7 *moderate* en dev, 0 *high*, 0 *critical* **[exéc.]**. Python : jeu de paquets des images identique à celui de `main` hors `fpdf2`/`fonttools` (groupe `ci`, hors image) ; sur `main`, Trivy CRITICAL vert pour `remote` et `local` le 2026-12-03 (run `47157260248`) **[CI]** avec les 5 mêmes suppressions. Réserves : groupe `reasoning` jamais scanné, base Trivy du jour, libxml2 non revérifié. Détail plus bas | inchangé, preuves élargies |
| 8.5.2 | Versions épinglées | 1 | **non** | `document-parser/pyproject.toml:45-46` (`torch`, `torchvision` sans version) | inchangé |

### Détail 8.5.1

- **npm [exéc., 2026-12-06]** : `npm audit --omit=dev` → `found 0 vulnerabilities`. `npm audit`
  complet → 7 *moderate* (`glob`, `minimatch`, `js-beautify`, `editorconfig`, `@vue/test-utils`,
  `@vue/language-core`, `vue-tsc`), tous en dev. Le contrôle bloquant du gate (`critical > 0`,
  `release-gate.yml:169-193`) passerait. La mise à jour `08d2067` (2026-12-03) a levé le
  *critical* `cross-spawn` et les *high* qui font encore échouer `Dependency audit` sur `main`
  (runs `47157260248` et `47147620479`, 2026-12-03) **[CI]**. Le CHANGELOG le dit exactement
  (`CHANGELOG.md:68`).
- **Python, pip-audit** : non installé ici, non lancé. Repli :
  - `uv.lock` : comparé à celui de `main` (blob `ce8bd98`) paquet par paquet, la seule
    différence est l'ajout de `fpdf2 2.8.9` et `fonttools 4.67.0` (groupe `ci`, absent des images) ;
  - le `pip-audit` du gate de `main` (2026-12-03, groupes par défaut) liste **98 entrées sur 5
    paquets**, sans gravité : `cryptography 45.0.7`, `filelock 3.32.3`, `pillow 10.4.0`,
    `pytest 8.4.2` (dev), `transformers 5.8.1` **[CI]** ; ces versions sont celles du lock de 0.7.4 ;
  - le scan Trivy CRITICAL de ce même run est **vert** pour `remote` et `local` **[CI]**, avec les
    5 suppressions, ce qui dit qu'aucun de ces paquets n'avait de CRITICAL non supprimé ce jour-là.
- **Ce qui reste à prouver au gate** : l'image `local` **avec** `reasoning` (`docling-agent`,
  `mellea` et dépendances) n'a jamais été scannée (le gate de `main` construit `local` sans
  reasoning ; `release.yml` publie sans scan) ; la base Trivy évolue ; le paquet Debian libxml2
  n'a pas été revérifié.

---

## Écarts constatés

### [MIN] Dépendances backend sans version : torch / torchvision — inchangé (item 8.5.2)

- **Localisation** : `document-parser/pyproject.toml:45-46`.
- **Constat [lu]** : déclarés sans borne pour être redirigés vers l'index CPU (`:74-76`) ; le lock
  les fige (`2.13.0+cpu`, `0.28.0+cpu`), mais un `uv lock --upgrade` peut les faire sauter de
  version majeure.
- **Règle violée** : 8.5.2.
- **Remédiation** : `torch>=2.13,<3`, `torchvision>=0.28,<1`. Effort XS.

### [MIN] Risque accepté Pillow (4 CRITICAL) et libxml2, re-daté au 2027-03-31 (#378)

- **Localisation** : `.trivyignore.yaml:7-22` (libxml2), `:23-62` (Pillow) ;
  `document-parser/pyproject.toml:14` (`pillow>=10.0.0,<11.0.0`) ; `uv.lock:2452-2453` (10.4.0).
- **Constat** :
  - les 5 échéances passent du 2026-12-31 au **2027-03-31**, avec la règle écrite que le gate
    échoue à l'échéance, ce qui force la revue (`:37-38`) **[lu]** ;
  - justifications Pillow revérifiées sur le code actuel **[lu]** : seul `Image.open` du code
    Studio sur un PNG qu'il a rendu (`infra/page_raster.py:50-52`), écritures PNG/WebP seulement
    (`:38-40`, `:69-71`), uploads PDF seulement (`services/document_service.py:125`), aucun
    Ghostscript installé (`Dockerfile:28-32`, `:92-95` : poppler, nginx, gettext, libgl1,
    libglib2.0 ; absence de dépendance de poppler-utils vers Ghostscript **[hyp.]**). Nuance déjà
    relevée en 0.7.3 et toujours vraie : `pdf2image` décode aussi avec Pillow le flux PPM produit
    par poppler (`page_raster.py:31`) ; ce n'est pas un format choisi par l'attaquant ;
  - le plafond `pillow<11` de Studio est désormais nommé dans la justification (`:24`), ce qui
    corrige un manque de 0.7.3 ;
  - **mais le véhicule annoncé ne livre pas le correctif** : #361 (ouverte, sans milestone,
    inchangée depuis le 2026-10-20) vise docling-core 2.102.0, sous le seuil 2.104 cité, et exclut
    de toucher `pyproject.toml`, donc le plafond `pillow<11`. Tel que cadré, #361 n'apporte pas
    Pillow 13 ;
  - libxml2 prolongé sans revérification (tracker injoignable), ce que l'entrée dit (`:15-17`).
    #378 reste **ouverte** après le merge (lue le 2026-12-06).
- **Pourquoi MIN** : acceptation datée, justifiée et revérifiée ; non bloquante dans la lecture
  constante de 8.5.1. Lecture stricte : voir le score.
- **Remédiation** : élargir #361 (docling-core ≥ 2.104, docling-parse ≥ 7.22.4,
  docling-ibm-models ≥ 4.0.4, `pillow<14` dans `pyproject.toml`) ou ouvrir l'issue qui le fait ;
  vérifier libxml2 sur le tracker Debian avant le tag.

### [MIN] MCP actif par défaut, port publié sur toutes les interfaces — inchangé

- **Localisation** : `document-parser/infra/settings.py:99` ; `docker-compose.yml:211`
  (`"3000:80"`).
- **Constat [lu]** : inchangé ; documenté (`CHANGELOG.md:83`, `docs/mcp-server.md:15`).

### [MIN] Écritures de configuration MCP sans authentification — inchangé, voie navigateur fermée par défaut

- **Localisation** : `document-parser/api/config.py:81` (PUT), `:98` (DELETE).
- **Constat [lu, exéc.]** : le garde `Host` étant actif par défaut, une page en DNS rebinding prend
  désormais 421 sur ces routes ; un client réseau qui envoie `Host: localhost` passe toujours
  (`SECURITY.md:59` le dit).

### [MIN] Rate limiter « par IP » en réalité global derrière nginx — inchangé

- **Localisation** : `document-parser/infra/rate_limiter.py:71` ; uvicorn sans `--proxy-headers`
  (`Dockerfile:65`). Documenté (`docs/configuration.md:32`).

### [MIN] CLI : la clé API de docling-serve est affichée et enregistrée en clair — nouveau

- **Localisation** : `cli/src/docling_studio_cli/providers/docling_serve.py:125-130` ;
  `cli/src/docling_studio_cli/cli.py:38-44` ; `cli/src/docling_studio_cli/settings.py:165-171`,
  `:27-34`.
- **Constat [lu]** : `docling-studio configure` demande la clé avec `input()` (écho à l'écran) et
  réaffiche la clé déjà enregistrée comme valeur par défaut (`f" ({default})"`). `save()` écrit tout
  le modèle, clé comprise, dans `~/.config/docling-studio/settings.json` avec `write_text`, sans
  fixer de droits : avec un umask 022, le fichier est lisible par les autres comptes de la machine
  **[hyp. sur l'umask]**.
- **Portée** : poste de l'utilisateur du CLI ; la clé protège un docling-serve distant.
- **Règle** : 8.1 (secrets), hors pondération (rien n'est en dur dans le code).
- **Remédiation** : `getpass` pour la saisie, ne pas réafficher la valeur, `chmod 0o600` (ou
  `os.open(..., 0o600)`) sur le fichier. Effort XS.

### [INFO] Python : vulnérabilités connues non qualifiées, `pip-audit` non lancé ici

- **Localisation** : `document-parser/uv.lock` ; `document-parser/pyproject.toml:20`
  (`cryptography>=43.0.0,<46.0.0`).
- **Constat [CI]** : sur le même jeu de versions, le `pip-audit` du 2026-12-03 liste 13 entrées pour
  `cryptography 45.0.7` (corrections en 46.0.5 à 50.0.0), 12 pour `filelock 3.32.3` (4.0.9 / 4.2.1),
  2 pour `transformers 5.8.1`, 2 pour `pytest 8.4.2` (dev), le reste pour Pillow. Aucune gravité ;
  Trivy n'en a bloqué aucune. Le plafond `<46.0.0` de Studio empêche à lui seul toute correction de
  `cryptography`, utilisé pour sceller les mots de passe des stores (code déprécié, retiré en 0.8.0)
  et par les dépendances.
- **Remédiation** : lire le rapport `trivy-*` HIGH et l'artefact `dep-audit-results` du gate 0.7.4 ;
  relever le plafond de `cryptography` en 0.8.0.

### [INFO] Garde `Host` actif par défaut : ce qu'il refuse maintenant — documenté

- **Constat [exéc.]** : avec `API_ALLOWED_HOSTS` vide (cas compose), `Host: 192.168.1.20`,
  `0.0.0.0:3000` et `document-parser:8000` prennent 421 ; un utilisateur qui ouvre Studio par un nom
  LAN, une IP ou `0.0.0.0`, ou le CLI pointé sur `http://studio.lan:3000`, prend 421 sur `/api`
  jusqu'à ce que le nom soit listé.
- **Pourquoi INFO** : choix voulu, annoncé en BREAKING CHANGES (`CHANGELOG.md:73`), expliqué
  (`docs/configuration.md:134-141`, `docs/troubleshooting.md:36`, `.env.example:40-47`), avec
  `API_ALLOWED_HOSTS=*` pour revenir au comportement de 0.7.3. Le Space Hugging Face garde `*`
  (`infra/settings.py:330-331`) ; la variable `DEPLOYMENT_MODE=huggingface` est posée hors dépôt
  (`docs/release/deployment-checklist.md:55`) **[hyp. sur la config réelle du Space]**.

### [INFO] Garde `Host` : tolérances sans portée — inchangé

- **Constat [lu]** : `strip()` (`infra/host_guard.py:40`) retire tout blanc Unicode ; le port
  accepte 0 à 99999 (`:35`) ; `[::ffff:127.0.0.1]`, `127.0.0.2` sont refusés. Le nom extrait est
  toujours comparé par égalité à un ensemble fermé (`:101`, `:108`).
- **Remédiation** : aucune exigée.

### [INFO] Mode dev : le proxy Vite réécrit `Host`, `document-parser` est listé — mis à jour

- **Localisation** : `frontend/vite.config.js:26-34` (`changeOrigin: true`) ;
  `docker-compose.dev.yml:146-149` (`${API_ALLOWED_HOSTS:-document-parser}`).
- **Constat [lu]** : en dev, le backend voit le nom du service, pas celui du navigateur ; la
  protection vient de `allowedHosts` de Vite. Un navigateur ne peut pas envoyer
  `Host: document-parser` vers une page qu'il résout par un autre nom. Documenté
  (`docs/configuration.md:139`).

### [INFO] Image `local` avec reasoning jamais scannée

- **Localisation** : `release-gate.yml:249-252` (le gate 0.7.4 la construit et la scanne) ;
  `release.yml:72-75` (publiée avec reasoning, sans scan).
- **Constat [CI]** : aucun gate n'a encore tourné avec cette définition ; le gate de `main` construit
  `local` sans reasoning. C'est la principale réserve de 8.5.1.

### [INFO] Doc : `/docs`, `/redoc`, `/openapi.json` hors du contrôle — reconduit

- `docs/configuration.md:140` dit « Only `/api/*` is checked », exact ; ces routes ne livrent que le
  schéma public.

### [INFO] Constats reconduits sans changement

| Constat | Localisation vérifiée |
|---------|-----------------------|
| SSRF Ollama : résidus (TOCTOU, LAN autorisé), documentés | `infra/llm/ollama_probe.py` ; `SECURITY.md:42-49` |
| API sans authentification (documenté) | `SECURITY.md:51` |
| Pas de garde `CORS_ORIGINS="*"` avec `allow_credentials=True` | `main.py:105-111` |
| nginx maître en root, pas de CSP | `Dockerfile:65` ; gabarits nginx inchangés depuis `397ff32` |
| Messages 400/500 qui recopient l'exception | `api/analyses.py:88`, `api/errors.py:31`, `api/ingestion.py:49` (code déprécié, retiré en 0.8.0), `api/reasoning.py:52` |
| Message 503 du push vers un store qui recopie l'exception du client | `services/chunk_push_service.py:215-218` (code déprécié, retiré en 0.8.0) |
| Mot de passe Neo4j de dev `changeme` par défaut, avertissement au boot | `infra/settings.py:41` ; `bootstrap/factories.py:163-170` (code déprécié, retiré en 0.8.0) |
| Images de build non épinglées par digest | `Dockerfile:11,22` ; `frontend/Dockerfile:1,9` |
| Export PDF : chemin stocké non confiné, repli confiné | `services/export_service.py`, `infra/document_file_store.py` (non modifiés depuis la référence pour ce point) |
| Import : plafond égal à celui de nginx (200 Mo), amplification mémoire **[hyp.]** | `main.py:99-104` ; `docs/configuration.md:31` |
| Éditeur : coût linéaire par commande `moveElement` | `infra/docling_editor.py` |

---

## Revue du garde `Host` actif par défaut (#380)

Fichiers : `document-parser/infra/host_guard.py` (114 lignes), `infra/settings.py:106-113`,
`:324-332`, `main.py:118-122`, `docker-compose.yml:174-176`, `docker-compose.dev.yml:146-149`,
`.env.example:40-47`, `docs/configuration.md:125-141`, `SECURITY.md:53-59`, `CHANGELOG.md:66,73`,
`conftest.py:5-8`, `tests/test_api_host_guard.py`.

### Chemin de la valeur par défaut [lu]

1. Compose passe `API_ALLOWED_HOSTS: ${API_ALLOWED_HOSTS:-}` (`docker-compose.yml:176`) : variable
   vide.
2. `_read_api_allowed_hosts` (`settings.py:324-332`) : une liste vide compte comme non définie ;
   `DEPLOYMENT_MODE=huggingface` → `["*"]` ; sinon le défaut du champ,
   `["localhost", "127.0.0.1", "[::1]"]` (`:111-113`).
3. `is_host_check_on` (`host_guard.py:59-62`) : vrai pour la liste loopback → middleware monté,
   le plus externe (`main.py:120-121`) ; une ligne de démarrage (`:122`).
4. nginx transmet le nom du navigateur sans port : `proxy_set_header Host $host`
   (`nginx.conf.template:38`, `frontend/nginx.conf.template:38`). `http://localhost:3000` arrive
   donc en `Host: localhost`, accepté.

### Comportement observé sur l'application réelle [exéc.]

| `API_ALLOWED_HOSTS` / `DEPLOYMENT_MODE` | Journal de démarrage | `localhost`, `localhost:3000`, `127.0.0.1:3000`, `[::1]:3000` | `attacker.example`, `192.168.1.20`, `0.0.0.0:3000`, `document-parser:8000` |
|---|---|---|---|
| vide / — | `API Host check on: /api accepts loopback` | 200 | **421** |
| vide / `huggingface` | `API Host check off (API_ALLOWED_HOSTS=*) …` | 200 | 200 |
| `studio.lan:3000,http://x` / — | WARNING `entries ignored, not a host name: studio.lan:3000, http://x` puis `… accepts loopback` | 200 | 421 |
| `*` / — | `API Host check off …` | 200 | 200 |

La CI confirme le chemin compose : sur `dafaa9f`, le job `E2E API tests (Karate)` (run
`47694213287`) démarre la stack sans `API_ALLOWED_HOSTS`, attend `curl http://localhost:3000/api/health`
(« Backend healthy ») et passe 38 scénarios via nginx **[CI]**.

### Tests

`tests/test_api_host_guard.py` : 52 tests passés **[exéc.]**. Ils couvrent le défaut loopback
(`:195-198`), la valeur vide (`:200-204`), le défaut `*` du Space et la liste explicite qui le
remplace (`:206-214`), `*` parmi d'autres noms (`:150-152`), les `Host` mal formés (`:102-121`),
l'avertissement sur les entrées ignorées (`:174-188`) et l'application réelle (`:221-238`). Ce
dernier groupe tourne avec `API_ALLOWED_HOSTS=testserver` posé par `conftest.py:8` : le montage
du middleware **avec la valeur par défaut** n'est testé que par composition (`:195-198` + `:147-148`),
et je l'ai vérifié en exécutant (tableau ci-dessus).

### Doc contre code

| Document | Dit | Code | Verdict |
|----------|-----|------|---------|
| `docs/configuration.md:125,134` | loopback seul par défaut, 421 JSON | `settings.py:111-113`, `host_guard.py:113` | Exact |
| `docs/configuration.md:137` | entrée non nue ignorée, nommée au démarrage | `host_guard.py:79-86` | Exact (vu à l'exécution) |
| `docs/configuration.md:138` | `*` = off ; défaut du Space ; vide = défaut | `settings.py:326-331` | Exact |
| `docs/configuration.md:139` | le compose de dev ajoute `document-parser` | `docker-compose.dev.yml:149` | Exact |
| `docs/configuration.md:141` | « une ligne » au démarrage | `host_guard.py:83-86` | Une ligne, plus un WARNING si des entrées sont ignorées, ce que `:137` dit déjà |
| `.env.example:40-47` | défaut loopback, `*` pour couper, Space | idem | Exact |
| `SECURITY.md:58-59` | on par défaut ; pas un contrôle d'accès | idem | Exact, ne surévalue pas |
| `CHANGELOG.md:66,73` | Security + BREAKING CHANGES, retour à 0.7.3 par `*` | idem | Exact |

**Aucun contournement trouvé ; le MAJ de la référence est levé.** Le défaut du code et celui de
compose concordent, le Space garde son comportement, et le journal ne liste plus une entrée que le
code a écartée.

---

## Delta vs référence (`release-0.7.4-final`, arbre `a744f48`)

| Écart de la référence | Statut sur `dafaa9f` | Preuve |
|-----------------------|----------------------|--------|
| [MAJ] `Host` non validé sur `/api/*` par défaut | **Corrigé** | `infra/settings.py:111-113`, `main.py:120-121` ; exécution ci-dessus ; CI e2e verte |
| [MIN] MCP actif par défaut, 0.0.0.0 | Inchangé | `settings.py:99`, `docker-compose.yml:211` |
| [MIN] Écritures config MCP sans auth | Inchangé (voie navigateur fermée par défaut) | `api/config.py:81,98` |
| [MIN] Rate limiter global | Inchangé | `rate_limiter.py:71` |
| [MIN] `npm audit` production : 7 HIGH | **Corrigé** : 0 en production, 7 *moderate* en dev | `08d2067` ; `npm audit` relancé |
| [MIN] torch / torchvision (8.5.2) | Inchangé | `pyproject.toml:45-46` |
| [MIN] Pillow / libxml2 au 2026-12-31 (J-42) | **Re-daté** au 2027-03-31, justification revérifiée ; reste MIN (véhicule #361 insuffisant, libxml2 non revérifié) | `.trivyignore.yaml:22,44,50,56,62` |
| [INFO] Entrée mal formée de `API_ALLOWED_HOSTS` ignorée sans le dire | **Corrigé** : WARNING qui la nomme, ligne de démarrage limitée aux noms retenus | `host_guard.py:44-56,73-86` ; tests `:170-188` |
| [INFO] Tolérances du garde | Inchangé | — |
| [INFO] Éditeur : coût linéaire, import, export PDF, `/docs`, proxy Vite, reconduits | Inchangés (proxy Vite : défaut `document-parser` ajouté au compose de dev) | — |
| — | **Nouveau [MIN]** : clé API du CLI en clair | `cli/…/settings.py:165-171` |
| — | **Nouveaux [INFO]** : vulnérabilités Python non qualifiées ; ce que refuse le garde par défaut ; image `local` avec reasoning jamais scannée | — |

Items : les 14 gardent leur statut (13 conformes) ; aucune régression. Score **97 → 97** ;
MAJ 1 → **0** ; MIN 6 → 6 (2 corrigés, 1 nouveau, 1 re-daté) ; INFO 8 → 7.

---

## Points positifs

- **Le DNS rebinding est fermé par défaut** sur `/api`, sans casser le chemin compose (CI e2e verte)
  ni le Space, avec un retour arrière d'une variable et une doc alignée partout.
- **Configuration mal écrite visible** : une entrée ignorée est nommée au démarrage.
- **Plus aucune vulnérabilité npm en production**, et plus de *critical* qui ferait échouer le gate.
- **Suppressions Trivy revérifiées sur le code**, avec une échéance qui force la revue.
- **Mots de passe des stores** : un mot de passe n'est plus envoyé à une nouvelle adresse sans être
  ressaisi (`CHANGELOG.md:35,67`) (code déprécié, retiré en 0.8.0).
- **Lecture de la configuration centralisée** : `DB_PATH`, embedder et clé Fernet passent par
  `infra/settings.py`, sans changement de comportement.

---

## Verdict partiel : GO

**97/100**, 0 CRIT, 0 MAJ, 6 MIN, 7 INFO → **GO**. Hors code déprécié : 97.

Réserve, inchangée dans sa forme : 8.5.1 conforme **sous réserve du scan Trivy du Release Gate**
(image `local` avec reasoning surtout). S'il échoue : 89, 1 CRIT → NO-GO. À faire avant le tag :
vérifier libxml2 sur le tracker Debian ; lire les artefacts `trivy-*` et `dep-audit-results` du
gate ; décider du cadrage de #361 pour Pillow 13.

**Non vérifié** : `pip-audit` et la gravité des vulnérabilités Python ; Trivy sur ces images ;
l'état de CVE-2026-6653 chez Debian ; la variable `DEPLOYMENT_MODE` du Space ; l'umask réel des
postes qui utilisent le CLI ; l'absence de Ghostscript tirée par poppler-utils.
