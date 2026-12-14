@ui @regression
Feature: UI - Ask: a question, and the page answers (#462)

  # The Ask button of the analysis page (ask-tab) opens the panel (ask-panel,
  # with data-level = find | answer). Before any question it shows the
  # invitation (ask-invitation) and starter questions (ask-starter). A
  # question is typed in ask-composer-input and sent with ask-run-btn; the
  # chip ask-scope says what it is about (data-scope = document, or the ref
  # of the selected section, cleared with ask-scope-clear). Each answer is an
  # ask-turn (data-state = running | done | error, data-level, data-found),
  # with the strip of sections (ask-strip, ask-strip-status), the candidates
  # (ask-candidates-toggle, ask-candidate with data-ref and data-read,
  # ask-also-read), and, when a model wrote it, the answer (ask-answer), its
  # marks (ask-cite, data-n) and its sources (ask-source, data-n,
  # data-verified). Without a model the panel says so (ask-find-note). On the
  # page, the quoted words are highlighted (ask-mark) and flagged in the
  # margin (ask-flag). ask-clear empties the conversation.
  #
  # Ask is hidden by default: every scenario here needs a backend started
  # with ASK_MODE=visible, and ASK_RANKER=lexical so the ranking does not
  # depend on a model file.
  # - @env=ask-find: no model (REASONING_ENABLED unset).
  # - @env=ask-stub: ASK_CHAT_MODEL=stub, a deterministic model that quotes
  #   the first sentence it was given and says "not found" to a question
  #   holding the word "nowhere".
  # The manual of common/data/fixtures/manual.docling.json is imported as the
  # analysis: a title, a preamble and four sections (Installation,
  # Maintenance, Warranty, Safety) over two pages.
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'medium.pdf' }
    * def docId = upload.docId
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/cleanup.feature', { docId: docId }) }
    * def manual = read('classpath:common/data/fixtures/manual.docling.json')
    Given path '/api/analyses/import'
    And request { documentId: '#(docId)', document: '#(manual)' }
    When method POST
    Then status 200
    * def analysisId = response.id
    * def lastTurn = '[data-e2e=ask-turn]:last-of-type'
    * def count = function(selector){ return karate.sizeOf(locateAll(selector)) }
    # Type a question and send it, then wait for the turn to end.
    * def askQuestion =
      """
      function(text) {
        var before = karate.sizeOf(locateAll('[data-e2e=ask-turn]'));
        input('[data-e2e=ask-composer-input]', text);
        waitForEnabled('[data-e2e=ask-run-btn]');
        click('[data-e2e=ask-run-btn]');
        waitUntil("document.querySelectorAll('[data-e2e=ask-turn]').length == " + (before + 1));
        waitUntil("Array.from(document.querySelectorAll('[data-e2e=ask-turn]')).pop().dataset.state == 'done'");
      }
      """
    * def lastTurnData = function(name){ return script("Array.from(document.querySelectorAll('[data-e2e=ask-turn]')).pop().dataset." + name) }

  @env=ask-find
  Scenario: Without a model, Ask finds where the document speaks of it, and keeps the conversation
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-panel][data-level=find]')
    # Before any question: the invitation, with questions ready to send.
    * waitFor('[data-e2e=ask-invitation]')
    * assert count('[data-e2e=ask-starter]') >= 1
    * match attribute('[data-e2e=ask-scope]', 'data-scope') == 'document'

    * askQuestion('How often should the water filter be replaced?')
    * match lastTurnData('level') == 'find'
    * match lastTurnData('found') == 'true'
    * match text('[data-e2e=ask-question]') contains 'water filter'
    # No model wrote an answer, and the panel says so instead of pretending.
    * waitFor('[data-e2e=ask-find-note]')
    * match count('[data-e2e=ask-answer]') == 0
    * match count('[data-e2e=ask-source]') == 0
    # The sections it found: the first one is the one about the filter, and it was read.
    * waitFor('[data-e2e=ask-strip]')
    * assert count("[data-e2e=ask-candidate][data-read='true']") >= 1
    * match text("[data-e2e=ask-candidate][data-read='true']") contains 'Maintenance'
    * match count('[data-e2e=ask-invitation]') == 0

    # The conversation belongs to the analysis: it is there after a reload.
    * refresh()
    * waitFor('[data-e2e=parse-tab]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-panel]')
    * waitFor('[data-e2e=ask-turn]')
    * match count('[data-e2e=ask-question]') == 1
    * match text('[data-e2e=ask-question]') contains 'water filter'

    # Clearing it brings the invitation back, and the server forgets it.
    * script("window.confirm = function(){ return true }")
    * click('[data-e2e=ask-clear]')
    * waitFor('[data-e2e=ask-invitation]')
    Given path '/api/analyses', analysisId, 'ask', 'thread'
    When method GET
    Then status 200
    And match response.messages == []

  @env=ask-find
  Scenario: A starter question is one click away
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-starter]')
    * click('[data-e2e=ask-starter]')
    * waitFor('[data-e2e=ask-turn]')
    * waitUntil("Array.from(document.querySelectorAll('[data-e2e=ask-turn]')).pop().dataset.state == 'done'")
    * match count('[data-e2e=ask-question]') == 1

  @env=ask-find
  Scenario: "Also read" opens a section the ranking left out
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-panel]')
    * askQuestion('How often should the water filter be replaced?')
    * if (count('[data-e2e=ask-also-read]') == 0) click('[data-e2e=ask-candidates-toggle]')
    * waitFor('[data-e2e=ask-also-read]')
    * def offered = script("document.querySelector(\"[data-e2e=ask-candidate][data-read='false']\").dataset.ref")
    * click("[data-e2e=ask-candidate][data-read='false'] [data-e2e=ask-also-read]")
    # The section is read: it shows as read in the answer that follows.
    * waitUntil("Array.from(document.querySelectorAll(\"[data-e2e=ask-candidate][data-read='true']\")).some(function(c){ return c.dataset.ref == '" + offered + "' })")

  @env=ask-find
  Scenario: The selected section becomes what the question is about
    Given path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysisId
    When method GET
    Then status 200
    * def warranty = karate.filter(response.model.elements, function(e){ return e.text && e.text.indexOf('compressor is covered') >= 0 })[0]

    * driver uiBaseUrl + '/analyses/' + analysisId + '?ref=' + encodeURIComponent(warranty.selfRef) + '&page=2'
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-panel]')
    # The chip names the section of the selected block, not the whole document.
    * waitUntil("document.querySelector('[data-e2e=ask-scope]').dataset.scope != 'document'")

    * askQuestion('How often should the water filter be replaced?')
    # Only that section was a candidate, and only it was read.
    * match count('[data-e2e=ask-candidate]') == 1
    * match text('[data-e2e=ask-candidate]') contains 'Warranty'

    * click('[data-e2e=ask-scope-clear]')
    * waitFor("[data-e2e=ask-scope][data-scope=document]")

  @env=ask-stub
  Scenario: With a model, the answer arrives with its quotes, checked, and a source leads to its page
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-panel][data-level=answer]')

    * askQuestion('How long is the compressor covered?')
    * match lastTurnData('level') == 'answer'
    * match lastTurnData('found') == 'true'
    * waitFor('[data-e2e=ask-answer]')
    * match count('[data-e2e=ask-find-note]') == 0
    # The answer carries a numbered mark, and the source it points to is verified.
    * waitFor("[data-e2e=ask-cite][data-n='1']")
    * waitFor("[data-e2e=ask-source][data-n='1'][data-verified='true']")
    * match text("[data-e2e=ask-source][data-n='1']") contains 'compressor'
    # The model's own marker syntax never reaches the reader.
    * match text('[data-e2e=ask-answer]') !contains '[E'

    # The source is on page 2: clicking it brings that page, with its flag in the margin.
    * click("[data-e2e=ask-source][data-n='1']")
    * waitUntil("document.querySelector('[data-e2e=analysis-editor-page-number]').textContent.indexOf('2') >= 0")
    * waitFor("[data-e2e=ask-flag][data-n='1']")

  @env=ask-stub
  Scenario: "Not found" is an answer too
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-panel]')
    * askQuestion('Is the unit sold nowhere else?')
    * match lastTurnData('found') == 'false'
    * waitFor('[data-e2e=ask-not-found]')
    * match count('[data-e2e=ask-source]') == 0
    * match count('[data-e2e=ask-error]') == 0

  @env=ask-stub
  Scenario: On a real PDF, the quoted words are highlighted on the page
    * call read('classpath:common/helpers/empty-library.feature')
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def sampleAnalysis = response.analysisId
    * driver uiBaseUrl + '/analyses/' + sampleAnalysis
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * click('[data-e2e=ask-tab]')
    * waitFor('[data-e2e=ask-panel]')
    * askQuestion('What is the abstract about?')
    * waitFor("[data-e2e=ask-source][data-verified='true']")
    * click("[data-e2e=ask-source][data-verified='true']")
    # The words themselves are under the pen, where the PDF has them.
    * waitFor('[data-e2e=ask-mark]')
    * waitFor('[data-e2e=ask-flag]')
    * call read('classpath:common/helpers/empty-library.feature')

  @envnot=ask-find,ask-stub
  Scenario: Ask is not offered while ASK_MODE hides it
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab]')
    * match count('[data-e2e=ask-tab]') == 0
    * match count('[data-e2e=ask-panel]') == 0
