@demo
Feature: DEMO — Ask panel walkthrough, driven for video capture (#303)

  # ⚠️ THIS IS NOT A TEST. It asserts almost nothing.
  #
  # OUT OF DATE since #462: it walks through the Ask of 0.7 (the reasoning
  # timeline, `trace-*` hooks), which the new Ask replaced. Rewrite it against
  # the hooks of analyses/ask.feature before recording again.
  #
  # It drives the browser through the 8 shots of docs/demo/303-ask-demo-script.md
  # so a screen recording can be captured deterministically, and writes a timing
  # log the audio pipeline uses to place the voiceover.
  #
  # ── Deliberate deviation from CONVENTIONS.md ──────────────────────────────
  # CONVENTIONS.md forbids `delay()`. That rule is right for tests and wrong
  # here: in a video, the pacing *is* the deliverable. The split is strict —
  #   * waitFor()/retry() → "is the app ready?"   (never a delay for this)
  #   * delay()           → "hold the shot for the camera"
  # Every delay() below is a camera hold whose duration comes from the measured
  # narration audio (classpath:demo/pace.json, written by render-narration.sh),
  # so the picture can never run shorter than the voice over it.
  #
  # This feature lives in demo/ which UIRunner does not scan, and is tagged
  # @demo so it can never leak into @ui / @critical runs.
  #
  # ── Requires (the runtime is yours to start) ──────────────────────────────
  #   backend  .venv/bin/uvicorn with ASK_MODE=visible, REASONING_ENABLED=true
  #            and a warm Ollama
  #   frontend vite on :3000
  #   -Ddemo=true                  → non-headless Chrome at a fixed geometry
  #   -DdemoDocId=<uuid>           → a document with a COMPLETED analysis AND
  #                                  section headers (a paper, not small.pdf —
  #                                  no headers means docling-agent returns the
  #                                  whole doc, iterations=[], empty timeline).
  #                                  The walkthrough opens its latest COMPLETED
  #                                  analysis, on /analyses/:id: the read view.
  #
  # Run:
  #   mvn test -f e2e/ui/pom.xml -Dtest=DemoRunner#demo \
  #     -Ddemo=true -DdemoDocId=538449bb-a0b6-4aba-b43a-51f0825e54d7

  Background:
    * url baseUrl

  Scenario: Ask walkthrough — 8 shots, timing log emitted

    # ── Preconditions, failed loudly rather than filmed broken ──────────────
    * def docId = karate.properties['demoDocId']
    * if (!docId) karate.fail('-DdemoDocId=<uuid> is required — see the header')

    Given path '/api/health'
    When method GET
    Then status 200
    And match response.reasoningAvailable == true
    And match response.askMode == 'visible'

    Given path '/api/documents', docId
    When method GET
    Then status 200

    # The read view lives on /analyses/:id: open the latest COMPLETED analysis.
    Given path '/api/analyses/summaries'
    And param documentId = docId
    When method GET
    Then status 200
    * def done = karate.filter(response, function(a){ return a.status == 'COMPLETED' })
    * if (karate.sizeOf(done) == 0) karate.fail('the document has no COMPLETED analysis — see the header')
    * def latestOf = function(list){ var best = null; for (var i = 0; i < list.length; i++) { if (!best || list[i].createdAt > best.createdAt) best = list[i] } return best }
    * def analysisId = latestOf(done).id

    # ── Timing log ──────────────────────────────────────────────────────────
    # Absolute epoch per shot. record.sh captures the epoch at which ffmpeg's
    # first frame landed; assemble.sh subtracts it to get each shot's offset
    # into the video. Absolute time is what survives the variable Ollama run.
    * def now = function(){ return java.lang.System.currentTimeMillis() }
    * def marks = []
    * def mark =
      """
      function(shot) {
        var t = now();
        marks.push({ shot: shot, epochMs: t });
        karate.log('=== SHOT', shot, '@', t);
      }
      """

    # Camera holds, in ms, keyed by shot — measured from the rendered
    # narration so the picture always outlasts the voice.
    * def pace = read('classpath:demo/pace.json')

    # assemble.py cuts each Ollama wait down to this. The rem4/rem7 arithmetic
    # below holds as if the spinner were already this short, so the narration
    # lands correctly on the TRIMMED timeline rather than the raw capture. Both
    # sides read it from pace.json — they must never disagree.
    * def keepSpinner = pace['_keepSpinnerMs']
    * def elapsedSince = function(t0){ return now() - t0 }

    # ── SHOT 1 — intro, then open on the parsed document ────────────────────
    # THREE holds: 0a welcomes and 0b says what Studio is for, over the first
    # page; 1 reads the structure, over the Overview (every page small, each
    # block tinted by type, the headings under each page). The marks are split
    # so the picture moves under the intro instead of a ~40s still opening.
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab]')
    * waitFor('[data-e2e=analysis-editor-page]')
    * waitFor('[data-e2e^=analysis-editor-block-]')
    * mark(0)
    * delay(pace['0a'])
    * delay(pace['0b'])
    * mark(1)
    * click('[data-e2e=analysis-view-overview]')
    * waitFor('[data-e2e=analysis-view-overview][aria-pressed=true]')
    * delay(pace['1'])

    # ── SHOT 2 — structure is addressable ───────────────────────────────────
    # Text → page: in Side by side, a row of what Docling read selects its
    # block on the page, joined by an amber band, and the info bar says what
    # and where it is. Then page → text: in Page view, a click on another
    # block selects it (each block is a button, no canvas coordinates needed).
    # waitUntil(js), not retry().until(...) — `until` is not a method on
    # Karate's Driver in 1.4 or 1.5 (checked with javap against
    # karate-core-1.5.0.jar), so that form dies on a GraalJS TypeError.
    * mark(2)
    * click('[data-e2e=analysis-view-twin]')
    * waitFor('[data-e2e^=analysis-editor-twin-row-] button')
    * def rows = locateAll('[data-e2e^=analysis-editor-twin-row-] button')
    * assert karate.sizeOf(rows) > 0
    * rows[0].click()
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * delay(pace['2a'])

    * click('[data-e2e=analysis-view-page]')
    * waitFor('[data-e2e=analysis-view-page][aria-pressed=true]')
    * def blocks = locateAll('[data-e2e=analysis-editor-page] [data-e2e^=analysis-editor-block-]')
    * def other = karate.sizeOf(blocks) > 1 ? 1 : 0
    * blocks[other].click()
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * delay(pace['2b'])

    # ── SHOT 3 — reveal the Ask panel ───────────────────────────────────────
    # Ask is closed by default. The header button opens the drawer beside the
    # page and the trace strip under it — that layout shift is the shot.
    * mark(3)
    * click('[data-e2e=analysis-editor-clear-selection]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-tab][aria-expanded=true]')
    * waitFor('[data-e2e=ask-panel]')
    * waitFor('[data-e2e=trace-panel]')
    * delay(pace['3'])

    # ── SHOT 4 — first question ─────────────────────────────────────────────
    # The question decides whether you get a timeline or a single row, and the
    # narration for shot 5 ("each row is one pass", "the dimmed rows") is only
    # true when the agent actually explores. "What problem does this paper
    # address?" converged in ONE pass on the first take — the answer sits in the
    # abstract, the agent read it and stopped. Q1 must be something it has to
    # hunt for. Override without touching this file:
    #   -DdemoQ1='...' -DdemoQ2='...'
    * def q1 = karate.properties['demoQ1'] || 'What datasets were used to evaluate the model, and how large are they?'
    * def q2 = karate.properties['demoQ2'] || 'What are the stated limitations of this approach?'
    * mark(4)
    * driver.input('[data-e2e=ask-composer-input]', q1)
    * delay(pace['4a'])
    * click('[data-e2e=ask-run-btn]')

    # The run is 20–40s and NOT deterministic — this is the one place the video
    # length floats. waitFor, never delay. The timing log absorbs the variance.
    * mark(41)
    * def t41 = now()
    * retry(60, 1000).waitFor('[data-e2e=ask-turn-card]')
    * retry(60, 1000).waitFor('[data-e2e=trace-row]')
    * mark(42)

    # Clip 4b starts at mark 41 and plays OVER the wait, so we hold only what's
    # LEFT of it. `min(elapsed, keepSpinner)` — not the raw elapsed — because
    # assemble.py will cut the spinner down to keepSpinner: on the trimmed
    # timeline this leg lasts exactly pace['4b'], which is where clip 5a starts.
    # Charging the full run here would leave 5a talking over 4b after the cut.
    * def rem4 = pace['4b'] - Math.min(elapsedSince(t41), keepSpinner)
    * karate.log('q1 run took', elapsedSince(t41), 'ms; holding a further', rem4, 'ms')
    * if (rem4 > 0) delay(rem4)

    # ── SHOT 5 — the trace, read by clicking through it ─────────────────────
    # The original script's shots 5 and 6 are merged. Explaining the loop over a
    # frozen timeline was 43s of dead picture; now every explanatory clip lands
    # on a click that makes the page jump to what the step read, outlined.
    * mark(5)
    * def rowCount = karate.sizeOf(locateAll('[data-e2e=trace-row]'))
    * assert rowCount > 0
    * waitFor('[data-e2e=trace-stats]')
    * waitFor('[data-e2e=trace-model-chip]')

    # docling-agent 0.6.0 carries no per-step duration_ms → uniform bars + the
    # footnote. Clip 5e says so out loud; this logs which take you actually got.
    * def degraded = exists('[data-e2e=trace-footnote]')
    * karate.log('trace rows:', rowCount, '| per-step timing degraded:', degraded)
    * if (rowCount < 2) karate.log('WARNING: converged in one pass — a single-row timeline makes for a poor demo. Pick a question that has to explore.')
    * delay(pace['5a'])

    # First step — the page jumps to what it read first. Clicking a row calls
    # focusElement(citations[0]): the read view outlines every block the step
    # read and scrolls to the first one.
    * mark(51)
    * locateAll('[data-e2e=trace-row]')[0].click()
    * delay(pace['5b'])

    # Last step — where it committed. Indexed off locateAll rather than a
    # :nth-last-of-type selector, which would silently bind to the wrong node the
    # day the dock grows a sibling. Collapses onto row 0 when rowCount == 1;
    # harmless, and the warning above already flagged that run as a weak take.
    * mark(52)
    * def lastIdx = rowCount - 1
    * locateAll('[data-e2e=trace-row]')[lastIdx].click()
    * delay(pace['5c'])

    # Re-click the same row: focusTick bumps, so it re-scrolls even though it's
    # already focused (deliberate — see document/store.ts). Scroll away first so
    # the jump shows: that's the beat that proves the link is live.
    * click('[data-e2e=page-next]')
    * mark(53)
    * locateAll('[data-e2e=trace-row]')[lastIdx].click()
    * delay(pace['5d'])

    # Stats + footnote.
    * mark(54)
    * delay(pace['5e'])

    # ── SHOT 7 — second question, a longer walk ─────────────────────────────
    * mark(7)
    * driver.clear('[data-e2e=ask-composer-input]')
    * driver.input('[data-e2e=ask-composer-input]', q2)
    * delay(pace['7a'])
    * click('[data-e2e=ask-run-btn]')

    # Same arithmetic as shot 4 — trimmed-timeline remainder, not raw elapsed.
    * mark(71)
    * def t71 = now()
    # waitForResultCount is the purpose-built API for "wait until N of these
    # exist" — cleaner than polling karate.sizeOf, and it actually exists.
    * retry(60, 1000).waitForResultCount('[data-e2e=ask-turn-card]', 2)
    * mark(72)
    * def rem7 = pace['7b'] - Math.min(elapsedSince(t71), keepSpinner)
    * karate.log('q2 run took', elapsedSince(t71), 'ms; holding a further', rem7, 'ms')
    * if (rem7 > 0) delay(rem7)
    * mark(73)

    * def rows2 = karate.sizeOf(locateAll('[data-e2e=trace-row]'))
    * karate.log('trace rows, 2nd question:', rows2)
    * click('[data-e2e=trace-row]')
    * delay(pace['7c'])

    # ── SHOT 8 — close ──────────────────────────────────────────────────────
    # The header button closes the drawer: back to the plain read view.
    * mark(8)
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-tab][aria-expanded=false]')
    * waitUntil("!document.querySelector('[data-e2e=ask-panel]')")
    * delay(pace['8'])
    * mark(99)

    # ── Emit the timing log ─────────────────────────────────────────────────
    * def report = { marks: '#(marks)', traceRowsQ1: '#(rowCount)', traceRowsQ2: '#(rows2)', degradedTiming: '#(degraded)' }
    * karate.write(report, 'demo-timing.json')
    * karate.log('timing log →', 'target/demo-timing.json')
