@regression
Feature: Tags on documents (#485)

  # POST /api/documents/tags puts a tag on several documents at once, and
  # POST /api/documents/tags/remove takes it off; both answer 204 and can be
  # repeated. Labels that differ only by case, accents or spacing are one
  # tag, shown under the label first typed. GET /api/tags lists the tags a
  # document carries, with their counts; GET /api/documents gives each
  # document its labels. Tags are shared by the whole library: every scenario
  # uses names of its own, and its documents take their tags with them.

  Background:
    * url baseUrl
    * def suffix = java.util.UUID.randomUUID().toString().substring(0, 8)
    * def label = 'Contrats ' + suffix
    * def key = 'contrats ' + suffix
    * def tagOf = function(list, key){ return list.filter(function(t){ return t.key == key }) }
    * def labelsOf = function(list, docId){ return list.filter(function(d){ return d.id == docId })[0].tags }
    * def first = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def second = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def docIds = [ '#(first.docId)', '#(second.docId)' ]
    * configure afterScenario =
      """
      function(){
        karate.call('classpath:common/helpers/cleanup.feature', { docId: first.docId });
        karate.call('classpath:common/helpers/cleanup.feature', { docId: second.docId });
      }
      """

  Scenario: A tag is put on several documents at once, and putting it again changes nothing
    Given path '/api/documents/tags'
    And request { documentIds: '#(docIds)', tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/documents/tags'
    And request { documentIds: '#(docIds)', tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == [{ key: '#(key)', label: '#(label)', count: 2 }]

    Given path '/api/documents'
    When method GET
    Then status 200
    And match labelsOf(response, first.docId) == ['#(label)']
    And match labelsOf(response, second.docId) == ['#(label)']

  Scenario: A tag is taken off several documents at once, and taking it off again changes nothing
    Given path '/api/documents/tags'
    And request { documentIds: '#(docIds)', tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/documents/tags/remove'
    And request { documentIds: ['#(first.docId)'], tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == [{ key: '#(key)', label: '#(label)', count: 1 }]

    # Taken off its last document, the tag is gone.
    Given path '/api/documents/tags/remove'
    And request { documentIds: '#(docIds)', tag: '#(label)' }
    When method POST
    Then status 204
    Given path '/api/documents/tags/remove'
    And request { documentIds: '#(docIds)', tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == []

    Given path '/api/documents'
    When method GET
    Then status 200
    And match labelsOf(response, first.docId) == []
    And match labelsOf(response, second.docId) == []

  Scenario: Case and accents do not make another tag, and the first label typed is the one shown
    Given path '/api/documents/tags'
    And request { documentIds: ['#(first.docId)'], tag: '#(label)' }
    When method POST
    Then status 204
    Given path '/api/documents/tags'
    And request { documentIds: ['#(second.docId)'], tag: '#("  contrâts " + suffix)' }
    When method POST
    Then status 204
    Given path '/api/documents/tags'
    And request { documentIds: '#(docIds)', tag: '#("CONTRATS " + suffix)' }
    When method POST
    Then status 204

    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == [{ key: '#(key)', label: '#(label)', count: 2 }]

    Given path '/api/documents'
    When method GET
    Then status 200
    And match labelsOf(response, second.docId) == ['#(label)']

    # Any writing names the tag to take off.
    Given path '/api/documents/tags/remove'
    And request { documentIds: '#(docIds)', tag: '#("contrâts " + suffix)' }
    When method POST
    Then status 204
    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == []

  Scenario: Deleting a document deletes its tags
    Given path '/api/documents/tags'
    And request { documentIds: '#(docIds)', tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/documents', first.docId
    When method DELETE
    Then status 204

    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == [{ key: '#(key)', label: '#(label)', count: 1 }]

    # Gone with its last document.
    Given path '/api/documents', second.docId
    When method DELETE
    Then status 204
    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == []

  Scenario: Tagging leaves the lifecycle state of a document as it was
    Given path '/api/documents', first.docId
    When method GET
    Then status 200
    * def before = response

    Given path '/api/documents/tags'
    And request { documentIds: '#(docIds)', tag: '#(label)' }
    When method POST
    Then status 204
    Given path '/api/documents/tags/remove'
    And request { documentIds: ['#(second.docId)'], tag: '#(label)' }
    When method POST
    Then status 204

    Given path '/api/documents', first.docId
    When method GET
    Then status 200
    And match response.lifecycleState == before.lifecycleState
    And match response.lifecycleStateAt == before.lifecycleStateAt

  Scenario Outline: What cannot be tagged is refused, on and off: <case>
    * def bodies =
      """
      {
        unknownDocument: { documentIds: ['#(first.docId)', 'no-such-document'], tag: '#(label)' },
        emptyTag: { documentIds: '#(docIds)', tag: '   ' },
        longTag: { documentIds: '#(docIds)', tag: '#(label + " and far too many characters for one tag")' },
        noDocument: { documentIds: [], tag: '#(label)' },
        noTag: { documentIds: '#(docIds)' }
      }
      """
    Given path '/api/documents/tags'
    And request bodies['<body>']
    When method POST
    Then status 422

    Given path '/api/documents/tags/remove'
    And request bodies['<body>']
    When method POST
    Then status 422

    # Nothing was written, not even on the documents that exist.
    Given path '/api/tags'
    When method GET
    Then status 200
    And match tagOf(response, key) == []

    Examples:
      | case                                 | body            |
      | a document that does not exist       | unknownDocument |
      | a tag made of spaces                 | emptyTag        |
      | a tag longer than 40 characters      | longTag         |
      | no document named                    | noDocument      |
      | no tag named                         | noTag           |
