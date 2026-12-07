@ui @regression
Feature: UI — Parse view Properties panel (#265)

  # Selecting a node in the Structure tree fills the right-side
  # Properties panel.

  Background:
    * url baseUrl

  Scenario: Select a node → Properties populated
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def docId = upload.docId

    Given url baseUrl
    And path '/api/analyses'
    And request { documentId: '#(docId)', chunkingOptions: { chunkerType: 'hybrid', maxTokens: 256, mergePeers: true, repeatTableHeader: true } }
    When method POST
    Then status 200
    * def analysisId = response.id

    Given url baseUrl
    And path '/api/analyses', analysisId
    And retry until response.status == 'COMPLETED' || response.status == 'FAILED'
    When method GET
    Then status 200
    And match response.status == 'COMPLETED'

    # The Parse view is on the analysis page: /analyses/:id shows the analysis
    # parse view; Structure and Properties drawers start folded.
    * driver uiBaseUrl + '/analyses/' + analysisId
    * waitFor('[data-e2e=parse-tab]')
    * click('[data-e2e=structure-drawer-toggle]')
    * click('[data-e2e=properties-drawer-toggle]')
    * waitFor('[data-e2e=element-properties]')

    # Empty state visible before any selection.
    * waitFor('[data-e2e=element-properties-empty]')

    # Click the first tree node — Properties should populate, empty
    # state should disappear. waitUntil(js), not retry().until(...): see
    # e2e/CONVENTIONS.md.
    * waitFor('[data-e2e=tree-node-row]')
    * click('[data-e2e=tree-node-row]')
    * waitUntil("!document.querySelector('[data-e2e=element-properties-empty]')")
    * waitFor('[data-e2e=properties-extracted-text]')

    * call read('classpath:common/helpers/cleanup-by-name.feature') { filename: 'small.pdf' }
