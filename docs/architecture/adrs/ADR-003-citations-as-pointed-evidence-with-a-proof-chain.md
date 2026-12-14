# ADR-003: A citation is pointed evidence the server materialises, trusted through a proof chain of three links, and anchored to the text it read

**Date**: 2026-12-14
**Status**: Proposed
**Deciders**: Pier-Jean Malandrino

## Context

Chat (0.7.6, epic [#483](https://github.com/scub-france/Docling-Studio/issues/483)) is meant as a reviewing bench, not a chatbot: an answer across documents is worth what its citations are worth, and the reader must see which ones to check. Ask (0.7.5) gives a citation one boolean, `verified`: the model writes `[E7: "the words it relies on"]`, the server looks the words up, and the source says **Verified** when they are found. Three things are wrong with that for Chat (design [`docs/design/chat-tab.md`](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/chat-tab.md) §0, defects 3 and 4):

- **The quote on screen is the model's string**, equal to the document only up to normalisation, and shown even when it was not found.
- **"Found" is not "supports".** It does not say whether the passage backs the sentence that cites it, nor whether the text under the passage is a faithful reading of the page.
- **A stored citation cannot be re-checked.** Ask marks a whole answer stale on any saved edit of its analysis (`is_stale`, one sequence per analysis), does not see a re-analysis at all, and keeps no hash of the passage to compare.

What was measured, and constrains the choice (design §4.2, from the Ask fine-tuning experiment: 300 Qasper rows, about 880 tokens of passages under handles, one JSON object back):

| Model | Verdict right | Handle right |
|---|---|---|
| granite4.1:3b, Ollama, reply constrained to a JSON schema | 77.0 % | 55.0 % |
| qwen3:4b, same | 77.3 % | 62.5 % |
| Qwen3.5-0.8B fine-tuned | 81–84 % | 75–77 % |
| Haiku | 85.0 % | 75.0 % |

A local 3–4 B model names the right element a little more than half the time, **with its output already constrained to a schema**. A constraint guarantees a well-formed pointer, not a right one. Ask's quote lookup also repairs a known failure: the right words under the wrong handle are looked for in the other sections read.

What the field does (design §4.3, checked on 2026-12-14): Anthropic's Citations API has the model cite blocks and extracts the cited text itself, so pointers are valid by construction; "deterministic quoting" does the same and its author notes the model can still pick an irrelevant, verbatim quote. A valid pointer is not a right one: in generative search engines 74.5 % of citations supported their sentence; NLI checkers agree with humans 85.1 % of the time on citation recall and 77.6 % on precision (ALCE); MiniCheck, a 770 M grounding model, reaches GPT-4 accuracy on grounding, at the price of a model to ship. A relevance reranker is trained on question → passage, not claim → evidence, and nothing found validates one as an entailment check. The W3C annotation model re-anchors a quote by its text; no chat-over-documents product found binds a citation to a parse version and an edit sequence. None shows how reliable the extraction under a quote is; Studio holds that: Docling's confidence per page and per block, the pages a reader verified, the elements a reader corrected.

## Decision

A citation answers three questions, which fail independently, each with its own status computed by a pure domain function. "Uncertain" is defined from them, and every check only ever raises a doubt: nothing is ever called "supported".

### Link 1: the passage, pointed by the model and materialised by the server

The model's contract is Ask's, unchanged: a handle and, optionally, a few words. What the server does with it changes (`domain/evidence.py`, `domain/sentences.py`): it finds the passage in the document of the handle and shows **the document's own characters**, cut to the sentence or the table row that matters. The model's string is never shown as a quote.

| The model gave | `proof.passage.anchoring` |
|---|---|
| a handle and words the element holds | `exact` |
| words found in another passage read of the same document | `relocated`: that passage is cited |
| a handle and no words | `selected`: the sentence of the element closest to the answer's sentence |
| words the document does not hold | `mismatch`: the pointed passage is shown; the words are kept with the turn for audit and never sent |

Where the words are held, `proof.passage.pointed` gives their place in the text shown, so the client marks them without ever receiving what the model wrote.

### Link 2: the relation between the sentence and its passage

- **The figures check, always on** (`domain/figures.py`): every number of the sentence is looked for, by value, in the elements it cites, in English and in French: `match`, `mismatch` with the missing figures, `unchecked` when the figure may still be right (rounded, a total or a difference of two figures, cited by the sentence next to it), `none`. It catches what a relevance model cannot: 30 days against 60.
- **The relation by rank, off by default** (`CHAT_PROOF_RELATES`, `judge_relates`): the sentence is given to the section ranker as a question over the passages read; the cited passage is judged by where it stands among them, not by its score. `weak` names the passage that came first. It runs after the answer, within 4 seconds, and reads `unmeasured` with the lexical ranker or among fewer than four passages. It ships off until a bench passes a rule fixed beforehand: AUROC ≥ 0.75 separating evidence from non-evidence, and a `weak` flag right at least half the time, in English and no worse than 5 points below in French. If it fails, it is removed, not tuned in production.

The answer is cut into its sentences (`domain/claims.py`); a sentence that cites nothing is counted and shown as the model's own wording.

### Link 3: the extraction under the passage

`domain/extraction.py`, first rule that applies: `checked` (the page is marked verified and not modified since), `corrected` (a saved edit changed the element), `fragile` (a page score, `ocr`, `parse` or `layout`, or the block's score is under 0.8, Docling's own boundary of a good page), `unmeasured` (no score), `sound`. A table carries `table_not_measured`, words outside the PDF's text layer `not_in_text_layer`; neither makes a citation uncertain. The signals are read once per document of a turn, with no model.

### Uncertain, defined

A citation is `uncertain` when one of five reasons holds, each naming its link (`judge_certainty`): `words_not_in_document` (link 1), `figure_mismatch` and `weak_relation` (link 2), `fragile_extraction` (link 3), `changed_since` (the anchor, below). Otherwise it is `solid`. Links 1 and 3 are known when the citation is sent; link 2 when the answer is whole (`proof.updated`), so a citation can turn uncertain at the end of a turn and never the other way round.

### Durable anchors

Each stored citation keeps the analysis it read, the saved-edit sequence it read at, the element, the hash of the element's text, the quote shown and its marks on the page. The PDF never changes for a document, so a clipping stays drawable after any edit or re-analysis.

- **On every read** of a conversation, each citation says where it stands (`judge_anchor`), from the current analysis of each cited document and its last saved edit, read in a fixed number of queries with no document loaded: `current`, `edited`, `superseded`, `gone`. Only `gone` makes a citation uncertain.
- **On demand**, `POST /api/chat/turns/{id}/recheck` loads the current analysis of each cited document and looks for each passage again (`domain/recheck.py`): `unchanged`, `moved` (with where), `changed` (uncertain, `changed_since`). The result is stored with what it was computed against and shown again until the document moves.
- **A citation is never repointed.** It keeps the quote its turn read; `moved` and `changed` are said, not applied.

## Consequences

### Positive

- No invented quote reaches the screen, by construction: every quote is the document's text.
- The repair of the commonest small-model error is kept (`relocated`), and a handle without words, the cheapest thing a small model can write, gives a sensible sentence instead of a passage's opening.
- The reader sees which citations to check and why, link by link, with a label and a key for every reason.
- Link 3 is what only a product that owns the parse can show, and it closes a loop: open the passage in the editor, correct it, and the old answer says "document edited since" and can be re-checked.
- No new model, no change to the `ChatModel` port, no extra output tokens: links 1 and 3 and the figures check are string and table work on what the turn already read.

### Negative

- **A valid pointer to the wrong element still passes link 1.** A handle without words that names the wrong element shows a real passage of the wrong element; links 2 and 3 are what can catch it, and link 2 is only the figures check by default.
- **The figures check has blind spots, and they cost false alarms.** A count the model made itself ("the 2 documents"), a converted unit (months for years, a fraction for a percent) and a value computed otherwise than a sum or a difference read as `mismatch`; a number written in words in the sentence is not read; the same number in another role (30 days for 30 %) reads `match`. Words that are as often something else ("may", "one", "second", "un", "mai") and a month with no day or year never make a figure match; they leave it `unchecked`. Its precision has not been measured yet.
- **The relation signal is off.** By default, nothing judges whether a passage backs a sentence in meaning. When on, it uses a reranker trained on English for relevance, an unvalidated use.
- **Link 3 is coarse.** OCR is known per page, not per element; block scores exist with the local engine only; analyses made before 0.7.5 have no scores at all (`unmeasured`).
- The quote shown is a full sentence of the document, not the few words the model chose: longer to read, and the words are marked inside it.
- Two citation models live in the product until 0.8.0: Ask keeps quote-then-verify.
- The bench meant to measure this design (evidence precision of each contract, the validity of the relation signal, the precision of the figures check: design §12.5) had not run when this ADR was proposed: it is preregistered in `experiments/chat-bench/` (`PREREGISTRATION.md`), and only its dry run has been run. The Karate scenarios covering it were written but not run; pytest and Vitest, golden fixtures included, were.

### Neutral

- What a model wrote that the document does not hold is stored with the turn (for audit), never sent over the wire.
- Anchors add two values to what a citation already held (the saved-edit sequence and the hash of the passage), and the turn a column for its re-checks (`recheck_json`).

## Alternatives Considered

### Alternative 1: Ask's contract, quote then verify

- **Pros**: exists; the words a model chose are shown.
- **Cons**: the quote on screen is the model's string; a quote not found is still shown; one boolean; no re-check.
- **Why rejected**: it cannot promise that what the reader reads is in the document.

### Alternative 2: pointer only, with sentence ids in the context (`[E7.2]`), no words

- **Pros**: the model cannot write a quote at all; the pointer is valid by construction (the "deterministic quoting" pattern).
- **Cons**: a 3–4 B model names the right *element* 55–62 % of the time under a schema; asking it to choose among three to five times more targets will not raise that. Without words the server can no longer repair a wrong handle: a repairable error becomes a wrong citation that looks valid.
- **Why rejected**: on the models Studio runs, the words are what makes a wrong handle visible and fixable. Kept as an arm of the bench, revisited only if it beats pointed evidence by 5 points of evidence precision on both local models.

### Alternative 3: constrain the answer with a grammar or a JSON schema

- **Pros**: a malformed marker becomes impossible.
- **Cons**: the `ChatModel` port has no parameter for it; whether Ollama or Tetra take a raw grammar was not verified (Ollama's JSON-schema `format` is documented); a JSON answer cannot interleave prose and citations as a stream, the incompatibility Anthropic documents for its own API; the grammars measured in this repository constrain a closed set of answers, not prose. A grammar fixes malformed markers, which the lenient parser already absorbs, not wrong ones, which are the real failure.
- **Why rejected**: it fixes the failure that does not matter. A bench arm; it earns a port change only if marker failures exceed 5 % of answers.

### Alternative 4: no markers from the model; the server attributes each sentence afterwards with the ranker

- **Pros**: nothing to get wrong for the model; CiteFix reports +15.46 % relative on its metric by re-matching citations after generation.
- **Cons**: it makes the ranker the only judge of attribution, the very use of a relevance model this design does not trust; the best matcher depends on the LLM.
- **Why rejected** as the default: kept as a bench arm, and its idea survives as the `weak` flag, which suggests and never rewrites.

### Alternative 5: the cross-encoder's score as "supported"

- **Pros**: no extra model; Studio ships one.
- **Cons**: relevance is not entailment: "termination requires 60 days' notice" is highly relevant to "notice is 30 days" and contradicts it; the raw score is a logit with no meaning across questions; even dedicated NLI checkers agree with humans 77.6 % of the time on citation precision.
- **Why rejected**: it would print a promise the signal cannot keep. Used relatively, and only to raise doubt, behind a switch.

### Alternative 6: a grounding model (MiniCheck class), or an NLI or LLM judge per citation

- **Pros**: the right tool for link 2 in the literature.
- **Cons**: a new model to ship, license and measure in French; a judge per citation costs a model call each on a local machine, and the owner excluded a judge by default.
- **Why rejected** for 0.7.6: it is the natural next step if the relation signal fails its bench.

### Alternative 7: the provider's own citations (Anthropic Citations API)

- **Pros**: a trained model behind link 1, pointers valid by construction.
- **Cons**: one provider only; local models, the default, have nothing like it.
- **Why rejected** for now: it changes one adapter, not the model of a citation, and is deferred (design §13.2).

### Alternative 8: staleness as one sequence per analysis, or silent re-anchoring

- **Pros**: Ask's rule is one comparison; fuzzy re-anchoring (as Hypothesis does) keeps citations pointing somewhere.
- **Cons**: any edit anywhere marks every citation of the document stale, and a re-analysis is not seen; silent re-anchoring changes what a citation says without saying so.
- **Why rejected**: the state on read is cheap and per document, the re-check is precise and asked for, and a moved or changed passage is said, never applied.

## References

- Design: [`docs/design/chat-tab.md`](https://github.com/scub-france/Docling-Studio/blob/main/docs/design/chat-tab.md), §0 (defects 3 and 4), §4.2, §4.3, §6, §12.5, §15
- Issues: [#489](https://github.com/scub-france/Docling-Studio/issues/489) (pointed evidence), [#490](https://github.com/scub-france/Docling-Studio/issues/490) (proof chain), [#492](https://github.com/scub-france/Docling-Studio/issues/492) (clippings), [#493](https://github.com/scub-france/Docling-Studio/issues/493) (stale citations and re-check)
- [User guide: the proof of a citation](../../user-guide.md#the-proof-of-a-citation), [Architecture: Chat](../../architecture.md#chat)
- Anthropic Citations: https://platform.claude.com/docs/en/build-with-claude/citations
- Deterministic quoting: https://mattyyeung.github.io/deterministic-quoting
- Verifiability in generative search engines: https://arxiv.org/abs/2304.09848
- ALCE: https://arxiv.org/abs/2305.14627
- MiniCheck: https://arxiv.org/abs/2404.10774
- CiteFix: https://arxiv.org/abs/2504.15629
- W3C Web Annotation model: https://www.w3.org/TR/annotation-model/
- Hypothesis, fuzzy anchoring: https://web.hypothes.is/blog/fuzzy-anchoring/
