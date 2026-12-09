@ui @regression
Feature: UI — Docs library: analyse several documents at once (#354)

  # Select documents in /docs and click Analyze: one analysis starts per
  # document, and each row follows its own (doc-analysis-status, with
  # data-status) until it ends, without a reload and without leaving the
  # library (#460: no other page lists the analyses).

  Background:
    * url baseUrl

  Scenario: Select two documents → Analyze → both analyses complete on their rows
    * def small = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def medium = call read('classpath:common/helpers/upload.feature') { file: 'medium.pdf' }

    # The selection is the UI action under test, so it goes through the page.
    * driver uiBaseUrl + '/docs'
    * waitFor('[data-e2e=docs-table]')
    * click("[data-doc-id='" + small.docId + "'] [data-e2e=doc-select]")
    * click("[data-doc-id='" + medium.docId + "'] [data-e2e=doc-select]")
    * waitFor('[data-e2e=docs-bulk-bar]')
    * click('[data-e2e=docs-analyze-selected]')

    # A first analysis can take minutes while the models load: longer budget.
    * retry(300, 1000).waitFor("[data-doc-id='" + small.docId + "'] [data-e2e=doc-analysis-status][data-status=COMPLETED]")
    * retry(300, 1000).waitFor("[data-doc-id='" + medium.docId + "'] [data-e2e=doc-analysis-status][data-status=COMPLETED]")
    * match script("location.pathname") == '/docs'
    # The selection is spent: nothing stays selected once every analysis started.
    * waitUntil("!document.querySelector('[data-e2e=docs-bulk-bar]')")

    * call read('classpath:common/helpers/cleanup-by-name.feature') { filename: 'small.pdf' }
    * call read('classpath:common/helpers/cleanup-by-name.feature') { filename: 'medium.pdf' }
