@regression
Feature: Table correction — edit the cells and the structure of a table (#461)

  # A table element of the editor model carries its grid (`table`: rowCount,
  # colCount, cells with row, col, rowSpan, colSpan, text, columnHeader,
  # rowHeader, bbox) and supports one command, `editTable`, whose `operation`
  # names the correction: setCellText, mergeCells, splitCell, insertRow,
  # deleteRow, insertColumn, deleteColumn, setHeaderRow. Rows and columns
  # count from 0. Corrections are previewed, saved, listed in the history and
  # reverted like any other edit.
  #
  # Most scenarios use the sample document (no conversion to wait for): its
  # fifth table, "#/tables/4", is 5 x 5 and was read with a real mistake, the
  # group header "MMLU, points" merged over columns A to C instead of B to C.

  Background:
    * url baseUrl
    * call read('classpath:common/helpers/drop-sample.feature')
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/drop-sample.feature') }
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def docId = response.documentId
    * def analysisId = response.analysisId
    * def tableId = analysisId + ':#/tables/4'
    * def tableOf = function(body){ return body.model.elements.filter(function(e){ return e.id == tableId })[0] }
    * def cellAt = function(table, row, col){ return table.cells.filter(function(c){ return c.row <= row && row < c.row + c.rowSpan && c.col <= col && col < c.col + c.colSpan })[0] }
    * def edit = function(fields){ var command = { type: 'editTable', elementId: tableId }; for (var key in fields) command[key] = fields[key]; return command }

  Scenario: A table carries its grid, and says how it is corrected
    Given path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200
    * def element = tableOf(response)
    And match element.type == 'table'
    And match element.supportedOperations == ['editTable']
    And match element.nonEditableReason == '#null'
    And match element.table contains { rowCount: 5, colCount: 5 }
    And match each element.table.cells == { row: '#number', col: '#number', rowSpan: '#number', colSpan: '#number', text: '#string', columnHeader: '#boolean', rowHeader: '#boolean', bbox: '##[4] #number' }
    # The mistake Docling made here: the group header starts one column too early.
    * def group = cellAt(element.table, 0, 0)
    And match group contains { row: 0, col: 0, colSpan: 3, text: 'MMLU, points', columnHeader: true }
    # Every other element has no grid.
    * def others = karate.filter(response.model.elements, function(e){ return e.type != 'table' && e.type != 'document_index' })
    And match each others contains { table: '#null' }

  Scenario: Correct the text of a cell: preview, save, find it in every export
    * def command = edit({ operation: 'setCellText', row: 2, col: 2, text: '4.76 [4.02, 5.49]' })

    Given path '/api/documents', docId, 'analysis-edits', 'preview'
    And request { commands: ['#(command)'], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200
    And match cellAt(tableOf(response).table, 2, 2).text == '4.76 [4.02, 5.49]'
    And match response.result.contentMarkdown contains '4.76 [4.02, 5.49]'

    # A preview saves nothing.
    Given path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200
    And match cellAt(tableOf(response).table, 2, 2).text == '4.76 [ 4 . 02 , 5 . 49 ]'

    Given path '/api/documents', docId, 'analysis-edits'
    And request { commands: ['#(command)'], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200
    And match response.appliedThroughSequence == 1

    Given path '/api/documents', docId, 'export'
    And param format = 'md'
    And param edited = true
    And param analysisId = analysisId
    When method GET
    Then status 200
    And match response contains '4.76 [4.02, 5.49]'
    And match response !contains '4.76 [ 4 . 02 , 5 . 49 ]'

    Given path '/api/documents', docId, 'export'
    And param format = 'json'
    And param edited = true
    And param analysisId = analysisId
    When method GET
    Then status 200
    And match response.tables[4].data.grid[2][2].text == '4.76 [4.02, 5.49]'

    # The history names the correction with every key of the command.
    Given path '/api/documents', docId, 'analysis-edits', 'history'
    When method GET
    Then status 200
    And match response == '#[1]'
    And match response[0] contains { commandType: 'editTable', sequence: 1, active: true }
    And match response[0].payload == { elementId: '#(tableId)', operation: 'setCellText', row: 2, col: 2, rowSpan: '#null', colSpan: '#null', text: '4.76 [4.02, 5.49]', header: '#null' }

  Scenario: Put a group header back over its two columns, and mark the header row
    * def corrections =
      """
      [
        { operation: 'splitCell', row: 0, col: 0 },
        { operation: 'setCellText', row: 0, col: 0, text: '' },
        { operation: 'setCellText', row: 0, col: 1, text: 'MMLU, points below' },
        { operation: 'mergeCells', row: 0, col: 1, rowSpan: 1, colSpan: 2 },
        { operation: 'setHeaderRow', row: 1, header: true }
      ]
      """
    * def commands = karate.map(corrections, edit)
    Given path '/api/documents', docId, 'analysis-edits'
    And request { commands: '#(commands)', expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200
    And match response.appliedThroughSequence == 5

    Given path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200
    * def table = tableOf(response).table
    And match table contains { rowCount: 5, colCount: 5 }
    And match cellAt(table, 0, 0) contains { col: 0, colSpan: 1, text: '' }
    And match cellAt(table, 0, 2) contains { col: 1, colSpan: 2, text: 'MMLU, points below', columnHeader: true }
    # The second row is a header from end to end, the slot Docling left empty included.
    * def second = karate.filter(table.cells, function(c){ return c.row == 1 })
    And match second == '#[5]'
    And match each second contains { columnHeader: true }
    And match response.result.contentMarkdown contains 'MMLU, points below'

  Scenario: Add and remove rows and columns; merged cells follow
    * def corrections =
      """
      [
        { operation: 'insertRow', row: 5 },
        { operation: 'setCellText', row: 5, col: 0, text: '32B' },
        { operation: 'insertColumn', col: 1 },
        { operation: 'deleteRow', row: 3 }
      ]
      """
    * def commands = karate.map(corrections, edit)
    Given path '/api/documents', docId, 'analysis-edits', 'preview'
    And request { commands: '#(commands)', expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200
    * def table = tableOf(response).table
    And match table contains { rowCount: 5, colCount: 6 }
    # The column was inserted inside the group header, which grew with it.
    And match cellAt(table, 0, 0) contains { colSpan: 4, text: 'MMLU, points' }
    And match cellAt(table, 4, 0).text == '32B'
    And match cellAt(table, 2, 0).text == '4B'
    And match cellAt(table, 3, 0).text == '14B'
    # The row of 8B is gone from this table (other tables of the paper have one).
    * def leftovers = karate.filter(table.cells, function(c){ return c.text == '8B' })
    And match leftovers == []

  Scenario: Revert a saved correction in the history, and bring it back
    * def command = edit({ operation: 'deleteColumn', col: 4 })
    Given path '/api/documents', docId, 'analysis-edits'
    And request { commands: ['#(command)'], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    Given path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200
    And match tableOf(response).table.colCount == 4

    Given path '/api/documents', docId, 'analysis-edits', 'history', 1
    And request { active: false, expectedAppliedThroughSequence: 1 }
    When method PATCH
    Then status 200
    And match tableOf(response).table.colCount == 5

    Given path '/api/documents', docId, 'analysis-edits', 'history', 1
    And request { active: true, expectedAppliedThroughSequence: 2 }
    When method PATCH
    Then status 200
    And match tableOf(response).table.colCount == 4

  Scenario: A corrected table turns its verified page to modified since
    Given path '/api/analyses', analysisId, 'page-reviews', 11
    When method PUT
    Then status 200
    And match response.verifiedCount == 1

    * def command = edit({ operation: 'setCellText', row: 4, col: 0, text: '14 B' })
    Given path '/api/documents', docId, 'analysis-edits'
    And request { commands: ['#(command)'], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    Given path '/api/analyses', analysisId, 'page-reviews'
    When method GET
    Then status 200
    And match response.pages == [{ pageNumber: 11, verifiedAt: '#string', modifiedSince: true, verifiedByUserId: '#null', verifiedByName: '#null' }]

  Scenario Outline: A correction the table cannot take is refused, and saves nothing: <case>
    * def command = edit(<fields>)
    Given path '/api/documents', docId, 'analysis-edits'
    And request { commands: ['#(command)'], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 400
    And match response.detail contains '<reason>'

    Given path '/api/documents', docId, 'analysis-edits', 'history'
    When method GET
    Then status 200
    And match response == '#[0]'

    Examples:
      | case                          | fields                                                              | reason                      |
      | a cell outside the table      | { operation: 'setCellText', row: 9, col: 0, text: 'x' }             | has no cell                 |
      | a merge cutting a merged cell | { operation: 'mergeCells', row: 0, col: 2, rowSpan: 2, colSpan: 1 } | cuts through a merged cell  |
      | splitting a plain cell        | { operation: 'splitCell', row: 2, col: 2 }                          | not merged                  |
      | a row the table does not have | { operation: 'deleteRow', row: 7 }                                  | no row 8                    |

  Scenario Outline: A command missing what its operation needs is a 422: <case>
    * def command = edit(<fields>)
    Given path '/api/documents', docId, 'analysis-edits', 'preview'
    And request { commands: ['#(command)'], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 422

    Examples:
      | case                     | fields                                                |
      | a cell text without text | { operation: 'setCellText', row: 0, col: 0 }          |
      | a merge without spans    | { operation: 'mergeCells', row: 0, col: 0 }           |
      | a row without its number | { operation: 'insertRow' }                            |
      | an unknown operation     | { operation: 'paintCell', row: 0, col: 0 }            |
      | a negative row           | { operation: 'deleteRow', row: -1 }                   |

  Scenario: The table cannot lose its last row
    * def commands = karate.repeat(5, function(i){ return edit({ operation: 'deleteRow', row: 0 }) })
    Given path '/api/documents', docId, 'analysis-edits', 'preview'
    And request { commands: '#(commands)', expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 400
    And match response.detail contains 'last row'

  Scenario: A text command still refuses a table, and a table command a paragraph
    Given path '/api/documents', docId, 'analysis-edits', 'preview'
    And request { commands: [{ type: 'replaceText', elementId: '#(tableId)', text: 'x' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 400

    Given path '/api/documents', docId, 'analysis-editor'
    When method GET
    Then status 200
    * def paragraph = karate.filter(response.model.elements, function(e){ return e.type == 'text' })[0]
    Given path '/api/documents', docId, 'analysis-edits', 'preview'
    And request { commands: [{ type: 'editTable', elementId: '#(paragraph.id)', operation: 'deleteRow', row: 0 }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 400
    And match response.detail contains 'requires a table element'

  Scenario: A table Docling read without any cell is built from nothing
    # Docling sometimes finds where a table is and none of its cells: 0 rows,
    # 0 columns. Imported here as such (common/data/fixtures), on any PDF.
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def docling = read('classpath:common/data/fixtures/empty-table.docling.json')
    Given path '/api/analyses/import'
    And request { documentId: '#(upload.docId)', document: '#(docling)' }
    When method POST
    Then status 200
    * def emptyId = response.id + ':#/tables/0'
    * def onEmpty = function(fields){ var command = { type: 'editTable', elementId: emptyId }; for (var key in fields) command[key] = fields[key]; return command }
    * def emptyTable = function(body){ return body.model.elements.filter(function(e){ return e.id == emptyId })[0] }

    Given path '/api/documents', upload.docId, 'analysis-editor'
    When method GET
    Then status 200
    And match emptyTable(response) contains { type: 'table', supportedOperations: ['editTable'] }
    And match emptyTable(response).table == { rowCount: 0, colCount: 0, cells: [] }

    # There is no row to put one under: only the start of the table takes a first row.
    * def command = onEmpty({ operation: 'insertRow', row: 1 })
    Given path '/api/documents', upload.docId, 'analysis-edits', 'preview'
    And request { commands: ['#(command)'], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 400
    And match response.detail contains 'cannot be inserted at position 2'

    # The first row brings the first column; then the grid grows and fills.
    * def corrections =
      """
      [
        { operation: 'insertRow', row: 0 },
        { operation: 'insertColumn', col: 1 },
        { operation: 'insertRow', row: 1 },
        { operation: 'setCellText', row: 0, col: 0, text: 'Code' },
        { operation: 'setCellText', row: 0, col: 1, text: 'Meaning' },
        { operation: 'setCellText', row: 1, col: 0, text: 'E1' },
        { operation: 'setCellText', row: 1, col: 1, text: 'Stand-by' },
        { operation: 'setHeaderRow', row: 0, header: true }
      ]
      """
    * def commands = karate.map(corrections, onEmpty)
    Given path '/api/documents', upload.docId, 'analysis-edits'
    And request { commands: '#(commands)', expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200
    And match response.appliedThroughSequence == 8

    Given path '/api/documents', upload.docId, 'analysis-editor'
    When method GET
    Then status 200
    * def built = emptyTable(response).table
    And match built contains { rowCount: 2, colCount: 2 }
    And match built.cells[*].text == ['Code', 'Meaning', 'E1', 'Stand-by']
    And match built.cells[*].columnHeader == [true, true, false, false]
    And match response.result.contentMarkdown contains 'Stand-by'
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(upload.docId)' }

  Scenario: A table converted from a PDF gets a grid too, and is corrected the same way
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'editor-readonly.pdf' }
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(upload.docId)' }
    * match analysis.response.status == 'COMPLETED'

    Given path '/api/documents', upload.docId, 'analysis-editor'
    When method GET
    Then status 200
    * def tables = karate.filter(response.model.elements, function(e){ return e.type == 'table' })
    * match tables == '#[1]'
    * def converted = tables[0]
    And match converted.supportedOperations == ['editTable']
    And match converted.table.colCount == 2
    And assert converted.table.rowCount >= 2
    * def first = converted.table.cells[0]

    Given path '/api/documents', upload.docId, 'analysis-edits'
    And request { commands: [{ type: 'editTable', elementId: '#(converted.id)', operation: 'setCellText', row: '#(first.row)', col: '#(first.col)', text: 'Corrected header' }], expectedAppliedThroughSequence: 0 }
    When method POST
    Then status 200

    Given path '/api/documents', upload.docId, 'export'
    And param format = 'md'
    And param edited = true
    And param analysisId = analysis.jobId
    When method GET
    Then status 200
    And match response contains 'Corrected header'
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(upload.docId)' }
