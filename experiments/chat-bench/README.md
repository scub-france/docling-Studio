# chat-bench: the Chat tab, measured offline (#494)

The measurement harness of the Chat epic (#483), release 0.7.6: routing (R), the citation contract (C), link
2b's validity (S), the figures check (F), latency (L). Outside CI, no application code: it drives the product's
own domain and services in-process (`ChatTurnService`, the selector, the rankers, the rounds, the answer writer,
the proof), over a copy of a Studio database or a library it builds. No HTTP, no server.

**Status: nothing has been run for real.** The decision rules are in `PREREGISTRATION.md`, committed alone before
any harness code. Only the dry run and the bench's own unit tests have been run.

| File | What |
|---|---|
| `PREREGISTRATION.md` | Hypotheses, data, arms, metrics, statistics, sample sizes, **decision rules**. Stamped: a real run refuses to start if it differs from the committed file. A deviation goes in `PREREGISTRATION-ECARTS.md` |
| `RESULTS.md` | One line per rule to fill in from the runs' reports: outcome, numbers, run, what changed |
| `bench.py` | The command line: one part per command, `score`, `propose-figures`, `pick-french`, `all --dry-run` |
| `chatbench/` | `wiring.py` (the product's turn, with the bench's knobs), `library.py`, `models.py` (arms C, D, E), `judge.py` (arm R-GR-J), `rankers.py`, `part_*.py`, `stats.py`, `rules.py`, `ledger.py`, `report.py`, `fixture.py` (the dry run's made-up library) |
| `inputs/` | The three hand-made files, **empty**: `owner_questions.jsonl`, `french_rows.jsonl`, `figures_sentences.jsonl` (formats in `PREREGISTRATION.md` §2) |
| `tests/` | Unit tests of the scoring, the rule readings and the glue. Not in the CI suite |
| `runs/` | What runs write (git-ignored): `config.json`, `results.json`, `ledger.jsonl`, `report.md` |

## How the product is driven

`chatbench/wiring.py` builds `ChatTurnService` the way the product's tests do (`document-parser/tests/chat_library.py`)
and runs one question as one turn, keeping every event with its wall-clock time. The bench's knobs, none of which
edits product code:

- K and the prefilter: `SelectionConfig`, as `CHAT_DOCUMENTS_PER_TURN` and `CHAT_CARD_PREFILTER` set it.
- The first round: `order_first_round` in `services.chat_turn_service` is swapped, for the length of a turn, for the
  pool in score order (arm by-score).
- The citation locator: `resolve_pointed` in `services.chat_rounds` is swapped, while the answering is built, for
  Ask's `locate_as_quoted` (arm A).
- Link 2b: a `RelatesCheck` over a ranker, or none (`CHAT_PROOF_RELATES` off).
- Arms C and D wrap the model: the product's prompt goes in with its marker rule swapped (a test fails if the
  product's rule text changes), the reply is turned back into the product's marker syntax, and the product's
  parser and locator do the rest. Arm E sends the product's prompt to a llama.cpp server under a GBNF grammar.

## What must be installed or downloaded

Every download is the owner's decision; nothing below has been fetched by this work.

| For | What | Size (approximate) |
|---|---|---|
| everything | the product's environment, `document-parser/.venv` (already there) | — |
| R, L | FinanceBench open subset: `experiments/mcp-bench/scripts/fetch_financebench.sh` | ~165 MB |
| R, L | the 84 FinanceBench PDFs **analysed in Studio**, in the same library as the owner's documents (Docling, no OCR, table structure on). The bench reads a copy of that Studio database | hours of analysis, not measured here |
| R, C, S, L | `ibm-granite/granite-embedding-reranker-english-r2` in the Hugging Face cache (the shipped default; Studio has probably fetched it already) | ~0.6 GB |
| R, S | `Qwen/Qwen3-Reranker-0.6B` | ~1.2 GB |
| R (answer level), C, L | Ollama with `granite4.1:3b` and `qwen3:4b` | ~2–3 GB each |
| C, arm E only | a `llama.cpp` server (`llama-server`) and the GGUF weights of the same two models | optional |

Rankers load from the local cache only; `--allow-download` lets them fetch from the Hub. Ollama is reached at
`--ollama-host` (default `http://localhost:11434`).

## Commands

From the repository root (the main checkout, where `experiments/ask-ft/data/eval_test.json` lives), always with
the product's interpreter. Check the machine's load first (`uptime`) and prefix with `nice`.

```bash
PY=document-parser/.venv/bin/python
```

### The dry run (seconds, no model, no download)

```bash
nice $PY experiments/chat-bench/bench.py all --dry-run      # every part, synthetic fixture, stub model, BM25
cd experiments/chat-bench && nice ../../$PY -m pytest       # the bench's unit tests
```

Each part writes `runs/<part>-dry/report.md`. Its numbers measure nothing: they prove that every part runs end to
end, that each rule is read and gets an outcome, and that the results, the ledger and the report are written.

### Before the real runs

1. Analyse the 84 FinanceBench PDFs in Studio, in the library that holds the owner's documents (the distractors).
   Stop Studio or not: the bench copies the database through SQLite's backup.
2. Control R0: open 10 FinanceBench questions, check whether `evidence_page_num` counts from 0 or 1 against the
   parsed pages, and note it. It is `--page-base`.
3. Write `inputs/owner_questions.jsonl` (target 60: 20 French, 20 comparative, 20 unanswerable).
4. `nice $PY experiments/chat-bench/bench.py pick-french` writes the 40 rows to translate
   (`inputs/french_rows.todo.jsonl`); the translations go in `inputs/french_rows.jsonl`.
5. `nice $PY experiments/chat-bench/bench.py propose-figures` writes candidates (`inputs/figures_candidates.jsonl`);
   read each, set its `label`, keep 30 `right` and 30 `wrong` in `inputs/figures_sentences.jsonl`.
6. Commit the inputs. A real run records the sha256 of every input and of the preregistration.

### Each part for real

Estimated times are for the owner's M3 Max, from the measurements already in the repository (Appendix A.4,
`experiments/ask-ft`); none is measured. Every preregistered run is local: **0 $**, recorded in the ledger.

```bash
LIB=~/path/to/docling_studio.db                     # the Studio database (copied, never written)
FB=experiments/mcp-bench/data/financebench_open_source.jsonl

# R, find level: every ranker arm, both first rounds, FinanceBench alone and mixed. ~2–4 h
nice $PY experiments/chat-bench/bench.py R --name find --library-db $LIB --financebench $FB --page-base 0

# R, answer level (rule R1): R-GR against R-GR-J, granite4.1:3b answers and judges. ~3–5 h more
nice $PY experiments/chat-bench/bench.py R --name answer --library-db $LIB --financebench $FB --page-base 0 \
    --model ollama:granite4.1:3b --judge-model ollama:granite4.1:3b
#   then fill runs/R-answer/grading_sheet.csv (blind) and score again:
nice $PY experiments/chat-bench/bench.py score experiments/chat-bench/runs/R-answer \
    --hand-grades experiments/chat-bench/runs/R-answer/grading_sheet.csv --l-run experiments/chat-bench/runs/L-mps

# C: arms A–D on both models, 200 rows (1,600 turns). ~2–3 h
nice $PY experiments/chat-bench/bench.py C --name main --arms A B C D
# C, arm E (optional): a llama.cpp server on the same weights. ~30–60 min per model
nice $PY experiments/chat-bench/bench.py C --name grammar --arms E \
    --models llamacpp:granite4.1-3b llamacpp:qwen3-4b --llamacpp-url http://localhost:8080

# S: Granite, Qwen3-Reranker, BM25, English and the 40 French rows. ~10 min
nice $PY experiments/chat-bench/bench.py S --name main

# F: the 60 hand-labelled sentences. Seconds
nice $PY experiments/chat-bench/bench.py F --name main

# L on the Mac (MPS), with time to first word. ~1–3 h (the 10 backfills of the library dominate)
nice $PY experiments/chat-bench/bench.py L --name mps --library-db $LIB --financebench $FB --page-base 0 \
    --device mps --model ollama:granite4.1:3b
```

L in the `local` Docker image (CPU only; several hours: CPU pairs are expected 5–10 times slower). The image has
no git, so the run checks the preregistration by the sha256 of the committed file:

```bash
SHA=$(git show HEAD:experiments/chat-bench/PREREGISTRATION.md | shasum -a 256 | cut -d' ' -f1)
docker run --rm -e BENCH_PREREGISTRATION_SHA256=$SHA -e BENCH_COMMIT=$(git rev-parse HEAD) \
    -v "$PWD":/repo -v "$(dirname $LIB)":/library:ro -v ~/.cache/huggingface:/root/.cache/huggingface \
    -w /repo --entrypoint python ghcr.io/scub-france/docling-studio:latest-local \
    experiments/chat-bench/bench.py L --name cpu-docker --library-db /library/$(basename $LIB) \
    --financebench $FB --page-base 0 --device cpu
```

Use the image of the commit under test, not `latest-local`, when they differ.

### After the runs

Each `runs/<part>-<name>/report.md` lists every rule with its outcome, the conditions, their estimates with 95 %
intervals, and the action fixed for that outcome. Copy each into `RESULTS.md`, with the run it comes from, and
change the design (§5.5, §6.3, §11.2, Appendix A.4) and the settings as the outcomes say.

## What this harness cannot tell

- Every arm of C uses the same reading context (all passages in one round): it measures the citation contract,
  not the reading loop.
- Link 3 is `unmeasured` in C (the bench builds those documents: no Docling confidence, no reviews).
- FinanceBench gold is a page, not a section: "gold section read" means a section whose page span holds a gold page.
- The figure grader of R is the one written in §4; everything else is graded by hand, blind to the arm.
- Latency is wall-clock on one machine; the numbers are the machine's, not the seed's.
