# Reprise : refonte de l'éditeur d'analyse (design « Studio »)

> Note de passation, à supprimer avant le merge.

## Liens

| Quoi | Où |
| --- | --- |
| Design de référence (artboard **Studio**) | <https://claude.ai/artifact/5ne44Vpv486M4bpRedKUTf#artboard-Studio> |
| Branche | `feat/analysis-editor-studio-layout` (même contenu que `claude/nifty-turing-fmn3wo`) |
| Commit de la refonte | `3a25bff` feat(analysis-editor): page-first editor with a block bar and drawers |
| Base | `release/0.8.0` (`bea0a94`) |
| Pull request | Aucune ouverte |

Le canevas de design contient aussi les artboards « Main » et « Today ». La refonte suit **Studio**, la variante qui reprend la DA de Docling Studio.

## Ce qui change pour l'utilisateur

- **Les pages PDF au centre.** Toutes les pages défilent l'une sous l'autre ; seules celles proches de la vue sont dessinées. Zoom de 50 à 200 % (90 % par défaut, 100 % = taille réelle), centré sur le milieu de la vue.
- **L'arbre et la page liés.** Le survol d'un bloc éclaire sa ligne dans l'arbre et affiche son type ; le survol d'une ligne éclaire son bloc. Une sélection faite sur la page déplie et fait défiler l'arbre ; une sélection faite dans l'arbre fait défiler la page jusqu'au bloc.
- **Des transitions.** Les tiroirs glissent et la page se décale en douceur ; la barre du bloc, les voiles et les pages apparaissent en fondu. Tout est coupé avec « réduire les animations ».
- **Une barre d'actions sur le bloc sélectionné.** Elle contient le niveau de titre, Modifier le texte (popover), Déplacer, Supprimer, Détails et Fermer.
- **Une sélection multiple.** Maj ou Ctrl/Cmd + clic sélectionne plusieurs blocs. La barre affiche alors « N sélectionnés », Fusionner et Supprimer N.
- **Le tiroir Structure, à gauche.** Il contient l'arbre, un mode Sélection (une case par ligne), Tout replier/déplier, les cibles de déplacement (Avant, Après, Dans la section) et la légende Calques (nombre d'éléments par type).
- **Le tiroir Historique, à droite.** Les modifications enregistrées, avec Annuler ou Réappliquer.
- **Un seul en-tête.** De gauche à droite :
  - Édition, l'identifiant, la date et le titre ;
  - le statut (« N modifications non enregistrées »), Annuler, Rétablir et Historique ;
  - Télécharger et Voir l'analyse ;
  - Annuler les modifications et Enregistrer.
- **Une barre en bas.** Page ou Markdown, page en vue, pages précédente et suivante, zoom, Cadres (toutes les boîtes, couleur par type) et Ordre (numéros d'ordre de lecture).
- **Des marques d'édition.** Un point ambre signale un élément modifié. Les blocs supprimés ou fusionnés restent sous un voile « Supprimé » ou « Fusionné » jusqu'à l'enregistrement.
- **Des raccourcis clavier.**
  - Échap annule le déplacement, puis vide la sélection, puis ferme le tiroir.
  - Ctrl/Cmd+Z annule et Ctrl/Cmd+Maj+Z rétablit, sauf pendant la saisie dans un champ.
- **Ce qui disparaît.**
  - Le panneau de propriétés.
  - Le bouton Aperçu manuel. L'aperçu automatique, lui, continue.
  - La case de section qui sélectionnait tous ses descendants.

Le backend ne change pas : aucune différence dans `document-parser/` entre `v0.7.4` et la branche.

## Fichiers

**Nouveaux** (`frontend/src/features/analysis-editor/`)

| Fichier | Rôle |
| --- | --- |
| `editorView.ts` (+ `editorView.test.ts`) | Logique pure : zoom, taille de page, colonne de pages (position de chaque page, page sous la vue, pages à dessiner, défilement vers un bloc), bbox en pixels, marge de 3 px, placement de la barre, éléments modifiés, voiles, comptage par type |
| `ui/hoverLink.ts` | Survol partagé entre la page et l'arbre |
| `ui/EditorPageView.vue` | Une page de la colonne : un bouton par boîte d'élément, étiquette de type au survol, voiles, numéros d'ordre, points ambre |
| `ui/BlockBar.vue` | Barre d'actions du bloc, popover texte, popover détails |
| `ui/StructureDrawer.vue`, `ui/StructureRow.vue` | Tiroir Structure, arbre récursif, mode Sélection, cibles de déplacement |
| `ui/HistoryDrawer.vue` | Tiroir Historique (remplace `AnalysisEditHistoryPanel.vue`) |
| `ui/AnalysisEditorToolbar.vue` | Actions d'en-tête : statut, annuler et rétablir, historique, enregistrer et abandonner |
| `ui/elementLabels.ts` | Libellés des types d'éléments et extraits de texte |

**Réécrits** : `ui/AnalysisEditor.vue`, `ui/EditorBanners.vue`, `ui/AnalysisEditor.a11y.test.ts`, `pages/AnalysisDetailPage.vue`.

**Supprimés** : `ui/ElementEditPanel.vue`, `ui/EditableStructureNode.vue`, `ui/AnalysisEditHistoryPanel.vue`, `ui/editorButton.css`.

**Retouchés** :
- `store.ts` : `pendingCommands` est exporté.
- `features/document/index.ts` : `PageRaster` et `usePdfDocument` sont exportés par le barrel.
- `shared/i18n.ts` : nouvelles clés FR et EN, 17 clés devenues inutiles supprimées.

**Tests e2e et scripts** :
- `e2e/ui/.../analysis-editor.feature` : ouvre le tiroir Structure, puis le popover texte, et active le mode Sélection avant les cases.
- `frontend/scripts/record-analysis-editor*.mjs` : mêmes sélecteurs.

**Docs** : `docs/analysis-editor.md`, `docs/user-guide.md`, `docs/bbox-pipeline.md`, la liste des composants dans `docs/design/analysis-editor.md`, et `CHANGELOG.md` (`[Unreleased]`).

## Choix et écarts par rapport au design

| Sujet | Choix | Raison |
| --- | --- | --- |
| Niveau de titre | `<select>` natif | Accessible au clavier, et le `select()` de Karate fonctionne |
| Fusion | Bouton Fusionner direct, sans popover d'aperçu | Un aperçu calculé côté client pourrait différer de la règle du serveur (trait d'union en fin de ligne) |
| « Restaurer / texte extrait » dans le popover texte | Pas fait | L'API ne renvoie que le texte enregistré, pas le texte Docling d'origine |
| Voiles Supprimé / Fusionné | Seulement pour les modifications en attente | Une suppression enregistrée n'a plus de bbox dans le résultat |
| Sélection multiple | Tous les types d'éléments ; la fusion reste limitée au texte ou au paragraphe d'un même type | `deleteElements` côté serveur accepte tout élément non racine |
| Tiroirs | Dans le flux, la page se décale ; en surimpression sous 960 px | En surimpression, ils masquaient une partie de la page |
| Cadres des blocs | Agrandis de 3 px | Les bbox Docling collent au texte (le cadre barrait les lettres). Le décalage vers le bas sur certains textes vient des données : les tableaux tombent juste |
| « Ouvrir le document » et le lien retour | Masqués en mode édition | Un seul en-tête, comme dans le design |
| Sélection au chargement | Vidée | La page s'ouvre sans bloc sélectionné |
| Onglet Markdown | Affiché seulement une fois l'éditeur chargé | Anomalie trouvée par Karate : le bloc vide passait le `waitFor` trop tôt |

