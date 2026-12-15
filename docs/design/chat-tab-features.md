# Onglet Chat (0.7.6) — fonctionnalités candidates

Statut : **proposition** (2026-12-14). Point de départ : la base 0.7.5 (Ask local sur un document, #462 ; éditeur d'analyse ; confiance Docling ; pages vérifiées ; serveur MCP). Contrainte : plus de vector store, d'embeddings ni de chunking (décision du 2026-12-02). Tout ce qui suit fonctionne sans index vectoriel.

Conventions : **[NV]** = non vérifié (affirmation d'un éditeur ou d'une source secondaire, ou point que je n'ai pas pu confirmer). Effort : S ≈ quelques jours, M ≈ une à deux semaines, L ≈ plus.

---

## 1. Positionnement

Le Chat de Docling Studio est un **poste de relecture**, pas un chatbot : il répond sur plusieurs documents en lisant leur structure (le plan, puis les sections, puis les éléments), et chaque réponse est un **dossier de preuve** qu'on peut contrôler en un clic — citations vérifiées mot à mot par le serveur et surlignées ligne par ligne sur le PDF, la liste de ce qui a été lu *et de ce qui ne l'a pas été*, et l'état de la matière première (confiance du parsing, OCR, page vérifiée par un humain, table corrigée). PageIndex partage notre pari (pas de vecteurs, navigation dans l'arbre), mais s'arrête à « réponse + page citée » ; il ne sait rien de la qualité de l'extraction sous la réponse, et on ne peut pas la corriger. Studio possède le parse, l'éditeur et la vérification : il est le seul à pouvoir dire « cette réponse repose sur une cellule de tableau OCRisée à 0,64 de confiance, sur une page que personne n'a vérifiée — corrigez-la ici, puis reposez la question ». C'est là qu'on bat PageIndex sur son propre terrain : même absence de vecteurs, mais la preuve, la négative (« non trouvé, et voici ce qui a été lu ») et la boucle de correction en plus — avec un modèle local si on veut.

---

## 2. Ce que Studio a vraiment (base 0.7.5) et qui compte pour le Chat

| Signal / capacité | Où | Ce que le Chat peut en faire |
|---|---|---|
| Plan par document avec coût de lecture (`est_tokens`), préambule, repli par page | `domain/outline_builder.py`, `services/navigation_service.py` | Candidats de lecture ; carte de couverture |
| Sections candidates (feuilles + préambule + texte avant la première sous-section), passages « fil d'Ariane + 400 caractères » | `domain/ask_sections.py` | Unité de classement inter-documents, sans chunk |
| Reranker cross-encoder (Granite) + repli BM25 + préfiltre au-delà de 150 passages | `infra/rankers/cross_encoder.py`, `lexical.py`, `prefilter.py` | Sélection des documents et des sections, au moment de la question, sans index persistant |
| Ordre de lecture fixé par le code, rounds, « READ S4, S12 » du modèle | `domain/ask_ranking.py` | Boucle bornée et explicable, par document |
| Vérification des citations, tolérante (NFKC, guillemets, césures, pipes de tableau) | `domain/quote_location.py`, `services/citation_service.py` | « Vérifié » / « non vérifié » par affirmation |
| Surlignage ligne par ligne depuis la couche texte du PDF | `domain/quote_marks.py` | Surlignage dans le document cité, quel qu'il soit |
| Rejet des citations qui recopient la réponse | `domain/ask_citations.py` (`quotes_itself`) | Pas de fausses preuves |
| Détection de couche texte illisible (chiffrement de police) | `domain/ask_readability.py` | « N sections illisibles exclues » par document |
| Barre de couverture : chaque section dimensionnée par son texte, lue ou non | `domain/source_bar.py`, `features/ask/sectionStrip.ts`, `AskStrip.vue` | Couverture par document, y compris pour « non trouvé » |
| Confiance Docling par page (parse, layout, OCR) et par bloc (moteur local) | `domain/confidence.py`, `features/confidence/` | Badge de fiabilité sur chaque citation |
| Pages vérifiées, empreinte, « modifié depuis » | `domain/page_review.py`, `features/page-review/` | Badge « page vérifiée par un humain » |
| Lecture de l'analyse avec ses éditions sauvegardées, cache par `(analyse, séquence)`, réponse `stale` | `services/ask_document.py`, design 462 §7 | Boucle « corriger puis reposer la question » |
| Grille de tableau éditable, boîtes de cellules conservées | `domain/table_grid.py`, `infra/docling_tables.py` | Tableau rendu comme réponse, cellule citée allumée |
| Image de page avec passage encadré | `services/citation_image_service.py` | Vignette de preuve dans le fil |
| Stylos de surlignage (couleur par numéro de citation) | `features/ask/pens.ts` | Même couleur dans la réponse, la source et le PDF |
| Liens profonds `/analyses/{id}?ref=…&page=N` | design 363 §4.2 | Export sourcé, navigation |
| Fournisseurs : Ollama, Tetra, Claude, OpenAI, Mistral, Gemini, compatibles OpenAI ; niveau `find` sans modèle | CHANGELOG 0.7.5, `infra/llm/` | Chat utilisable sans GPU ; dire où partent les passages |
| `find_documents` = filtre sur le **nom de fichier** seulement | `services/navigation_service.py:80` | Il n'existe aucune sélection de documents par contenu : à construire (§4, F2) |

Ce qui n'existe pas encore : un fil de conversation qui ne soit pas rattaché à une analyse (aujourd'hui `ask_threads.analysis_id UNIQUE`), un pipeline multi-documents, une sélection de documents par contenu, un export de conversation.

