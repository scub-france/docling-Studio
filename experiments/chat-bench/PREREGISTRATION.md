# Preregistration: the Chat bench (#494) — routing, citation contract, proof validity, figures, latency

Status: written 2026-12-14, committed alone, before any harness code that could produce a number. Nothing has
been run. A stamped preregistration is no longer edited: a deviation is written in
`PREREGISTRATION-ECARTS.md` (created at the first deviation), with its date and its reason, before the result
it touches is read.

Design: `docs/design/chat-tab.md`, revision 4: §12.5 (the bench), §6.7 (the citation contract), §4.2 and
Appendix A.1/A.4 (what is measured and what is only estimated), §13.1 item 11, §13.2 (what each outcome
unlocks), §14 Q5 and Q9. Code measured: the branch this file is committed on, at the commit that adds it.
Every results file records the commit it ran at and the sha256 of this file; the harness refuses a real run
when this file differs from the committed one.

## 0. What the bench is for

Five things in the Chat tab are numbers chosen without a measurement:

| What | Value shipped | Where it is an estimate |
|---|---|---|
| Documents kept per turn, K | 4 (`CHAT_DOCUMENTS_PER_TURN`) | §5.5, §11.2 |
| Cards the cross-encoder scores after BM25 | 100 (`CHAT_CARD_PREFILTER`) | Appendix A.4 |
| First round: best section of each kept document first | `order_first_round` | §5.5 |
| Link 2b, the ranker as a judge of the relation sentence → passage | off (`CHAT_PROOF_RELATES=off`) | §6.3, §14 Q5 |
| The figures check says "mismatch" | on | §6.3 (a) |

and the citation contract itself (pointed evidence, §6.2) was chosen from a measurement made on another task
(§4.2). Nothing in the repository measures document selection (Appendix A.1). This bench brings the
measurement. It is outside CI and adds no application code: it drives the product's own domain and services
in-process.

## 1. Hypotheses

Each is tested by the part named; each has a decision rule in §6, fixed here.

- **H-R1 (routing recall).** Ranking the structural card of each document with the shipped cross-encoder
  (Granite reranker r2) behind the BM25 prefilter puts the gold document among the K = 4 kept for most
  FinanceBench questions, alone and among several hundred distractors.
- **H-R2 (prefilter).** BM25 over cards keeps the gold document in its top 100 almost always, so the prefilter
  costs the cross-encoder nothing in recall.
- **H-R3 (first round).** Opening the best section of each kept document first reads the gold section within
  the turn at least as often as opening sections by score alone.
- **H-R4 (judge).** A listwise LLM judge after the ranker does not earn its latency: it does not raise answer
  accuracy by 5 points at an acceptable cost.
- **H-C1 (pointed evidence).** Showing the document's own characters for a marker (arm B) cites evidence as
  precisely as showing the model's quoted words (arm A), and never puts invented words on screen.
- **H-C2 (pointer only).** Asking a small model for sentence ids (arm C) is less precise than B, not more.
- **H-C3 (grammar).** Marker failures under B are rare enough (≤ 5 % of answers) that a grammar on the output
  is not worth a port change.
- **H-S1 (link 2b).** The rank of the cited passage among those read, when the sentence is given to the ranker
  as a question, separates evidence from non-evidence (AUROC ≥ 0.75), and its `weak` flag is right at least
  half the time; on French text it does no worse than 5 points below English.
- **H-F1 (figures).** A `mismatch` of the figures check is right at least 9 times in 10.
- **H-L1 (latency).** Appendix A.4's arithmetic (3.5 ms a section pair, 7–10 ms a card pair on the Mac's GPU)
  is within a factor of 2 of what is measured; on CPU it is several times slower.

## 2. Data

Nothing below is redistributed in the repository. Every dataset is read from a path given on the command line;
its sha256 is written in each results file.

### 2.1 FinanceBench, in one library (parts R and L)

- The open subset: 150 questions over 84 filings (`patronus-ai/financebench`, fetched by
  `experiments/mcp-bench/scripts/fetch_financebench.sh`, as `experiments/mcp-bench/PROTOCOL.md` §3 describes it).
- **All 84 filings are analysed into one Studio library**, by the application itself (Docling, no OCR, table
  structure on), so cards, sections and pages are the product's. The bench works on a **copy** of that Studio
  database; the original is never written.