## Vérifications faites

| Contrôle | Résultat |
| --- | --- |
| `npm run lint`, `format:check`, `type-check`, `build` | OK |
| `npm run test:run` | 71 fichiers, 554 tests OK, dont `editorView.test.ts` (16) et `AnalysisEditor.a11y.test.ts` (13 : colonne de pages, survol lié, section dépliée par une sélection, axe avec chaque tiroir ouvert, annulation dans l'historique, enregistrement refusé, sélection et voile de fusion, mode Sélection, niveau de titre, numéros d'ordre, Markdown pendant le chargement, Échap, Ctrl+Z) |
| Karate `AnalysisEditorRunner` | 4/4 scénarios, contre l'image `0.7.4-local` (avec `RATE_LIMIT_RPM=0`) et le front Vite de la branche |
| Captures visuelles | Thèmes clair et sombre à 1440×900 |

**Pas vérifié**
- La CI GitHub : aucune PR, aucun check sur le commit.
- Les suites Karate complètes (`UIRunner`) : seul le runner de l'éditeur a tourné.
- Firefox et Safari, et les écrans sous 1280 px.
- Un vrai lecteur d'écran : seulement axe-core sous jsdom.
- Les scripts `record-analysis-editor*.mjs` : sélecteurs mis à jour mais pas exécutés.
- Karate après le passage au défilement continu : le scénario n'utilise ni la pagination ni la fermeture des tiroirs, mais il n'a pas été relancé.
- Les transitions et le défilement fluide à l'œil : vérifiés par l'état du DOM, le panneau navigateur étant masqué pendant les essais.

## Reprendre en local

```bash
git fetch origin feat/analysis-editor-studio-layout
```

```bash
git checkout feat/analysis-editor-studio-layout
```

**Option rapide** : le backend publié en 0.7.4 (code identique) et Vite pour le front.

```bash
docker run -d --name ds-editor -p 3001:3000 -e RATE_LIMIT_RPM=0 ghcr.io/scub-france/docling-studio:0.7.4-local
```

```bash
cd frontend && npm ci
```

```bash
VITE_API_PROXY_TARGET=http://localhost:3001 npm run dev
```

Ouvre <http://localhost:3000>, importe un PDF, lance une analyse, ouvre le résultat, puis clique sur **Modifier l'analyse**.

**Tout en Docker depuis la branche**

```bash
docker compose up --build
```

**Tests de l'éditeur**

```bash
cd frontend && npm run test:run -- src/features/analysis-editor
```

```bash
mvn test -f e2e/ui/pom.xml -Dtest=AnalysisEditorRunner -DbaseUrl=http://localhost:3001 -DuiBaseUrl=http://localhost:3000
```

Le run Karate demande les PDF de test (`e2e/generate-test-data.py`, voir `e2e/ui/README.md`) et un backend sans limite de débit. Avec la limite par défaut (100 requêtes/min), des erreurs 429 font échouer le scénario de restauration de brouillon.

## Points ouverts

- **Restaurer le texte extrait** : demande que l'API expose le texte d'origine de l'élément.
- **Aperçu de fusion** : à faire côté serveur, via `POST …/analysis-edits/preview`, si on veut le popover du design.
- **Barre ancrée** : elle se place au-dessus du bloc et peut cacher la ligne précédente. C'est voulu par le design, à valider à l'usage.
- **Cette note** : à supprimer avant d'ouvrir la PR.
