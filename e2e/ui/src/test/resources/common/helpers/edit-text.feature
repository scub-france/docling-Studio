@ignore
Feature: Helper — Save, in the editor, a new text for one element of an analysis

  # Callable feature: finds the element whose text holds `holding`, replaces
  # its text with `text` and saves, as the editor does. `sequence` is the
  # number of edits already saved on this analysis (0 for the first).
  # Usage: * call read('classpath:common/helpers/edit-text.feature') { docId: '#(docId)', analysisId: '#(analysisId)', holding: 'water filter', text: 'New text.', sequence: 0 }
  # Returns: { response } of the save, and `element`, the element as it was.

  Scenario:
    Given url baseUrl
    And path '/api/documents', docId, 'analysis-editor'
    And param analysisId = analysisId
    When method GET
    Then status 200
    * def element = karate.filter(response.model.elements, function(e){ return e.text && e.text.indexOf(holding) >= 0 })[0]
    Given path '/api/documents', docId, 'analysis-edits'
    And param analysisId = analysisId
    And request { commands: [{ type: 'replaceText', elementId: '#(element.id)', text: '#(text)' }], expectedAppliedThroughSequence: '#(sequence)' }
    When method POST
    Then status 200