- **FinanceBench alone** = the 84 filings, put under one bench-only tag in the copy. **Mixed** = the whole
  library: the 84 plus every other analysed document of the owner's library, the distractors. The number of
  distractors is recorded; the mixed setting is only reported as "several hundred" when it holds at least 300
  documents in all, otherwise it is reported with its real size and the prefilter rule (§6.R2) is not decided.
- Gold document: the library document whose file name, without extension, is the question's `doc_name`. A
  question whose gold document is not in the library is excluded and counted.
- Gold pages: the `evidence_page_num` of each evidence item. Control R0, before the run: the page numbering base
  (0 or 1) is checked by hand on 10 questions against the parsed pages, and recorded in the results.
- Gold section: a section of the gold document whose page span contains a gold page.

### 2.2 The owner's set (parts R and L)

A hand-written set of questions over the owner's own library: part French, part comparative (two or more gold
documents), part unanswerable (no document of the library answers). Target: 60 questions, 20 of each kind; it
is reported as its own block only with at least 30. The file is
`inputs/owner_questions.jsonl`, **empty at registration**: the questions are written by the owner, who has read
those documents, before the first run of part R, and the file's sha256 is recorded in the results. Format, one
JSON object a line:

```json
{"id": "o-001", "question": "…", "lang": "fr", "kind": "single | comparative | unanswerable",
 "gold_documents": ["file name as in the library", "…"], "gold_pages": {"file name": [12, 13]},
 "answer": "the expected answer, or empty for unanswerable", "note": ""}
```

`gold_documents` is empty for `unanswerable`. `gold_pages` may be empty: gold-section metrics then skip the row.

### 2.3 Qasper rows of `experiments/ask-ft` (parts C and S)

`experiments/ask-ft/data/eval_test.json`, the **200 answerable rows** (`found: true`; the 100 others are not
used). Each row holds a question, 4 to 10 passages of one paper under handles `[E1]…` grouped under section
headings, about 880 tokens, the gold evidence handles (`refs`) and the annotators' answers. Each row is turned,
by the harness, into a one-document library (one heading per section, one paragraph per passage, in order), so
that the product's loader, prompt, parser and citation code run as built. The handle-to-element mapping is
recorded and checked (control C0: every gold handle maps to exactly one element).

### 2.4 French subset (part S)

40 of the 200 rows, chosen by seed 494 among rows with at most 8 passages, **translated by hand** (passages and
the claim). File `inputs/french_rows.jsonl`, **empty at registration**; format:

```json
{"id": "<ask-ft row id>", "claim_fr": "…", "passages_fr": {"E1": "…", "E2": "…"}}
```

The English side of the comparison is the same 40 rows in English, so the French condition is paired.

### 2.5 Figures sentences (part F)

60 sentences **labelled by hand**: 30 whose figures all appear in the passage they cite (`right`), 30 with a
wrong figure (`wrong`). File `inputs/figures_sentences.jsonl`, **empty at registration**; format:

```json
{"id": "f-001", "sentence": "…", "passages": ["the text of each element it cites"], "label": "right | wrong",
 "kind": "digits | words | computed | unit | date | other", "source": "where the passage comes from"}
```

The harness can **propose** candidates from the Qasper rows (a passage sentence holding a figure, and a copy with
the figure altered); a proposed sentence enters the file only after the owner has read it and set its label. No
sentence is labelled by the harness.

## 3. Arms

### 3.1 Part R — routing

