# UI end-to-end tests

These tests drive Docling Studio in a headless Chrome with [Karate UI](https://github.com/karatelabs/karate/tree/master/karate-core). Most of them create their data through the API, check the page, then delete the data through the API. To write a test, follow [CONVENTIONS.md](../CONVENTIONS.md).

## Prerequisites

- Java 17 or newer, Maven, and Google Chrome.
- Python 3, to generate the test PDFs.
- Docker, to run the app.

## Run the tests

Run the commands from the repository root.

```bash
# 1. Generate the test PDFs (again after a clean)
uv run --directory document-parser --group ci python ../e2e/generate-test-data.py

# 2. Start the app as CI does, then wait until Docling Serve converts a PDF
STUDIO_MODE_ENABLED=true RATE_LIMIT_RPM=0 CONVERSION_MODE=remote \
  DB_PATH=/app/data/editor-e2e.db \
  docker compose --profile remote up -d --build --wait
bash .github/scripts/warmup-docling-serve.sh

# 3. Run the @critical tests (the CI scope), or every @ui test
mvn test -f e2e/ui/pom.xml -Dtest='UIRunner#testCritical' -DbaseUrl=http://localhost:3000
mvn test -f e2e/ui/pom.xml -Dtest='UIRunner#testLocal' -DbaseUrl=http://localhost:3000

# 4. Stop the app
docker compose --profile remote down
```

- `STUDIO_MODE_ENABLED=true`: most `@critical` tests open `/studio`, which redirects to `/docs` without it.
- `RATE_LIMIT_RPM=0` turns off the rate limit, 100 requests a minute by default.
- `baseUrl` (the API) defaults to `http://localhost:8000`, and `uiBaseUrl` (the pages) to `http://localhost:3000`. These are the ports when you run the app without Docker. Compose publishes only port 3000, hence `-DbaseUrl`.
- Always pick a runner method with `-Dtest`. Without it, Maven also runs `DemoRunner`, which fails without `-DdemoDocId`.

## Where the tests are

Features are in `src/test/resources/`, one folder per area:

- `documents/`: upload, delete, upload errors, and the document workspace.
- `analyses/`: running an analysis, batch progress, rechunking, pipeline options, the saved analysis page.
- `navigation/`: sidebar, language switch, Ask flags.
- `chat/`: the Chat tab. Tagged `@regression`. Most scenarios need a backend started with `CHAT_MODE=visible`, `ASK_RANKER=lexical` and `CHAT_DOCUMENTS_PER_TURN=2`, and run only with `-Dkarate.env=chat`; four more need `ASK_CHAT_MODEL=stub` as well and run with `-Dkarate.env=chat-stub` (an uncertain citation, the margin and the unfolded page, a turn stopped, a citation whose document was edited since and its re-check); the last checks that Chat has no door by default, in the usual suite.
- `workflows/`: one full journey in the browser.
- `common/helpers/`: API helpers (upload, analyze, cleanup) and browser helpers (prefix `ui-`).
- `common/data/generated/`: the test PDFs (not in git).
- `demo/`: a scripted walkthrough for a video, run only by `DemoRunner`. It is not a test.

`UIRunner.java` has three methods. `testAll` runs every feature in the first five folders, `testLocal` the `@ui` ones, and `testCritical` the `@critical` ones in `documents/` and `analyses/`. To list the critical features, run `grep -rlE '^@.*critical' e2e/ui/src/test/resources`.

## Analysis editor fixtures

The generator creates small two-page PDFs for editor workflows. Assert their unique
text markers in browser tests instead of Docling `self_ref` values.

| File | Covers |
| --- | --- |
| `editor-text.pdf` | Replace, merge, range-delete, discard, save/reload, and pending-draft recovery. |
| `editor-structure.pdf` | Heading-level changes and before/after/inside-section moves. |
| `editor-provenance.pdf` | Page navigation and PDF-overlay selection across two pages. |
| `editor-readonly.pdf` | List and table read-only behavior. |

`analyses/analysis-editor.feature` currently covers replacement, merge, explicit
move-into-section, heading-level changes, range deletion, discard, durable
save/reload, refreshing/restoring pending edits, and rejecting a stale draft
after a concurrent save advances the edit sequence.
Run it independently with:

```bash
mvn test -f e2e/ui/pom.xml -Dtest=AnalysisEditorRunner \
  -DbaseUrl=http://localhost:3000
```

To record the visible editor walkthrough while running that suite, use
`scripts/demo/record-analysis-editor.sh`; see `scripts/demo/README.md` for screen
capture prerequisites and output location.

For a headless walkthrough video showing text replacement, undo/redo, merge,
range-delete, discard, move, heading-level change, and save/reload, use
Playwright's browser-context video capture:

```bash
cd frontend && npm install
cd ..
uv run --directory document-parser --group ci python ../e2e/generate-test-data.py
npm --prefix frontend run e2e:analysis-editor:video
```

Set `CHROME_PATH` if Google Chrome is not at the default macOS path, or `BASE_URL`
if the app is served somewhere other than `http://localhost:3000`. The generated
MP4 is `out/demo/analysis-editor-headless.mp4`; ffmpeg converts Playwright's
captured WebM into an upload-friendly format.

For separate reviewer clips covering text/range operations and structure edits,
run `npm --prefix frontend run e2e:analysis-editor:clips`. This creates
`out/demo/analysis-editor-text-actions.mp4` and
`out/demo/analysis-editor-structure-actions.mp4` without screen capture.

## Tags in CI

`ci.yml` runs `@critical` on every push to `main` or to a `release/*` branch: `mvn test -Dtest='UIRunner#testCritical'` with `-Dkarate.options="--tags @critical"`. `release-gate.yml` runs `@critical` and `@regression` on every pull request to `main` (#382): `mvn test -Dtest='UIRunner#testAll'` with `-Dkarate.options="--tags @critical,@regression"`. Choosing the runner method means each scenario runs once, and `DemoRunner` and `AnalysisEditorRunner` stay out of the run. The first scenario of `analyses/analysis-editor.feature` (open, save, reload) is `@critical`; the others are `@ui` only.

Every feature also has `@ui`. Some have `@ask-off` on scenarios that expect Ask to be off (the default). No CI job selects the features that are only `@ui`, so they may be out of date.

To run the Release Gate scope on your machine:

```bash
mvn test -f e2e/ui/pom.xml -Dtest='UIRunner#testAll' -DbaseUrl=http://localhost:3000 -Dkarate.options="--tags @critical,@regression"
```

## Reports

After a run, open `e2e/ui/target/karate-reports/karate-summary.html`. A failed step adds a screenshot. CI uploads this folder as the `karate-ui-reports` artifact.
