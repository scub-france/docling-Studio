@ui
Feature: UI - Edit and persist Docling analysis changes

  # Needs ANALYSIS_EDITOR_ENABLED (on by default, docker-compose.yml) and the
  # editor-*.pdf fixtures from e2e/generate-test-data.py (two pages each).
  # Elements are reached in Side by side (analysis-view-twin): one row per
  # element of the page in view, addressed by the slug of its text
  # (scene/sceneModel.ts textSlug), so "Editor alpha paragraph marker." is
  # analysis-editor-twin-row-editor-alpha-paragraph-marker. A row is selected
  # with its button; the selected row of an editable element turns into the
  # text field (analysis-editor-text). page-next turns to the second page.
  # Shift-click adds to the selection: Karate has no modifier click, so that
  # click is dispatched with shiftKey from a script.
  # Read and edit share one scene: while the draft loads, the rows of the
  # analysis as parsed stay on screen, disabled. A row is therefore waited for
  # with waitForEnabled before it is clicked.
  # The Markdown shows in Side by side behind analysis-editor-markdown-switch;
  # the switch's aria-checked says which side is shown.
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl
    # The leave prompt opens a moment after the reload is asked. Accepting it
    # before it shows does nothing, and the page then stays blocked behind it:
    # ask until Chrome says a prompt was there to accept.
    * def acceptLeavePrompt =
      """
      function() {
        for (var i = 0; i < 50; i++) {
          var answer = driver.method('Page.handleJavaScriptDialog').param('accept', true).send();
          if (answer.getError() == null) return true;
          java.lang.Thread.sleep(100);
        }
        return false;
      }
      """

  @critical
  Scenario: Open the editor, save a text edit, and find it after a reload
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'
    * def replacement = 'Editor alpha critical marker.'

    # Select the paragraph in Side by side, then go back to the page: Edit text
    # in its block bar opens its text in the block panel, beside the page.
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-view-page]')
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * waitFor('[data-e2e=analysis-editor-edit-text]')
    * click('[data-e2e=analysis-editor-edit-text]')
    * waitFor('[data-e2e=analysis-editor-text-panel]')
    * match value('[data-e2e=analysis-editor-text]') == 'Editor alpha paragraph marker.'

    # Edit and save.
    * clear('[data-e2e=analysis-editor-text]')
    * input('[data-e2e=analysis-editor-text]', replacement)
    * waitFor('[data-e2e=analysis-editor-unsaved]')
    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')

    # Reload the page: the edit must come back from the server.
    * refresh()
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-critical-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-critical-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * match value('[data-e2e=analysis-editor-text]') == replacement
    * match optional('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker]').present == false

    # The saved stream holds exactly this one command.
    Given url baseUrl
    And path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysis.jobId
    When method GET
    Then status 200
    And match response.appliedThroughSequence == 1
    And match response.model.elements[*].text contains replacement

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  Scenario: Replace, merge, delete, and discard text edits
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'
    * def replacement = 'Editor alpha revised marker.'

    # Replace text and verify it survives save, browser reload, and stream history.
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * clear('[data-e2e=analysis-editor-text]')
    * input('[data-e2e=analysis-editor-text]', replacement)
    * waitFor('[data-e2e=analysis-editor-unsaved]')
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * waitFor('[data-e2e=analysis-editor-markdown]')
    * waitForEnabled('[data-e2e=analysis-editor-undo]')
    * click('[data-e2e=analysis-editor-undo]')
    * waitUntil("document.querySelector('[data-e2e=analysis-editor-markdown]').textContent.includes('Editor alpha paragraph marker.') && !document.querySelector('[data-e2e=analysis-editor-markdown]').textContent.includes('Editor alpha revised marker.')")
    * waitForEnabled('[data-e2e=analysis-editor-redo]')
    * click('[data-e2e=analysis-editor-redo]')
    * waitUntil("document.querySelector('[data-e2e=analysis-editor-markdown]').textContent.includes('Editor alpha revised marker.')")
    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-revised-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-revised-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * match value('[data-e2e=analysis-editor-text]') == replacement
    # The history lists the saved command; its label is translated, so look
    # for the revert button of sequence 1 instead of the command name.
    * click('[data-e2e=analysis-editor-history]')
    * waitFor('[data-e2e=analysis-edit-history]')
    * waitFor('[data-e2e=analysis-editor-history-toggle-1]')
    * click('[data-e2e=analysis-editor-history-close]')

    # Merge two paragraphs of the same type (#395: merge is only enabled for
    # same-type text) and verify the durable result after reload. A click
    # selects the first row, a Shift-click adds the second.
    * click('[data-e2e=analysis-editor-clear-selection]')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-revised-marker] button')
    * script("document.querySelector('[data-e2e=analysis-editor-twin-row-editor-bravo-paragraph-marker] button').dispatchEvent(new MouseEvent('click', { bubbles: true, shiftKey: true }))")
    * waitFor('[data-e2e=analysis-editor-selection-count]')
    * match text('[data-e2e=analysis-editor-selection-count]') contains '2'
    * waitForEnabled('[data-e2e=analysis-editor-merge]')
    * click('[data-e2e=analysis-editor-merge]')
    * waitFor('[data-e2e=analysis-editor-unsaved]')
    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitFor('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * waitFor('[data-e2e=analysis-editor-markdown]')
    * match text('[data-e2e=analysis-editor-markdown]') contains 'Editor alpha revised marker. Editor bravo paragraph marker.'

    # Discard is local: the saved Charlie text remains unchanged. Charlie is
    # on the second page.
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=true]')
    * click('[data-e2e=page-next]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-charlie-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-charlie-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * clear('[data-e2e=analysis-editor-text]')
    * input('[data-e2e=analysis-editor-text]', 'Editor text should be discarded.')
    * waitFor('[data-e2e=analysis-editor-unsaved]')
    * click('[data-e2e=analysis-editor-discard]')
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * waitFor('[data-e2e=analysis-editor-markdown]')
    * match text('[data-e2e=analysis-editor-markdown]') contains 'Editor charlie paragraph marker.'
    * match text('[data-e2e=analysis-editor-markdown]') !contains 'Editor text should be discarded.'

    # Persist a selected-range deletion. The range delete asks no
    # confirmation (store.queueDeleteElements), so no dialog is expected.
    # Charlie is still selected from the discarded edit: clear it first.
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=true]')
    * waitFor('[data-e2e=analysis-editor-clear-selection]')
    * click('[data-e2e=analysis-editor-clear-selection]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-charlie-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-charlie-paragraph-marker] button')
    * script("document.querySelector('[data-e2e=analysis-editor-twin-row-editor-delta-paragraph-marker] button').dispatchEvent(new MouseEvent('click', { bubbles: true, shiftKey: true }))")
    * waitFor('[data-e2e=analysis-editor-selection-count]')
    * match text('[data-e2e=analysis-editor-selection-count]') contains '2'
    * waitFor('[data-e2e=analysis-editor-delete-range]')
    * click('[data-e2e=analysis-editor-delete-range]')
    * waitFor('[data-e2e=analysis-editor-unsaved]')
    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitFor('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * waitFor('[data-e2e=analysis-editor-markdown]')
    * match text('[data-e2e=analysis-editor-markdown]') !contains 'Editor charlie paragraph marker.'
    * match text('[data-e2e=analysis-editor-markdown]') !contains 'Editor delta paragraph marker.'
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  Scenario: Move a paragraph in the reading order, change a heading level, and persist both
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-structure.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    # Read later puts the paragraph just after the one read after it. The
    # arrows show while the reading line is on (the default).
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-editor-reading-order-toggle][aria-checked=true]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-structure-one-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-structure-one-alpha-paragraph-marker] button')
    * waitForEnabled('[data-e2e=analysis-editor-move-later]')
    * click('[data-e2e=analysis-editor-move-later]')
    * waitFor('[data-e2e=analysis-editor-unsaved]')

    # Section two opens the second page: make it a level 2 heading.
    * click('[data-e2e=page-next]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-structure-section-two] button')
    * click('[data-e2e=analysis-editor-twin-row-structure-section-two] button')
    * waitFor('[data-e2e=analysis-editor-heading-level]')
    * select('[data-e2e=analysis-editor-heading-level]', '2')
    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitFor('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * waitFor('[data-e2e=analysis-editor-markdown]')
    * def savedMarkdown = text('[data-e2e=analysis-editor-markdown]')
    * assert savedMarkdown.contains('### Structure section two')
    * assert savedMarkdown.indexOf('Structure one beta paragraph marker.') < savedMarkdown.indexOf('Structure one alpha paragraph marker.')
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }

  Scenario: Recover a pending text edit after refreshing the browser
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'
    * def replacement = 'Editor alpha recovered marker.'

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * clear('[data-e2e=analysis-editor-text]')
    * input('[data-e2e=analysis-editor-text]', replacement)
    * waitFor('[data-e2e=analysis-editor-unsaved]')

    # Session storage keeps the command draft across a refresh; the native
    # beforeunload prompt is accepted as part of this recovery scenario.
    * driver.reload()
    * assert acceptLeavePrompt()
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-editor-recovered]')
    * click('[data-e2e=analysis-editor-restore-draft]')
    * waitFor('[data-e2e=analysis-editor-unsaved]')
    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')

    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-recovered-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-alpha-recovered-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * match value('[data-e2e=analysis-editor-text]') == replacement

    # Another session advances the stream while this tab has an unsaved edit.
    # The now-stale draft must not be offered or applied after refresh
    # (the stored draft's expectedAppliedThroughSequence no longer matches).
    * click('[data-e2e=page-next]')
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-charlie-paragraph-marker] button')
    * click('[data-e2e=analysis-editor-twin-row-editor-charlie-paragraph-marker] button')
    * waitFor('[data-e2e=analysis-editor-text]')
    * clear('[data-e2e=analysis-editor-text]')
    * input('[data-e2e=analysis-editor-text]', 'Editor stale draft must be rejected.')
    * waitFor('[data-e2e=analysis-editor-unsaved]')

    Given url baseUrl
    And path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysis.jobId
    When method GET
    Then status 200
    * def externalTarget = response.model.elements.find(function(e) { return e.text == 'Editor charlie paragraph marker.' })
    * match externalTarget == '#present'

    Given url baseUrl
    And path '/api/documents', docId, 'analysis-edits'
    And param analysisId = analysis.jobId
    And request { expectedAppliedThroughSequence: 1, commands: [{ type: 'replaceText', elementId: '#(externalTarget.id)', text: 'Editor external session change.' }] }
    When method POST
    Then status 200

    * driver.reload()
    * assert acceptLeavePrompt()
    * waitForEnabled('[data-e2e=analysis-edit-toggle]')
    * click('[data-e2e=analysis-edit-toggle]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    # The saved text shows once the draft has loaded: the banner would be up by then.
    * waitForEnabled('[data-e2e=analysis-editor-twin-row-editor-alpha-recovered-marker] button')
    * match optional('[data-e2e=analysis-editor-recovered]').present == false
    * waitFor('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * click('[data-e2e=analysis-editor-markdown-switch][aria-checked=false]')
    * waitFor('[data-e2e=analysis-editor-markdown]')
    * match text('[data-e2e=analysis-editor-markdown]') contains 'Editor external session change.'
    * match text('[data-e2e=analysis-editor-markdown]') !contains 'Editor stale draft must be rejected.'
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }
