@ui @regression
Feature: UI - Extracted text reads in Side by side

  # The Properties panel is gone with the old Parse view: the text Docling
  # extracted for an element now reads in Side by side, one row per element of
  # the page in view, beside the page. Rows are addressed by the slug of their
  # text (scene/sceneModel.ts textSlug). Uses editor-text.pdf from
  # e2e/generate-test-data.py, whose paragraphs carry known marker sentences.

  Background:
    * url baseUrl

  Scenario: Side by side → the row of a paragraph reads its extracted text
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-text.pdf' }
    * def docId = upload.docId
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(docId)' }
    * match analysis.response.status == 'COMPLETED'

    # The text reads on the analysis page: /docs/:id shows the document viewer
    # only, since #352.
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=parse-tab]')
    * waitFor('[data-e2e=analysis-view-twin]')
    * click('[data-e2e=analysis-view-twin]')
    * waitFor('[data-e2e=analysis-view-twin][aria-pressed=true]')

    # The row holds the extracted text itself, not a label.
    * def row = '[data-e2e=analysis-editor-twin-row-editor-alpha-paragraph-marker]'
    * waitFor(row)
    * match text(row) contains 'Editor alpha paragraph marker.'

    # Selecting the row keeps its text in place: the analysis is editable as it
    # is, so the row becomes the text field, holding the same text, and the
    # edit bar comes up.
    * waitFor('[data-e2e=parse-tab][data-draft=ready]')
    * click(row + ' button')
    * waitFor('[data-e2e=analysis-editor-block-bar]')
    * waitFor(row + ' [data-e2e=analysis-editor-text]')
    * match value(row + ' [data-e2e=analysis-editor-text]') == 'Editor alpha paragraph marker.'

    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(docId)' }