| Arm | Cards ranked by | Prefilter | Then |
|---|---|---|---|
| R-BM25 | `LexicalRanker` (BM25) | none needed | — |
| R-GR | `CrossEncoderRanker`, `ibm-granite/granite-embedding-reranker-english-r2` (the shipped default) | BM25 keeps 100 (`CHAT_CARD_PREFILTER`) | — |
| R-GR-ALL | the same cross-encoder | none: every card | — (prefilter control, and latency) |
| R-GR-J | R-GR | as R-GR | a listwise LLM judge reorders the top 10 cards; the first K of its order are kept |
| R-QW | `Qwen/Qwen3-Reranker-0.6B` (multilingual; logit(yes) − logit(no), the model card's prompt) | as R-GR | — (§14 Q9, exploratory except on the French block) |

Each arm is crossed with the two first-round rules: **per-document** (shipped, `order_first_round`) and
**by-score** (the pool in score order). The judge is a script of the bench, not product code: it is shown the
question and the 10 card passages, numbered, and asked for the numbers of the most useful documents, best
first. A reply it cannot parse keeps the ranker's order and is counted.

Two levels are run:

- **find** (no model): K documents kept, sections ranked, the first round opened. Every arm. No cost.
- **answer**: the whole turn, with `granite4.1:3b` through Ollama (local, Q4, the adapter's temperature) writing
  the answers and, for R-GR-J, judging. Only R-GR and R-GR-J, per-document first round, on FinanceBench mixed
  and the owner's set: this is what the judge's rule needs.

### 3.2 Part C — the citation contract

Two models, both local through Ollama: `granite4.1:3b` and `qwen3:4b`. One round holds every passage of the row
(the row is short), so the citation contract is the only thing that varies. The prompt is the product's
(`services/chat_prompt.py`) unless the arm says otherwise.

| Arm | The model is asked for | The server does |
|---|---|---|
| A | `[E7: "exact words"]` (the product's prompt) | today's rule: shows the model's words and says whether the document holds them (`locate_as_quoted`) |
| B | the same | pointed evidence, as built (`resolve_pointed`) |
| C | sentence ids only: each passage is shown cut into its units (`split_units`) as `[E7.2] …`; the model writes `[E7.2]` | materialises the unit named |
| D | no marker at all | attributes each sentence of the answer post hoc: the ranker (Granite) is given the sentence as a question over the passages read, and the best one is cited |
| E | B's contract, under a grammar that only lets well-formed markers naming existing handles be written | as B |

E runs only on a runtime that takes a grammar: `llama.cpp`'s server with a GBNF, on the GGUF weights of the
same two models. Ollama's `format` takes a JSON schema, which cannot interleave prose and markers (§6.2). If the
owner does not run that server, E is recorded "not run" and its rule is decided from B's data alone, as the
rule itself is.

### 3.3 Part S — link 2b's validity

For each of the 200 rows: the claim is the row's first annotator answer, as a sentence (a full stop added when
it has none); the passages are the row's elements; evidence = the gold handles. Each passage gets its rank
relative score among the row's passages, `(s − min) / (max − min)`, the quantity `judge_relates` thresholds.

| Arm | Ranker |
|---|---|
| S-GR | Granite reranker r2 (the product's `CrossEncoderRanker`) |
| S-QW | Qwen3-Reranker-0.6B |
| S-BM25 | BM25, as a floor only (the product never judges with it: `unmeasured`) |

`weak` precision is measured on a balanced set of citations fixed by seed 494: for each row, one evidence passage
(its first gold handle) and one non-evidence passage (drawn among the others) are each taken as "the cited
passage", and `judge_relates(scores, [cited])` is called as the product calls it. A `weak` on the non-evidence
citation is right; a `weak` on the evidence citation is wrong. The same is reported, as a secondary figure, on
the citations arm B of part C actually made.

### 3.4 Part F — figures check

`domain.figures.check_figures(sentence, passages)` as built, on the 60 sentences; `mismatch` is the flag.

### 3.5 Part L — latency

On the Mac natively (MPS) and in the `local` Docker image (CPU only): milliseconds per card pair and per section
pair; time to `documents.selected` at 100, 300 and 500 cards; pooled section ranking over 6 documents; the proof
step (link 2b) at 4, 8 and 16 claims against 24 passages; the card backfill on 500 analyses; time to the first
event and to the first word of an answer. Each figure: 3 warm-up runs, then 30 timed runs (10 for the backfill
and the full turns), median and 90th percentile. Card sizes above the library's size are made by drawing real
cards with replacement (the ranker's cost depends on length, not on identity); time to `documents.selected` is
only reported for sizes the library really has.

## 4. Metrics

| Part | Metric | Definition |
|---|---|---|
| R | recall@k, k ∈ {1, 2, 3, 4, 6, 8} | share of questions whose gold document is among the first k of the card ranking. Comparative questions: all their gold documents (strict), and at least one (any) |
| R | BM25 recall@50 / @100 | the same, of the BM25 card ranking, on the mixed library |
| R | kept recall | the gold document is among the documents the turn kept (`documents.selected`); checked equal to recall@K when no document is sticky |
| R | gold section read | a gold section is among the sections opened: in round 1 (find level), and in the whole turn (answer level) |
| R | answer accuracy | FinanceBench: the answer states the gold figure (any figure of the answer within 1 % of the gold answer's first figure, or equal at the gold's precision); questions whose gold answer has no figure, and the owner's set, are graded by hand, blind to the arm (the harness writes a grading sheet with arms shuffled by seed 494 and hidden). Unanswerable: correct iff the turn says not found |
| R | judge latency | median added seconds per turn, R-GR-J minus R-GR, from the turn's own durations (`selection`) |
| C | evidence precision | share of citations whose element is a gold evidence element |
| C | invented-quote rate | share of citations whose text **shown** is not held by the element cited (normalised as `domain.anchors.normalise_quote`). Measured for every arm, never assumed |
| C | citation yield | citations per answer that says found; share of found answers with at least one citation |
| C | marker failures | share of answers with a dropped marker (`summary.droppedMarkers` > 0) or a marker left unparsed in the text |
| C | `uncertain`, arm B | precision and recall of `certainty = uncertain` against "the cited element is not evidence", overall and per reason |
| C | verdict | share of rows answered found (all rows are answerable) |
| S | AUROC | of the rank relative score, evidence vs non-evidence, over every (row, passage) pair |
| S | `weak` precision / recall | as §3.3 |
| F | `mismatch` precision / recall | against the hand label `wrong` |
| L | as §3.5 | milliseconds, median and p90 |
| all | cost | dollars per run, from the ledger (tokens × the price given on the command line; local models are 0 $ and their seconds are recorded) |

## 5. Statistics

- **Seeds.** One master seed, 494, for every draw: the S citations, the L card draws, the blind grading order,
  the French subset, and the bootstrap. Models run at the adapter's fixed temperature; a run is repeated only to
  measure latency.
- **Intervals.** 95 %. Proportions: Wilson. Paired differences of proportions (two arms on the same questions):
  paired bootstrap over questions, 10,000 resamples, percentile interval. Metrics over citations (precision,
  invented rate): cluster bootstrap over rows, so that rows with many citations do not count as many rows. AUROC:
  cluster bootstrap over rows. Exact McNemar is reported beside every paired comparison of proportions.
- **How a condition of a rule is read** (fixed here; §12.5 states the thresholds, not the inference):
  - *A required gain* ("rises by at least X"): **met** when the point estimate is ≥ X and the 95 % interval of
    the difference excludes 0; **not met** when the interval's upper bound is < X; **inconclusive** otherwise.
  - *A tolerated loss* ("drops by at most m", "not lower by more than m", "no worse than m below"): **met**
    when the point estimate is ≥ −m; **not met** when the interval's upper bound is < −m; **inconclusive**
    when the point estimate is < −m and the interval reaches −m.
  - *A level* ("≥ T"): **met** when the point estimate is ≥ T; **not met** when the interval's upper bound is
    < T; **inconclusive** when the point estimate is < T ≤ the upper bound.
  - *A latency bound* ("rises by under 3 s"): on the median of paired differences, with its bootstrap interval,
    read as a tolerated loss.
  - *A count that is zero by construction* (B's invented quotes): met only at exactly 0.
  - A rule is **adopted** when every condition is met, **rejected** when one is not met, **inconclusive**
    otherwise. Each rule says below what is done when it is inconclusive.
- **Multiplicity.** The rules of §6 are separate decisions about separate settings; no correction is applied
  across them. Everything not in §6 is descriptive and labelled so.
- **Exclusions.** A question whose gold document is missing from the library (R), a row whose control C0 fails
  (C, S), a turn that fails for an infrastructure reason (the model host down, `ranker_failed`) is excluded,
  counted and listed. A turn that fails `deadline_exceeded` is **not** excluded: it counts as no citation and
  not found.

### 5.1 Sample sizes and power

| Setting | n | What it can tell |
|---|---|---|
| R, FinanceBench | 150 questions (fewer if a filing is missing) | recall near 0.8: ± 6.4 points (Wilson). A paired difference of two rankers with 10 % discordant questions: ± 5.1 points |
| R, answer accuracy for the judge | 150 + the owner's set (target 60) = up to 210 | simulated with 20 % discordant pairs: a true gain of +10 points is **met** with probability ≈ 0.93 at n = 210 (0.81 at n = 150); a true gain of +5, the threshold itself, only ≈ 0.38. A judge that truly adds exactly 5 points will usually read inconclusive: this is accepted, since the default under inconclusive is not to adopt |
| C | 200 rows × 2 models; about 1–3 citations a row | precision near 0.6 on 200 clusters: about ± 7 points; a paired difference B − A: about ± 4–6 points. The −2 point tolerance is read as above: B is refused only if the interval lies wholly below −2 |
| S | 200 rows, about 300 evidence and 1,300 non-evidence pairs | AUROC near 0.75: about ± 0.035 (Hanley–McNeil, before clustering; the cluster bootstrap will be wider). `weak` precision on 200 balanced pairs: ± 7 points at most |
| S, French | 40 rows, paired with the same 40 in English | AUROC: about ± 0.08. Enough to see a collapse, not a 5-point loss: the French condition is a tolerated loss and refuses only when the whole interval is below −5 |
| F | 60 sentences, 30 wrong | `mismatch` precision on about 30 flags: ± 10 points; 30 right of 30 has a Wilson lower bound of 0.886. The level rule is read on the point estimate (above) |

## 6. Decision rules

Fixed before any result. The thresholds of R, C, S and F are §12.5's, word for word in substance; the rules on
K, the prefilter and the first round are added here because the issue's acceptance criteria ask for them and
§12.5 names only their measurement.

### R1 — the listwise judge (§12.5)

> The judge is adopted only if recall@K drops by at most 2 points, answer accuracy rises by at least 5, and
> median latency by under 3 s.

On FinanceBench mixed plus the owner's set, R-GR-J against R-GR, K = 4, answer level: recall@4 (tolerated loss
of 2 points), answer accuracy (required gain of 5 points), median added seconds per turn (tolerated rise under
3 s). **Inconclusive → not adopted**: the judge stays in the bench (§13.4 lists it as deferred).

### R2 — `CHAT_CARD_PREFILTER` (added)

On the mixed library (≥ 300 documents, §2.1): the prefilter stays at 100 when BM25 recall@100 ≥ 0.98 **and**
R-GR recall@4 is not lower than R-GR-ALL recall@4 by more than 1 point (tolerated loss). Otherwise it becomes the
smallest of 150, 200, 300 that meets both, provided time to `documents.selected` at 500 cards stays ≤ 2 s on the
Mac (part L); if none does, it stays 100 and the recall it costs is written in the design. With fewer than 300
documents, or **inconclusive → 100 stays**, and Appendix A.4 says the measurement was not possible at that size.

### R3 — K (added)

On FinanceBench mixed, R-GR: K stays 4 when recall@4 ≥ recall@8 − 3 points (point estimates of the same run).
Otherwise K becomes the smallest k ∈ {6, 8} that meets recall@k ≥ recall@8 − 3 points, provided pooled section
ranking over k documents stays ≤ 1 s on the Mac (part L). This is a choice between configurations on the same
questions, not a test: no inconclusive outcome; the interval of recall@8 − recall@4 is reported.

### R4 — the first round (added)

On find level, R-GR, FinanceBench mixed plus the owner's set: per-document against by-score, gold section read
in round 1 (the round both rules fill, and the one a model reads before it can ask for more). The rule changes to
by-score only when by-score reads the gold section more often by at least 3 points (required gain).
**Inconclusive → per-document stays.** By-score is not run at answer level (cost); the answer-level figure of
per-document is reported beside it, descriptively.

### C1 — B replaces A in Chat (§12.5)

> B replaces A in Chat only if its evidence precision is not lower by more than 2 points and its invented-quote
> rate is 0.

On each model separately, B − A evidence precision (tolerated loss of 2 points, cluster bootstrap, paired by
row) and B's invented-quote count (exactly 0). Adopted only when both models meet both. **Not met** on a model →
the design's §6.2 is reopened for that runtime and the owner decides. **Inconclusive → B stays** (it is what is
built and what the design argues for), and the interval is written in §6.2.

### C2 — pointer only is revisited (§12.5)

> C (pointer only) is revisited only if it beats B's evidence precision by 5 points on both models.

Required gain of 5 points, on each model. **Inconclusive → not revisited.**

### C3 — a grammar earns a port change (§12.5)

> E (grammar) earns a port change only if marker failures (dropped or unparsable) exceed 5 % of answers in B.

On each model, B's marker-failure rate as a level: the change is earned when the rate is > 5 % on at least one
model and E, where it was run, brings it below B's with a 95 % interval that excludes 0. Without an E run: the
condition on B alone is reported, and the port change is noted as "earned, unproven" or "not earned".
**Inconclusive → no port change** (§13.2 keeps the grammar issue after the cut line).

### C4 — `uncertain` (§12.5)

> For B: precision and recall of `uncertain` against "the cited element is not evidence", reported per reason.

Descriptive: no threshold. In this setting link 3 is `unmeasured` (the documents are built by the harness: no
Docling confidence, no reviews) and link 2b follows `CHAT_PROOF_RELATES` (run both off and on).

### S1 — link 2b ships, or is removed (§12.5, §14 Q5)

> AUROC ≥ 0.75 and `weak` precision ≥ 0.5 with Granite on English **and** no worse than 5 points below on French;
> otherwise 2b stays off and is removed.

Conditions: S-GR AUROC ≥ 0.75 (level); S-GR `weak` precision ≥ 0.5 (level); on the 40 paired rows, French
AUROC − English AUROC ≥ −0.05 and French `weak` precision − English ≥ −0.05 (tolerated losses). Adopted →
`CHAT_PROOF_RELATES` may default to on (§13.2). **Rejected or inconclusive → 2b stays off and is removed**: the
design says so, and an inconclusive result does not earn a statistical flag shown to readers. Without the French
file the rule cannot be adopted; it is recorded inconclusive. S-QW is reported beside S-GR for §14 Q9; it does
not change this rule.

### F1 — the figures label (§12.5)

> `mismatch` precision ≥ 0.9; below it the label softens to "figures to check" and the cause is fixed in
> `extract_figures`.

Level 0.9 on the 60 sentences. **Not met** → the label softens and every false `mismatch` is listed with its
cause. **Inconclusive** → the label stays, and every false `mismatch` is listed with its cause for a fix.

### L — no decision of its own

Part L feeds R2 and R3, and replaces the estimates of Appendix A.4 with measured medians and p90, device by device.
H-L1 is read descriptively.

## 7. What would make a result inconclusive, in plain words

- Too few rows for the interval to clear the threshold (§5.1): likely for the judge's +5 points, for the French
  condition, and for any C difference near ±2 points.
- R on a library under 300 documents: R2 cannot be decided.
- The owner's set under 30 questions: it is reported pooled only, never as its own block.
- Part C on one model only: C1 and C2 need both.
- The French file or the figures file not written: S1 and F1 are recorded inconclusive.
- More than 10 % of the turns of an arm excluded for infrastructure reasons: that arm's comparisons are
  inconclusive, whatever the point estimates.

## 8. Signed predictions

Written so they can be wrong.

- R: FinanceBench questions name the company and the year, so BM25 is strong here: recall@4 0.75–0.90 for
  BM25, 0.80–0.95 for Granite; the hard case is telling apart the filings of one company. BM25 recall@100 on the
  mixed library ≥ 0.98 (R2: 100 stays). recall@8 − recall@4 under 3 points (R3: K stays 4). First round: no
  difference beyond 2 points (R4: per-document stays). Judge: accuracy +0 to +4 points, latency +3 to +8 s (R1:
  rejected or inconclusive, not adopted).
- C: B − A precision within ±3 points on both models; A's invented-quote rate 5 to 15 %; B's 0 (C1 adopted or
  inconclusive). C below B by 5 to 15 points (C2 not revisited). B's marker failures under 5 % (C3 not earned).
- S: Granite AUROC 0.65 to 0.80; `weak` precision 0.45 to 0.65; French below English by 3 to 10 points. The
  likeliest outcome is S1 inconclusive or rejected: 2b removed.
- F: `mismatch` precision ≥ 0.9 on the point estimate (F1 met); the false flags, if any, on computed values.
- L: card pairs 5 to 12 ms on MPS, 30 to 80 ms on CPU; documents.selected at 500 cards 1 to 2 s on MPS behind
  the prefilter.

## 9. Costs and budget

- Every preregistered run is local: Ollama models and rankers on the owner's Mac, and the `local` Docker image.
  Cost in dollars: 0. Time is recorded per call in the ledger.
- No hosted model is called by a preregistered run. Running any part with a hosted model (as the judge, the
  answer model or a grader) is a deviation, written in `PREREGISTRATION-ECARTS.md` with its estimated cost
  before it runs, under the owner's cap.
- Downloads, each the owner's decision: FinanceBench (about 165 MB), the Granite reranker r2 and
  Qwen3-Reranker-0.6B from the Hugging Face Hub, `granite4.1:3b` and `qwen3:4b` for Ollama, and, for arm E only,
  the GGUF weights and a `llama.cpp` server.

## 10. Results

Each run writes `runs/<part>-<name>/`: `config.json` (arguments, seed, commit, sha256 of this file and of every
input), `results.json` (every row's measurements and every metric with its interval), `ledger.jsonl` (each model
or ranker call: what, how long, tokens, dollars), and `report.md` (generated). `RESULTS.md` records, for each rule
of §6, the outcome (adopted, rejected, inconclusive), the numbers it was read from with their intervals, the run
it comes from, and what changed in the design or the settings because of it.
