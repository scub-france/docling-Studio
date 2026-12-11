@ui @regression
Feature: UI - Correct a table: its grid beside its crop (#461)

  # A table selected on the analysis page offers "Edit table" in its bar
  # (analysis-editor-edit-table). It opens the table workbench
  # (analysis-table-editor, with data-rows and data-cols) in place of the
  # scene: the crop of the page (analysis-table-crop, the cell being corrected
  # lit by analysis-table-crop-mark) beside the grid Docling understood
  # (analysis-table-grid). A cell is analysis-table-cell-<row>-<col>, counted
  # from 0, with data-row-span, data-col-span and data-header; the selected
  # one holds the text field (analysis-table-cell-input). The docked bar
  # names the selection (analysis-table-selection) and carries the
  # corrections: analysis-table-merge, -split, -insert-row, -insert-column,
  # -header, -delete-row, -delete-column. analysis-table-close, or Escape,
  # goes back to the page. Corrections are pending edits like any other.
  #
  # Uses the sample document: its fifth table ("#/tables/4", page 11) is
  # 5 x 5, with a group header wrongly merged over columns A to C.
  # Assertions avoid translated labels: the UI may be in French or English.

  Background:
    * url baseUrl
    * call read('classpath:common/helpers/empty-library.feature')
    * configure afterScenario = function(){ karate.call('classpath:common/helpers/empty-library.feature') }
    Given path '/api/sample-document'
    When method POST
    Then status 201
    * def docId = response.documentId
    * def analysisId = response.analysisId
    * def tableId = analysisId + ':#/tables/4'
    * def bench = '[data-e2e=analysis-table-editor]'
    * def cell = function(row, col){ return '[data-e2e=analysis-table-cell-' + row + '-' + col + ']' }
    * def field = '[data-e2e=analysis-table-cell-input]'
    * def selectionIs = function(name){ return "document.querySelector('[data-e2e=analysis-table-selection]').textContent.includes('" + name + "')" }
    # Empty the text field as a user would: the page hears about it.
    * def clearField = function(){ script("var f = document.querySelector('" + field + "'); f.value = ''; f.dispatchEvent(new Event('input', { bubbles: true }))") }
    # Shift-click a cell: extends the selection from the cell being edited.
    * def shiftClick = function(row, col){ script("document.querySelector('" + cell(row, col) + "').dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, shiftKey: true }))") }
    # The page of the analysis, on the table (a deep link selects it), then its draft loaded.
    * def tableUrl = uiBaseUrl + '/analyses/' + analysisId + '?ref=' + encodeURIComponent('#/tables/4') + '&page=11'
    * def waitForTable =
      """
      function() {
        waitFor('[data-e2e=parse-tab][data-draft=ready]');
        waitFor('[data-e2e=analysis-editor-block-bar]');
        waitFor('[data-e2e=analysis-editor-edit-table]');
      }
      """
    * def tableGrid =
      """
      function() {
        var response = karate.call('classpath:common/helpers/editor-model.feature', { docId: docId }).response;
        return response.model.elements.filter(function(e){ return e.id == tableId })[0].table;
      }
      """

  @critical
  Scenario: Open a table, correct a cell, save, and find it after a reload
    * driver tableUrl
    * waitForTable()
    # A table is no longer "not editable".
    * match karate.sizeOf(locateAll('[data-e2e=analysis-editor-not-editable]')) == 0

    * click('[data-e2e=analysis-editor-edit-table]')
    * waitFor(bench + "[data-rows='5'][data-cols='5']")
    # The grid takes the place of the scene: no dock, no page.
    * waitUntil("document.querySelector('[data-e2e=analysis-view-page]').offsetParent === null")
    # The crop of the page shows the table as printed.
    * waitUntil("document.querySelector('[data-e2e=analysis-table-crop] img').naturalWidth > 0")

    # Pick the cell under AWQ for 4B: its text is in the field, its box is lit on the crop.
    * click(cell(2, 2))
    * waitUntil(selectionIs('C3'))
    * waitFor('[data-e2e=analysis-table-crop-mark]')
    * match value(field) == '4.76 [ 4 . 02 , 5 . 49 ]'

    # Type the correction; Tab sends it and moves to the next cell.
    * clearField()
    * input(field, '4.76 [4.02, 5.49]')
    * input(field, Key.TAB)
    * waitUntil(selectionIs('D3'))
    * waitFor('[data-e2e=analysis-editor-unsaved]')
    * waitUntil("document.querySelector('" + cell(2, 2) + "').textContent.includes('4.76 [4.02, 5.49]')")

    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')

    # The server holds it, in the grid and in the Markdown.
    * def grid = tableGrid()
    * def corrected = karate.filter(grid.cells, function(c){ return c.row == 2 && c.col == 2 })
    * match corrected[0].text == '4.76 [4.02, 5.49]'

    # After a reload the table opens corrected.
    * driver tableUrl
    * waitForTable()
    * click('[data-e2e=analysis-editor-edit-table]')
    * waitFor(bench)
    * click(cell(2, 2))
    * waitUntil("document.querySelector('" + field + "').value == '4.76 [4.02, 5.49]'")

  Scenario: Put a group header back over its two columns
    * driver tableUrl
    * waitForTable()
    * click('[data-e2e=analysis-editor-edit-table]')
    * waitFor(bench)

    # The first cell is merged over A to C: it can be split, not merged.
    * waitUntil(selectionIs('A1'))
    * match attribute(cell(0, 0), 'data-col-span') == '3'
    * waitForEnabled('[data-e2e=analysis-table-split]')
    * match enabled('[data-e2e=analysis-table-merge]') == false
    * click('[data-e2e=analysis-table-split]')
    * waitFor(cell(0, 0) + "[data-col-span='1']")
    * waitFor(cell(0, 1))
    * waitFor(cell(0, 2))
    # Three plain cells now: nothing to split.
    * waitUntil("document.querySelector('[data-e2e=analysis-table-split]').disabled")

    # Move its text to B1, then merge B1 with C1.
    * clearField()
    * input(field, Key.TAB)
    * waitUntil(selectionIs('B1'))
    * input(field, 'MMLU, points below')
    * shiftClick(0, 2)
    * waitUntil(selectionIs('B1:C1'))
    * waitForEnabled('[data-e2e=analysis-table-merge]')
    * click('[data-e2e=analysis-table-merge]')
    * waitFor(cell(0, 1) + "[data-col-span='2']")
    * waitUntil("document.querySelector('" + field + "').value == 'MMLU, points below'")

    # Mark the second row as a header row: every cell of it, the empty slot included.
    * click(cell(1, 1))
    * waitUntil(selectionIs('B2'))
    * match attribute('[data-e2e=analysis-table-header]', 'aria-pressed') == 'false'
    * waitForEnabled('[data-e2e=analysis-table-header]')
    * click('[data-e2e=analysis-table-header]')
    * waitFor('[data-e2e=analysis-table-header][aria-pressed=true]')
    * waitFor(cell(1, 0) + '[data-header=true]')
    * waitFor(cell(1, 1) + '[data-header=true]')

    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')

    * def grid = tableGrid()
    * def group = karate.filter(grid.cells, function(c){ return c.row == 0 && c.col == 1 })
    * match group[0] contains { colSpan: 2, text: 'MMLU, points below' }
    * def first = karate.filter(grid.cells, function(c){ return c.row == 0 && c.col == 0 })
    * match first[0] contains { colSpan: 1, text: '' }
    * def second = karate.filter(grid.cells, function(c){ return c.row == 1 })
    * match second == '#[5]'
    * match each second contains { columnHeader: true }

  Scenario: Add and delete rows and columns, undo, and discard
    * driver tableUrl
    * waitForTable()
    * click('[data-e2e=analysis-editor-edit-table]')
    * waitFor(bench + "[data-rows='5'][data-cols='5']")

    # A row under 14B, filled in.
    * click(cell(4, 0))
    * waitUntil(selectionIs('A5'))
    * waitForEnabled('[data-e2e=analysis-table-insert-row]')
    * click('[data-e2e=analysis-table-insert-row]')
    * waitFor(bench + "[data-rows='6']")
    * click(cell(5, 0))
    * waitUntil(selectionIs('A6'))
    * input(field, '32B')
    * input(field, Key.ENTER)
    * waitFor('[data-e2e=analysis-editor-unsaved]')

    # A column right of the last one.
    * click(cell(2, 4))
    * waitUntil(selectionIs('E3'))
    * waitForEnabled('[data-e2e=analysis-table-insert-column]')
    * click('[data-e2e=analysis-table-insert-column]')
    * waitFor(bench + "[data-cols='6']")
    * waitFor(cell(2, 5))

    # Delete the row of 8B: the rows under it move up.
    * click(cell(3, 0))
    * waitUntil(selectionIs('A4'))
    * waitForEnabled('[data-e2e=analysis-table-delete-row]')
    * click('[data-e2e=analysis-table-delete-row]')
    * waitFor(bench + "[data-rows='5']")
    * waitUntil("document.querySelector('" + field + "').value == '14B'")

    # Delete the column just added.
    * click(cell(2, 5))
    * waitForEnabled('[data-e2e=analysis-table-delete-column]')
    * click('[data-e2e=analysis-table-delete-column]')
    * waitFor(bench + "[data-cols='5']")

    # Undo brings the column back; the table follows each step.
    * click('[data-e2e=analysis-editor-undo]')
    * waitFor(bench + "[data-cols='6']")

    # Nothing of this is saved; discarding gives the table back as it was.
    * script("window.confirm = function(){ return true }")
    * click('[data-e2e=analysis-editor-discard]')
    * waitFor(bench + "[data-rows='5'][data-cols='5']")
    * def grid = tableGrid()
    * match grid contains { rowCount: 5, colCount: 5 }
    * def eight = karate.filter(grid.cells, function(c){ return c.text == '8B' })
    * match eight == '#[1]'

  Scenario: A table Docling read without any cell says so, and is started from nothing
    # Docling sometimes finds where a table is and none of its cells: the
    # workbench then shows analysis-table-empty with analysis-table-start,
    # not an empty grid. Imported as such (common/data/fixtures), on any PDF.
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def docling = read('classpath:common/data/fixtures/empty-table.docling.json')
    Given path '/api/analyses/import'
    And request { documentId: '#(upload.docId)', document: '#(docling)' }
    When method POST
    Then status 200
    * def emptyAnalysisId = response.id

    * driver uiBaseUrl + '/analyses/' + emptyAnalysisId + '?ref=' + encodeURIComponent('#/tables/0') + '&page=1'
    * waitForTable()
    * click('[data-e2e=analysis-editor-edit-table]')
    * waitFor(bench + "[data-rows='0'][data-cols='0']")
    * waitFor('[data-e2e=analysis-table-empty]')
    * match karate.sizeOf(locateAll('[data-e2e=analysis-table-grid]')) == 0
    # No cell to name, nothing to merge, split or delete.
    * match text('[data-e2e=analysis-table-selection]') !contains 'A1'
    * match enabled('[data-e2e=analysis-table-merge]') == false
    * match enabled('[data-e2e=analysis-table-header]') == false
    * match enabled('[data-e2e=analysis-table-delete-row]') == false

    * click('[data-e2e=analysis-table-start]')
    * waitFor(bench + "[data-rows='1'][data-cols='1']")
    * waitFor('[data-e2e=analysis-table-grid]')
    * waitUntil("!document.querySelector('[data-e2e=analysis-table-empty]')")
    * waitUntil(selectionIs('A1'))
    # The correction went through: nothing was refused.
    * match karate.sizeOf(locateAll('[data-e2e=analysis-table-error]')) == 0

    * waitForEnabled('[data-e2e=analysis-table-insert-column]')
    * click('[data-e2e=analysis-table-insert-column]')
    * waitFor(bench + "[data-cols='2']")
    * waitForEnabled('[data-e2e=analysis-table-insert-row]')
    * click('[data-e2e=analysis-table-insert-row]')
    * waitFor(bench + "[data-rows='2']")

    * click(cell(0, 0))
    * waitUntil(selectionIs('A1'))
    * input(field, 'Code')
    * input(field, Key.TAB)
    * waitUntil(selectionIs('B1'))
    * input(field, 'Meaning')
    * input(field, Key.TAB)
    * waitUntil(selectionIs('A2'))

    * waitForEnabled('[data-e2e=analysis-editor-save]')
    * click('[data-e2e=analysis-editor-save]')
    * waitFor('[data-e2e=analysis-editor-saved]')

    * def saved = call read('classpath:common/helpers/editor-model.feature') { docId: '#(upload.docId)' }
    * def builtTables = karate.filter(saved.response.model.elements, function(e){ return e.type == 'table' })
    * match builtTables[0].table contains { rowCount: 2, colCount: 2 }
    * match builtTables[0].table.cells[*].text == ['Code', 'Meaning', '', '']

  Scenario: Leave the table with its button or with Escape, back on its page
    * driver tableUrl
    * waitForTable()
    * click('[data-e2e=analysis-editor-edit-table]')
    * waitFor(bench)
    * click('[data-e2e=analysis-table-close]')
    * waitUntil("!document.querySelector('[data-e2e=analysis-table-editor]')")
    # Back on the scene, the table still selected, on its page.
    * waitFor('[data-e2e=analysis-editor-edit-table]')
    * waitUntil("document.querySelector('[data-e2e=analysis-view-page]').offsetParent !== null")
    * match text('[data-e2e=analysis-editor-page-number]') contains '11'

    * click('[data-e2e=analysis-editor-edit-table]')
    * waitFor(bench)
    # A text being typed is given up by a first Escape; the next one leaves the table.
    * click(cell(2, 0))
    * input(field, ' typed')
    * input(field, Key.ESCAPE)
    * waitUntil("document.querySelector('" + field + "').value == '4B'")
    * waitFor(bench)
    * input(field, Key.ESCAPE)
    * waitUntil("!document.querySelector('[data-e2e=analysis-table-editor]')")
    * match karate.sizeOf(locateAll('[data-e2e=analysis-editor-unsaved]')) == 0