---

## 3. Le terrain : concurrents

| Produit | Ce qu'il fait bien | Où il est faible pour la relecture | Source |
|---|---|---|---|
| **PageIndex (Chat / SDK)** | Pas de vecteurs : arbre par document, recherche par raisonnement ; citations par page (local) ou avec boîte de preuve (cloud) ; multi-documents par liste d'ids ; MCP ; lien partagé où les citations restent cliquables [NV] | Local = PDF texte seulement, citations à la page ; boîte de preuve réservée au cloud. Lent et coûteux selon les retours (30–120 s par requête sans cache [NV] ; un appel LLM par nœud à l'indexation). « Document-shaped, not corpus-shaped ». Rien sur la qualité de l'extraction, pas de tableau comme réponse, pas de « non trouvé » documenté, pas de correction. Le 98,7 % FinanceBench vient de leur produit commercial Mafin 2.5 | [README](https://raw.githubusercontent.com/VectifyAI/PageIndex/HEAD/README.md), [pageindex.ai](https://pageindex.ai/), [Product Hunt](https://www.producthunt.com/posts/pageindex-9), [Thoughtworks Radar](https://www.thoughtworks.com/en-br/radar/tools/pageindex), [TDS, coût d'indexation](https://towardsdatascience.com/proxy-pointer-rag-achieving-vectorless-accuracy-at-vector-rag-scale-and-cost/), [revue dev.to](https://dev.to/andrew-ooo/pageindex-review-vectorless-rag-that-hit-987-accuracy-2fm6), [VentureBeat](https://venturebeat.com/infrastructure/this-tree-search-framework-hits-98-7-on-documents-where-vector-search-fails) |
| **NotebookLM** | Citations inline cliquables ; jusqu'à 50 sources ; Data Tables (déc. 2025) exportables vers Sheets, chaque cellule renvoie au texte [NV] | Le PDF est converti en texte : tableaux, figures, formules invisibles dans la réponse ; citations non exportables avec la réponse [NV] ; citations fabriquées signalées par des utilisateurs [NV] | [Android Authority](https://www.androidauthority.com/notebooklm-lacks-crucial-feature-3603778/), [Google FAQ](https://support.google.com/notebooklm/answer/16269187), [Data Tables](https://blog.google/technology/google-labs/notebooklm-data-tables/), [Enterprise DNA](https://enterprisedna.co/resources/blog/practitioner-notebooklm-review) |
| **ChatPDF** | Rapide, simple, numéros de page sur les réponses chiffrées | Mono-document par nature ; citations inconstantes ; dans l'étude Smallpdf, rate la plupart des contradictions plantées [NV, étude d'un concurrent] | [Sider](https://sider.ai/blog/ai-tools/chatpdf-review-is-chatpdf-the-best-pdf-ai-tool), [Smallpdf](https://smallpdf.com/blog/ai-document-accuracy-study) |
| **Humata** | Multi-fichiers, citations à la page | Hallucinations sur clauses juridiques, tableaux, conditions multiples ; ne lit pas les images [NV] | [computertech](https://computertech.co/humata-ai-review), [PDFgear](https://www.pdfgear.com/insights/compare-the-new-bing-chatpdf-humata-and-pdfgear.htm) |
| **Adobe Acrobat AI Assistant** | « PDF Spaces » multi-fichiers (PDF, DOCX, PPTX…), citations avec titre, section, page | Pas de PDF scannés, 600 pages max ; quotas de requêtes ; une revue recommande de revérifier chaque comparaison | [Adobe, multi-documents](https://www.adobe.com/learn/acrobat/web/ai-assistant-multiple-documents), [Adobe citations](https://helpx.adobe.com/bg/acrobat/using/view-citations.html), [Educators Technology](https://www.educatorstechnology.com/2026/10/adobe-acrobat-ai-assistant-review.html) |
| **Claude Projects** | Tout le contexte dans la fenêtre : bon raisonnement transversal ; PDF visuels jusqu'à 100 pages | Au-delà de 100 pages, texte seulement [NV] ; plafond = fenêtre de contexte ; pas de surlignage dans le PDF ni de vérification de citation côté produit | [Anthropic support](https://support.claude.com/en/articles/8241126-what-kinds-of-documents-can-i-upload-to-claude), [fast.io](https://fast.io/resources/claude-pdf-limit/) |
| **ChatGPT Projects** | Grand public, multi-fichiers | Récupération par embeddings ; « visual retrieval » des PDF réservé à Enterprise ; 16 % de citations vers des sections inexistantes dans l'étude Smallpdf [NV] ; plafonds de fichiers mal documentés | [OpenAI community](https://community.openai.com/t/chatgpt-projects-20-file-limit/1064482), [fast.io](https://fast.io/resources/chatgpt-projects-file-size-limit/), [Smallpdf](https://smallpdf.com/blog/ai-document-accuracy-study) |
| **Elicit** | Tableau d'extraction (une ligne par article, une colonne par question), citations à la phrase, export | Une étude 2026 conclut : utilisable avec supervision humaine, prompts à valider ; colonnes peu configurables [NV] | [Elicit](https://elicit.com/solutions/systematic-review), [Research Synthesis Methods 2026](https://www.cambridge.org/core/product/C97DAEC70C3173A260F0B12E729E7250/core-reader), [arXiv 2603.12638](https://arxiv.org/pdf/2603.12638) |
| **Hebbia Matrix** | La référence de la grille : documents en lignes, questions en colonnes, chaque cellule citée ; milliers de documents | Entreprise seulement, prix non publié, courbe d'apprentissage ; cloud | [Contrary Research](https://research.contrary.com/company/hebbia), [G2](https://www.g2.com/products/hebbia), [Hebbia, mars 2026](https://www.hebbia.com/blog/the-disclosure-march-2026) |
| **Harvey (Vault, Review Tables)** | Tables de revue : citation par phrase, « où il a cherché dans le contrat » ; vérification de lignes en masse, drapeaux, assignation ; table marquée périmée quand le Vault change | Juridique seulement, fermé ; réponses saisies à la main sans citation ; chiffres d'exactitude auto-déclarés | [Review tables](https://www.harvey.ai/platform/review-tables), [algorithme refait](https://www.harvey.ai/en-US/blog/rebuilding-harveys-review-algorithm), [aide](https://help.harvey.ai/articles/using-review-tables), [Table Sync](https://www.harvey.ai/blog/review-table-sync) |
| **Docugami** | Documents → faits nommés et adressables (DGML, ouvert en 2026) ; serveur MCP | Racheté par Inveniam (nov. 2026) ; feuille de route produit incertaine [NV] | [TechIntelPro](https://techintelpro.com/news/AI/Agentic-AI/inveniam-acquires-docugami-for-verifiable-document-data), [Dealroom](https://app.dealroom.co/news/feed/docugami-open-sources-dgml-document-tech-so-ai-agents-can-verify-extracted-data) |
| **Reducto** | Parsing avec boîtes par bloc, extraction avec citation page + boîte (+ confiance) par champ | Une API d'extraction, pas un outil de relecture ; pas de chat | [Reducto vs LlamaParse](https://reducto.ai/compare/reducto-vs-llamaparse), [comparatif LlamaIndex](https://www.llamaindex.ai/agents/reducto-vs-llamaextract-grounding-evidence-accuracy-behind-extracted-fields) |
| **LlamaCloud (LlamaParse / Extract)** | Boîtes au mot, à la ligne, à la cellule ; confiance par champ [NV, chiffres de l'éditeur] | Briques pour développeurs ; citations sans boîte en mode Turbo | [LlamaIndex, meilleurs parsers 2026](https://www.llamaindex.ai/agents/best-document-parsing-apis-and-platforms-in-2026) |
| **Unstructured** | Éléments typés avec coordonnées | Brique d'ingestion orientée chunks et vecteurs ; pas d'interface de relecture | [Nutrient](https://www.nutrient.io/blog/best-document-parser-llamaparse-unstructured-reducto.md) |

**Ce que personne ne fait bien pour quelqu'un qui RELIT :**

1. **Le surlignage ne correspond pas à la réponse.** Une évaluation académique (mai 2026) note que les passages surlignés ne correspondent souvent pas à la réponse générée, ce qui renvoie la charge de vérification au chercheur ([arXiv 2605.10125](https://arxiv.org/abs/2605.10125)). Studio vérifie chaque citation côté serveur et ne surligne que des mots trouvés : c'est notre avantage n°1, à montrer.
2. **La négative.** Aucun produit ne documente un « non trouvé » prouvé par ce qui a été lu. Harvey commence à montrer « où il a cherché » [NV] ; c'est le seul.
3. **La qualité de l'extraction sous la réponse.** Tous traitent le texte extrait comme vrai. Personne n'affiche qu'une citation vient d'une zone OCR à faible confiance, et personne ne laisse corriger l'extraction puis reposer la question.
4. **Les tableaux comme preuve.** NotebookLM les perd, Claude les perd au-delà de 100 pages, PageIndex ne les cite pas en tant que tableaux.
5. **Les contradictions entre documents.** Dans l'étude Smallpdf, tous les outils en ratent [NV] ; la meilleure parade n'est pas un détecteur LLM mais une grille qui met les valeurs côte à côte.
6. **Local et souverain.** Hebbia, Harvey, PageIndex Cloud, NotebookLM sont des clouds. Studio tourne sur la machine, avec un modèle local si on veut, et dit quand des passages partent chez un fournisseur.

---

## 4. Fonctionnalités candidates

Chaque fiche : **Ce que voit l'utilisateur** · **Pourquoi pour la relecture** · **Sur quoi ça repose** · **Effort** · **Risque** · **Qui d'autre**.

### Périmètre et sélection

**F1. Barre de périmètre**
- *Voit* : en haut du Chat, des puces de documents (nom, nombre de pages, pastille de couleur du document). « + Ajouter » ouvre la bibliothèque filtrable ; `@` dans la question propose un document ; ✕ exclut. Le périmètre de chaque tour est mémorisé et affiché sur la question.
- *Pourquoi* : un relecteur travaille sur un dossier (« les 5 réponses à l'appel d'offres »), pas sur « tout ».
- *Repose sur* : la bibliothèque (`features/library/`), `GET /api/documents/analysis-overview`, l'analyse active de chaque document.
- *Effort* : S. *Risque* : faible. *Qui d'autre* : NotebookLM (cases à cocher des sources), Acrobat Spaces, PageIndex (liste d'ids).

**F2. Sélection automatique expliquée (« pourquoi ce document »)**
- *Voit* : en mode « Laisser Studio choisir », un bandeau « 3 documents retenus sur 41 » ; chaque document retenu montre la section qui l'a fait choisir (fil d'Ariane, score relatif) ; « voir les écartés » liste les suivants avec leur meilleure section ; un clic ajoute un écarté au périmètre.
- *Pourquoi* : la sélection est la première source d'erreur d'un chat multi-documents, et elle est invisible partout ailleurs.
- *Repose sur* : pas d'index. Au moment de la question, les sections candidates de tous les documents (`domain/ask_sections.py`), BM25 sur l'ensemble puis cross-encoder sur les 150 meilleures (`infra/rankers/prefilter.py`), score du document = meilleur score de section (et l'écart au second). Index des documents en cache par `(analyse, séquence)` comme aujourd'hui (`services/ask_document.py`).
- *Effort* : M. *Risque* : moyen — coût sur une grande bibliothèque (le BM25 sur des milliers de sections est rapide ; charger les index de 200 analyses ne l'est pas : borner à N documents, ou précharger) ; reranker anglais sur documents français (462 §5, §12). À mesurer avant de promettre des chiffres.
- *Qui d'autre* : personne ne l'explique. PageIndex « File System » vise la sélection au niveau corpus [NV].

**F3. Repilotage en cours de conversation**
- *Voit* : sous une réponse, « Exclure ce document », « Reposer sur ce document seulement », « Lire aussi » sur une section candidate non lue de n'importe quel document.
- *Pourquoi* : le relecteur sait souvent mieux que le classement où regarder.
- *Repose sur* : `alsoRead` et `scopeRef` de l'API Ask (462 §8), généralisés à `(document, ref)`.
- *Effort* : S. *Risque* : faible. *Qui d'autre* : Studio Ask (mono-doc) ; personne en multi-doc.

### Preuve et confiance

**F4. Citations vérifiées multi-documents, document repérable**
- *Voit* : la réponse avec ⟦n⟧ ; chaque source dit son document (pastille de couleur du document), sa page, sa section, et **Vérifié** ou non ; survol = la page s'ouvre à droite avec les mots surlignés au stylo de la citation.
- *Pourquoi* : c'est la base ; en multi-doc il faut savoir *de quel* document vient chaque fait.
- *Repose sur* : `verify_citation`, `quote_marks.py`, `pens.ts`, `AskAnswer.vue` / `AskSources.vue`.
- *Effort* : M (le visuel multi-doc et la visionneuse qui change de document). *Risque* : faible. *Qui d'autre* : PageIndex (ligne surlignée [NV]), NotebookLM, Acrobat — sans vérification serveur.

**F5. « Non trouvé » de première classe, par document**
- *Voit* : « Trouvé dans *Offre B* et *Offre D*. Non trouvé dans *Offre A* (5 sections lues sur 27, 14 % du texte) et *Offre C* (illisible : 12 sections à couche texte cassée exclues). » Chaque « non trouvé » porte sa barre de couverture et « Lire plus loin » (round suivant).
- *Pourquoi* : en relecture, l'absence est un résultat (« la clause de pénalité manque chez A »). Encore faut-il savoir si c'est « absent » ou « pas cherché ».
- *Repose sur* : `done.found`, la boucle de rounds, `source_bar.py`, `unreadableSections`.
- *Effort* : S une fois F9 ou le pipeline par document en place. *Risque* : faux négatifs du classement (85 % dans les 3 premières sections sur Qasper, 462 §4) — d'où la couverture affichée et « Lire plus loin ». *Qui d'autre* : personne ; Harvey montre où il a cherché [NV].

**F6. Badges de provenance sur chaque citation**
- *Voit* : à côté de **Vérifié**, des pastilles : « OCR », « confiance 0,64 » (ambre < 0,80, rouge < 0,70, mêmes seuils que le panneau Confiance), « page vérifiée ✓ » ou « modifiée depuis », « tableau — Docling ne mesure pas les tableaux ». En tête de réponse : « 1 des 4 citations repose sur une zone fragile ».
- *Pourquoi* : une citation exacte d'un texte mal extrait reste fausse. Le relecteur doit savoir où regarder en premier.
- *Repose sur* : `domain/confidence.py` (pages ; blocs avec le moteur local), `domain/page_review.py`, le type d'élément de la citation (`label`).
- *Effort* : S–M. *Risque* : la confiance par bloc n'existe qu'avec le moteur local et pour les analyses faites depuis 0.7.5 ; afficher « non mesuré » plutôt que rien. *Qui d'autre* : **personne** (Reducto/LlamaExtract ont une confiance par champ, en API, sans chat [NV]).

**F7. Divergences entre documents**
- *Voit* : dans une réponse en matrice (F9), quand les valeurs citées diffèrent (« 30 jours » / « 45 jours » / « 60 jours fin de mois »), la colonne s'allume et un bandeau dit « 3 valeurs différentes ».
- *Pourquoi* : c'est la contradiction que les outils ratent ; ici on ne la *détecte* pas par un LLM, on la *montre* par alignement.
- *Repose sur* : F9 ; comparaison déterministe des nombres et unités extraits des citations vérifiées (pas du texte du modèle).
- *Effort* : M. *Risque* : normalisation des unités et formulations (« net 30 », « trente jours ») ; rester sur « valeurs différentes, à lire » sans verdict. *Qui d'autre* : Hebbia/Harvey montrent les colonnes, sans signal de divergence documenté [NV].

### Travail sur plusieurs documents

**F8. Réponse synthétique multi-documents**
- *Voit* : une réponse rédigée qui croise les documents (« B et D prévoient… ; A ne le prévoit pas »), chaque fait cité.
- *Pourquoi* : le mode par défaut attendu d'un chat.
- *Repose sur* : `AskService` avec des extraits de plusieurs documents ; plan de chaque document dans le prompt, numéroté `D2·S12`.
- *Effort* : M. *Risque* : élevé avec un petit modèle local — le prompt grossit avec les plans (8 k de contexte visés en 462 §6), confusion entre documents. Mitigation : synthèse construite *à partir* des réponses par document (F9) plutôt qu'en un seul appel.
- *Qui d'autre* : tous.

**F9. Mode matrice : une ligne par document**
- *Voit* : bascule « Par document ». La question devient une colonne ; chaque ligne est un document ; chaque cellule contient la réponse courte, sa citation vérifiée, ses badges (F6), ou « Non trouvé » avec sa couverture (F5). Une deuxième question ajoute une colonne. Clic sur une cellule = PDF à droite, mots surlignés.
- *Pourquoi* : c'est la forme naturelle de la relecture d'un ensemble (offres, rapports annuels, articles). La grille expose ce que la prose cache.
- *Repose sur* : **le pipeline Ask existant, lancé une fois par document** (ranking, lecture, réponse, vérification, couverture). Chaque cellule est un tour mono-document, ce qui marche déjà avec un modèle local de 3–4 B. Exécution séquentielle ou parallélisme borné ; les cellules arrivent en flux.
- *Effort* : M–L. *Risque* : coût et temps linéaires en documents × questions (avec un modèle local à ~2 s le premier mot, 10 documents ≈ 30–60 s par colonne, estimation non mesurée) ; afficher la progression cellule par cellule et permettre l'arrêt. Au niveau `find` (sans modèle), chaque cellule = la section la mieux classée, surlignée : la grille marche sans GPU.
- *Qui d'autre* : Hebbia Matrix, Harvey Review Tables, Elicit, NotebookLM Data Tables — tous cloud, aucun avec couverture négative ni qualité d'extraction.

**F10. Grilles de questions réutilisables (checklists)**
- *Voit* : « Enregistrer comme grille » ; « Appliquer la grille "Conformité AO" » sur un nouvel ensemble ; colonnes pré-remplies.
- *Pourquoi* : la relecture d'appels d'offres, de contrats, de dossiers réglementaires est répétitive.
- *Repose sur* : F9 + stockage d'une liste de questions.
- *Effort* : M. *Risque* : faible techniquement ; risque produit de devenir un outil de workflow. *Qui d'autre* : Harvey (modèles de tables), Elicit (colonnes), Hebbia.

**F11. Rapprochement de chiffres**
- *Voit* : « Le chiffre d'affaires 2025 cité p. 4 (synthèse) et p. 37 (tableau 12) diffèrent : 1 204 M€ / 1 240 M€. »
- *Pourquoi* : la relecture de rapports financiers, c'est d'abord ça.
- *Repose sur* : F7 appliqué à l'intérieur d'un document et entre documents ; tableaux en Markdown (`element_reader.py`), grille (`table_grid.py`).
- *Effort* : L. *Risque* : élevé (repérer « le même chiffre » sans sémantique). *Qui d'autre* : personne de façon générale [NV].

**F12. Ce qui a changé entre deux versions**
- *Voit* : choisir deux documents (v1, v2 d'un contrat) ; une liste de sections alignées par titre : ajoutée, supprimée, modifiée (diff au mot) ; « Pose ta question sur les changements ».
- *Pourquoi* : besoin n°1 en négociation et en suivi réglementaire.
- *Repose sur* : deux plans (`outline_builder.py`), alignement par fil d'Ariane puis par texte ; diff de texte déterministe. Pas de vecteurs.
- *Effort* : L. *Risque* : alignement quand la numérotation bouge ; les sections renumérotées. *Qui d'autre* : outils de redline juridique (Spellbook, Ironclad…) sur Word [NV] ; rien de bon sur PDF parsé.

**F13. Trouver l'équivalent ailleurs**
- *Voit* : on sélectionne un bloc dans un document (la clause de limitation de responsabilité de A) → « Équivalent dans les autres documents » → pour chaque document, la section la plus proche, ouverte côte à côte, ou « rien d'approchant » avec la couverture.
- *Pourquoi* : comparer clause à clause est le geste de base de la relecture de contrats et d'offres.
- *Repose sur* : le texte du bloc sélectionné comme requête du reranker sur les sections des autres documents ; la sélection de bloc existe déjà (« selecting a block first asks inside its section », 0.7.5).
- *Effort* : M. *Risque* : le reranker est entraîné question → passage, pas passage → passage (hors distribution) ; tronqué à 512 tokens. À mesurer sur 20 cas avant de s'engager. *Qui d'autre* : personne en interface chat [NV].

### Tableaux et figures

**F14. Le tableau comme réponse**
- *Voit* : quand la preuve est un tableau, la réponse l'affiche en grille, la cellule citée allumée, avec la vignette de la page à côté ; « Ouvrir dans l'éditeur de tableau ».
- *Pourquoi* : un chiffre hors de son tableau perd son unité, son année, sa note de bas de tableau.
- *Repose sur* : `table_grid.py` (grille, boîtes de cellules), `citation_image_service.py`, `quote_marks.py`.
- *Effort* : M. *Risque* : citer une cellule et non le tableau entier demande que la citation porte la position (ligne, colonne) — localiser la citation dans la grille. *Qui d'autre* : personne dans un chat (NotebookLM et Claude perdent les tableaux, cf. §3).

**F15. La figure comme réponse**
- *Voit* : une figure citée s'affiche recadrée avec sa légende.
- *Pourquoi* : « montre-moi le schéma de raccordement ».
- *Repose sur* : `citation_image_service.py`, élément `picture` + légende. Une figure sans légende n'a pas de mots : on ne peut que la *montrer*, pas la *citer* (462 : « a wordless element takes no handle »).
- *Effort* : S. *Risque* : faible. *Qui d'autre* : PageIndex Cloud (multimodal) [NV].

### Transparence

**F16. Trace de lecture par document, coût et confidentialité**
- *Voit* : sous chaque réponse, une barre par document (sections lues en orange, part du texte), le nombre de rounds, le temps, les tokens envoyés, et « passages envoyés à Anthropic : 6 sections de 2 documents » quand le modèle est hébergé.
- *Pourquoi* : confiance, et obligations de confidentialité (un relecteur juridique doit savoir ce qui a quitté la machine).
- *Repose sur* : `source_bar.py`, `AskStrip.vue`, l'événement `sources`, `askRemote` de `/api/health`.
- *Effort* : S. *Risque* : faible. *Qui d'autre* : personne au niveau « ce qui est parti chez qui ».

### Flux de relecture

**F17. Épingler un extrait, l'annoter**
- *Voit* : **Épingler** sur une citation (ou un bloc du document) → panneau « Carnet » : extrait, document, page, statut (OK / à vérifier / problème), une note.
- *Pourquoi* : la relecture produit des constats, pas des conversations.
- *Repose sur* : citations (ref, page, bbox), nouveau stockage simple.
- *Effort* : M. *Risque* : glissement vers un outil d'annotation complet ; garder trois statuts et une note. *Qui d'autre* : Harvey (drapeaux de cellules), NotebookLM (notes).

**F18. Export d'une note sourcée**
- *Voit* : « Exporter » → Markdown (réponse, citations exactes, statut vérifié, badges, lien profond `/analyses/{id}?ref=…&page=N` par citation) ; CSV de la matrice avec une colonne source par cellule.
- *Pourquoi* : la note de relecture part dans un mail, un ticket, un rapport. NotebookLM ne sait pas exporter avec ses citations [NV].
- *Repose sur* : contenu stocké des tours (`citations_json`), liens profonds existants.
- *Effort* : S. *Risque* : liens profonds inutilisables hors du réseau de l'instance — mettre aussi page + citation en clair. *Qui d'autre* : Harvey (export avec extraits), Elicit (export de table).

**F19. Corriger sous la réponse**
- *Voit* : une citation porte « confiance 0,64 » ; le relecteur ouvre le tableau depuis la citation, voit que Docling a fusionné deux colonnes, corrige la cellule, sauvegarde ; la réponse passe à « modifiée depuis » avec « Reposer la question » ; la nouvelle réponse cite la valeur corrigée, vérifiée.
- *Pourquoi* : c'est la seule boucle qui rend une réponse *juste* au lieu de seulement *sourcée*. Aucun concurrent ne possède à la fois l'extraction, l'éditeur et le chat.
- *Repose sur* : l'éditeur d'analyse, l'édition de tableau (#461), Ask lit les éditions sauvegardées (`ask_document.py`), `appliedSequence` / `stale` (462 §7–8), « modifié depuis » des pages vérifiées.
- *Effort* : S–M (tout existe ; il manque le lien direct depuis la citation vers l'éditeur et le bouton « reposer »). *Risque* : faible. *Qui d'autre* : **personne**.

**F20. Marquer la page vérifiée depuis la preuve**
- *Voit* : dans la visionneuse ouverte par une citation, le bouton « Page vérifiée » ; le badge de la citation passe à ✓.
- *Pourquoi* : la relecture avance en même temps que la conversation.
- *Repose sur* : `page-review` existant.
- *Effort* : S. *Risque* : faible. *Qui d'autre* : Harvey (vérification de lignes) [NV].

### Lecture

**F21. Clavier d'abord**
- *Voit* : `j`/`k` citation suivante/précédente (le PDF suit), `o` ouvrir dans le document, `p` épingler, `x` exclure le document, `@` choisir un document, `/` focaliser la question, `?` l'aide.
- *Pourquoi* : une relecture, c'est des centaines de vérifications ; la souris coûte.
- *Repose sur* : rien de neuf côté serveur.
- *Effort* : S. *Risque* : conflits avec les raccourcis existants de l'éditeur. *Qui d'autre* : personne de notable [NV].

**F22. Disposition chat | document, la preuve toujours visible**
- *Voit* : le fil à gauche, la visionneuse à droite qui change de document au survol d'une citation, onglets des documents ouverts ; rien par-dessus le PDF (cf. règle « nothing over the document »).
- *Pourquoi* : vérifier sans perdre le fil.
- *Repose sur* : la scène de lecture (`AnalysisWorkspace.vue`, `ui/readMode.ts`, `highlightIds`).
- *Effort* : M. *Risque* : réutiliser la scène hors de la page d'analyse (chargement du PDF par plages, #401). *Qui d'autre* : PageIndex (« source document opens beside your chat » [NV]), Acrobat.

### Divers

**F23. Questions de départ tirées de l'ensemble**
- *Voit* : avant la première question, 3 suggestions construites sur le périmètre : « Comparer les tableaux "Prix" des 4 offres », « Délais de paiement dans chaque document ».
- *Repose sur* : `features/ask/starters.ts` (titres, pages de tableaux), étendu aux titres communs à plusieurs documents.
- *Effort* : S. *Risque* : faible. *Qui d'autre* : NotebookLM.

**F24. Fils de conversation par dossier**
- *Voit* : la liste des conversations du Chat, chacune avec son périmètre ; reprise après rechargement.
- *Repose sur* : nouvelle table `chat_threads` (périmètre = liste d'analyses), messages au format Ask.
- *Effort* : S–M. *Risque* : une analyse supprimée sous un fil (afficher « document retiré »). *Qui d'autre* : tous.

**F25. Carte des plans côte à côte**
- *Voit* : les plans des documents du périmètre en colonnes, titres semblables alignés, sections lues allumées.
- *Pourquoi* : voir la structure commune d'un ensemble (rapports d'une même série).
- *Repose sur* : `outline_builder.py`, alignement de titres.
- *Effort* : M. *Risque* : alignement lexical approximatif. *Qui d'autre* : personne [NV].

---

## 5. Classement

### À livrer en 0.7.6 — un premier onglet Chat, pas une plateforme

| # | Fonctionnalité | Pourquoi elle entre | Effort |
|---|---|---|---|
| 1 | **F1 + F3** Périmètre explicite et repilotage | Sans périmètre clair, rien d'autre n'est lisible | S |
| 2 | **F9 + F5** Mode matrice (une ligne par document) avec « non trouvé » prouvé | Le cœur : réutilise le pipeline Ask par document, donc robuste avec un modèle local ; marche aussi au niveau `find` ; c'est la démo | M–L |
| 3 | **F4 + F22** Citations vérifiées multi-documents, visionneuse à droite | La base de la confiance, et la scène existe déjà | M |
| 4 | **F6** Badges de provenance (OCR, confiance, page vérifiée, tableau non mesuré) | Unique, et peu cher : tout est déjà calculé | S–M |
| 5 | **F19** Corriger sous la réponse | Unique, presque tout existe ; c'est l'argument « on possède le parse » | S–M |
| 6 | **F16** Trace par document, coût et ce qui est parti chez quel fournisseur | Petit, et répond à la question de confidentialité avant qu'on la pose | S |
| 7 | **F2** Sélection automatique expliquée — *version bornée* | Promis par l'ambition ; livrer borné (ex. 50 documents max, sinon demander un périmètre) et afficher « pourquoi » dès le premier jour | M |

Ordre de construction conseillé : 1 → 3 → 2 (au niveau `find` d'abord, puis `answer`) → 6 → 4 → 5 → 7. Si le temps manque, 7 glisse : le périmètre manuel suffit pour une première version honnête.

Hors 0.7.6 mais requis pour que le reste tienne : **F24** minimal (un fil par session de Chat, stocké) — sans lui on perd la matrice au rechargement. **F8** (synthèse en prose) est livrée seulement comme *phrase de tête construite à partir des cellules* de la matrice, pas comme un appel LLM sur tous les extraits.

### Vague suivante (0.8.x)

- **F14** Tableau comme réponse (cellule allumée) — fort, mais localiser la citation dans la grille demande un vrai travail.
- **F7** Divergences dans la matrice — dès que la matrice a des utilisateurs.
- **F17 + F18** Carnet épinglé et export sourcé (Markdown, CSV) — F18 seul pourrait remonter en 0.7.6 s'il reste une semaine : il est S.
- **F13** Trouver l'équivalent — après mesure du reranker en passage → passage.
- **F10** Grilles réutilisables.
- **F21** Clavier ; **F20** page vérifiée depuis la preuve ; **F23** questions de départ ; **F15** figures.
- **F8** synthèse multi-documents par un seul appel, quand un modèle par défaut à grand contexte sera choisi.

### Rejetées (et pourquoi)

| Idée | Raison |
|---|---|
| Recherche sémantique par embeddings sur la bibliothèque | Contraire à la décision du 2026-12-02 ; la sélection passe par le reranker au moment de la question (F2) |
| Agent libre qui choisit ses outils et ses étapes | 462 l'exclut volontairement : ordre de lecture fixé par le code, résistance à l'injection par les documents ; un agent libre existe déjà côté MCP pour qui le veut |
| Détecteur de contradictions par LLM sur tout le corpus | Coût, faux positifs, et les études montrent que les outils les ratent ; F7 (montrer les valeurs côte à côte) est plus honnête |
| **F11** Rapprochement de chiffres généralisé | Trop ouvert pour l'instant ; F7 en couvre la partie utile |
| **F12** Diff de versions | Vraie valeur, mais c'est un produit en soi (alignement, renumérotation) ; à concevoir à part |
| **F25** Carte des plans alignés | Joli, peu actionnable pour la relecture |
| Résumés audio, cartes mentales, podcasts | Rien à voir avec la relecture |
| Recherche web dans les réponses | Mélange les preuves ; le Chat répond sur les documents, rien d'autre |
| Lecture purement visuelle des pages sans texte (à la PageIndex Cloud) | Studio a fait le choix d'un parse inspectable et corrigeable ; c'est notre différence, pas un manque |
| Liens publics de partage, revue multi-utilisateurs | Pas de comptes ni d'authentification fine ; l'instance écoute sur 127.0.0.1 par défaut |
| Résumé automatique de chaque document à l'import | Coût LLM à l'indexation, exactement la critique faite à PageIndex |
| Playbooks juridiques (« cette clause est-elle acceptable ? ») | Métier, pas document ; laisse aux outils verticaux |

---

## 6. Fonctionnalités signature — scripts de démo

### A. « La grille qui avoue ses trous » (F9 + F5 + F6)

1. Bibliothèque : quatre réponses à un appel d'offres (PDF, dont une scannée). Onglet **Chat**, périmètre : les quatre.
2. Bascule **Par document**. Question : « Quel est le délai de paiement proposé ? »
3. Les cellules se remplissent une à une, chacune avec sa barre de lecture qui s'allume. *Offre A* : « 30 jours » ⟦1⟧ **Vérifié**. *Offre B* : « 45 jours fin de mois » ⟦2⟧ **Vérifié**. *Offre C* : « 60 jours » ⟦3⟧ **Vérifié** · pastille rouge **OCR · 0,64**. *Offre D* : **Non trouvé** — « 5 sections lues sur 31, 12 % du texte » — **Lire plus loin**.
4. Clic sur ⟦3⟧ : la page scannée s'ouvre à droite, la ligne surlignée en jaune. Clic sur **Lire plus loin** pour D : le round 2 trouve « paiement à 90 jours » en annexe.
5. Phrase à dire : « Quatre documents, quatre réponses, chacune prouvée — et quand ce n'est pas trouvé, on vous montre ce qui a été lu. Personne d'autre ne fait la dernière partie. »

### B. « Corriger sous la réponse » (F19 + F14 en vignette + F6)

1. Sur un rapport annuel : « Quel est le résultat net 2025 ? » → « 124 M€ » ⟦1⟧, cité depuis un tableau ; badge **tableau — confiance non mesurée** ; la vignette montre que Docling a décalé une colonne (le chiffre lu est celui de 2024).
2. **Ouvrir dans l'éditeur de tableau** depuis la citation : crop à gauche, grille à droite ; corriger la cellule, Enregistrer.
3. De retour dans le Chat, la réponse porte **Modifiée depuis** et **Reposer la question**. Nouvelle réponse : « 131 M€ » ⟦1⟧ **Vérifié**, sur la cellule corrigée.
4. Phrase : « Les autres outils citent l'erreur avec assurance. Ici, on voit pourquoi elle existe, on la corrige, et la réponse suit. »

### C. « Rien n'est parti sans que vous le sachiez » (F2 + F16), pour un public sensible

1. Modèle local (Tetra, Qwen3-4B, sans GPU dédié). Mode **Laisser Studio choisir** sur 40 documents : « Quelles pénalités de retard sont prévues ? »
2. Bandeau : « 3 documents retenus sur 40 », chacun avec la section qui l'a fait choisir ; **voir les écartés** montre le 4ᵉ, ajouté d'un clic.
3. Sous la réponse : barres de lecture par document, « 7 sections lues, 2 rounds, 9 s, aucun passage envoyé hors de la machine ». On bascule sur Claude : la ligne devient « 7 sections envoyées à Anthropic ».
4. Phrase : « Même pari que PageIndex — pas de vecteurs — mais en local, et en vous disant ce qui a été choisi, lu, et envoyé. »

---

## 7. Points ouverts et non vérifiés

- **Coût de F2 sur une grande bibliothèque** : non mesuré. Charger et indexer des dizaines d'analyses à la question est le vrai coût, pas le BM25. Mesurer sur 50 et 200 documents avant de fixer la borne.
- **Reranker en français et en passage → passage** : déjà ouvert en 462 §12 ; F2 et F13 en dépendent.
- **Temps de remplissage de la matrice** avec un modèle local : estimé, pas mesuré.
- **Format de stockage** : un fil de Chat référence plusieurs analyses ; le schéma `ask_threads` actuel est unique par analyse. À concevoir (design dédié).
- Les affirmations concurrentes marquées [NV] viennent de pages d'éditeurs ou de sources secondaires ; l'étude Smallpdf est conduite par un concurrent de ChatPDF ; le fil Hacker News sur PageIndex n'a été lu qu'à travers des résumés.
