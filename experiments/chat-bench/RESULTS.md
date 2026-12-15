# Results of the Chat bench (#494)

**Nothing has been run for real yet.** Each row is filled from the `report.md` of the run named, as
`PREREGISTRATION.md` §5 reads it. Outcome: adopted, rejected or inconclusive. Numbers: the estimates of the
rule's conditions with their 95 % intervals. Changed: what the design or the settings became because of it
(or "nothing").

## Decision rules

| Rule | Outcome | Numbers (95 % intervals) | Run | Changed |
|---|---|---|---|---|
| R1 the listwise judge | | recall@4 Δ: · accuracy Δ: · median seconds added: | | |
| R2 `CHAT_CARD_PREFILTER` | | BM25 recall@100: · recall@4 Δ (100 − all): · library size: | | |
| R3 K | | recall@4: · @6: · @8: | | |
| R4 the first round | | gold section read in round 1, by-score − per-document: | | |
| C1 B replaces A | | granite: precision Δ, invented · qwen: precision Δ, invented | | |
| C2 pointer only revisited | | granite: C − B · qwen: C − B | | |
| C3 a grammar earns a port change | | B marker failures, granite: · qwen: · E − B: | | |
| C4 `uncertain` (descriptive) | — | precision / recall, overall and per reason: | | — |
| S1 link 2b ships or is removed | | AUROC (Granite, EN): · weak precision: · FR − EN AUROC: · FR − EN weak: | | |
| F1 the figures label | | mismatch precision: · false mismatches: | | |

## The estimates this bench replaces

| Estimate | Where | Measured | Run |
|---|---|---|---|
| ≈ 3.5 ms a section pair, Mac GPU | Appendix A.4 | | |
| ≈ 7–10 ms a card pair, Mac GPU | Appendix A.4 | | |
| 100 cards: 0.7–1 s (one wording) | Appendix A.4 | | |
| 300 / 500 cards without prefilter: 2–3 s / 3.5–5 s | Appendix A.4 | | |
| Pooled sections of 6 documents: ≈ 0.4–0.5 s | Appendix A.4, §5.5 | | |
| Proof step, 16 claims × 24 passages: ≈ 1.3 s, unknown on CPU | §6.3 | | |
| `local` Docker image on CPU: "tens of seconds plausible" | Appendix A.4 | | |
| Time to first event, to first word | §12.5 L | | |
| Card backfill on 500 analyses | §12.5 L | | |

## Deviations

None yet. Any is written in `PREREGISTRATION-ECARTS.md` before the result it touches is read.

## Costs

| Run | Dollars | Model seconds | Ranker seconds |
|---|---|---|---|
| | | | |
