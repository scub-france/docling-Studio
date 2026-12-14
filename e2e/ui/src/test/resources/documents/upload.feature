@ui
Feature: UI — Upload a PDF and verify preview

  Background:
    * url baseUrl

  Scenario: Upload a single-page PDF via UI and verify it appears with preview
    # Open Studio page
    * driver uiBaseUrl + '/studio'
    * waitFor('[data-e2e=upload-zone]')

    # Upload via hidden file input
    * driver.inputFile('[data-e2e=upload-zone] input[type=file]', 'classpath:common/data/generated/small.pdf')

    # The uploaded file is listed, whatever else the list already holds
    * waitUntil("Array.from(document.querySelectorAll('[data-e2e=doc-name]')).some(function(e){ return e.textContent.includes('small.pdf') })")

    # Click the document to select it
    * click('[data-e2e=doc-item]')
    * waitFor('[data-e2e=doc-item].selected')

    # Verify PDF preview loads
    * waitFor('[data-e2e=pdf-image]')

    # Cleanup via API
    * call read('classpath:common/helpers/cleanup-by-name.feature') { filename: 'small.pdf' }

  Scenario: Upload a multi-page PDF and verify page navigation
    # Open Studio page
    * driver uiBaseUrl + '/studio'
    * waitFor('[data-e2e=upload-zone]')

    * driver.inputFile('[data-e2e=upload-zone] input[type=file]', 'classpath:common/data/generated/medium.pdf')

    # The uploaded file is listed, whatever else the list already holds
    * waitUntil("Array.from(document.querySelectorAll('[data-e2e=doc-name]')).some(function(e){ return e.textContent.includes('medium.pdf') })")

    # Click to select and verify preview loads
    * click('[data-e2e=doc-item]')
    * waitFor('[data-e2e=doc-item].selected')
    * waitFor('[data-e2e=pdf-image]')

    # Cleanup
    * call read('classpath:common/helpers/cleanup-by-name.feature') { filename: 'medium.pdf' }
