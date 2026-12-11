@ui
Feature: UI — Sidebar navigation

  # Two doors (#460): Documents (nav-docs), where each document carries its
  # analyses, and Settings (nav-settings). The app opens on the home page,
  # one click from the documents library; the old list of analyses (/analyses) leads there too.

  Scenario: Navigate through the sidebar links
    * driver uiBaseUrl

    # The app opens on the home page; Documents leads to the library.
    * waitFor('[data-e2e=sidebar]')
    * waitFor('[data-e2e=home-page]')
    * click('[data-e2e=nav-docs]')
    * waitForUrl('/docs')

    # Documents and Settings, and nothing else.
    * match karate.sizeOf(locateAll('[data-e2e^=nav-]')) == 2
    * match karate.sizeOf(locateAll('[data-e2e=nav-home]')) == 0
    * match karate.sizeOf(locateAll('[data-e2e=nav-analyses]')) == 0

    # Navigate to Settings via data-e2e (i18n-safe)
    * click('[data-e2e=nav-settings]')
    * waitForUrl('/settings')

    # Back to Documents
    * click('[data-e2e=nav-docs]')
    * waitForUrl('/docs')

    # The logo leads to the home page, and the home page to the library.
    * click('[data-e2e=nav-settings]')
    * waitForUrl('/settings')
    * click('[data-e2e=topbar-logo]')
    * waitFor('[data-e2e=home-page]')
    * click('[data-e2e=nav-docs]')
    * waitForUrl('/docs')

  Scenario: The old list of analyses leads to the library
    * driver uiBaseUrl + '/analyses'
    * waitForUrl('/docs')
    * waitFor('[data-e2e=nav-docs]')

  Scenario: An analysis keeps Documents lit, and leads back to the library
    * url baseUrl
    * def upload = call read('classpath:common/helpers/upload.feature') { file: 'small.pdf' }
    * def analysis = call read('classpath:common/helpers/analyze.feature') { docId: '#(upload.docId)' }
    * driver uiBaseUrl + '/analyses/' + analysis.jobId
    * waitFor('[data-e2e=parse-tab]')
    * waitFor('[data-e2e=nav-docs].active')
    * click('[data-e2e=analysis-back-to-library]')
    * waitForUrl('/docs')
    * waitFor("[data-doc-id='" + upload.docId + "']")
    * call read('classpath:common/helpers/cleanup.feature') { docId: '#(upload.docId)' }

  Scenario: Toggle sidebar collapse and expand
    * driver uiBaseUrl
    * waitFor('[data-e2e=sidebar]')

    # Sidebar should start with .open class
    * match attribute('[data-e2e=sidebar]', 'class') contains 'open'

    # Click burger menu to collapse
    * click('[data-e2e=burger-btn]')
    * retry(5, 300).script("!document.querySelector('[data-e2e=sidebar]').classList.contains('open')")
    * match attribute('[data-e2e=sidebar]', 'class') !contains 'open'

    # Click again to expand
    * click('[data-e2e=burger-btn]')
    * retry(5, 300).script("document.querySelector('[data-e2e=sidebar]').classList.contains('open')")
    * match attribute('[data-e2e=sidebar]', 'class') contains 'open'
