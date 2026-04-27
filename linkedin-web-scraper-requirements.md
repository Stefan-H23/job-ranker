# LinkedIn Web Scraper — Requirements

## Overview

A Chromium browser extension that scrapes job listings from LinkedIn's "Top job picks for you" page and exports them as a JSON file compatible with the Job Ranker application. The extension runs inside the user's logged-in browser session (Chrome, Brave, Edge) — no LinkedIn credentials are stored or transmitted. A small backend addition (reload endpoint) lets the Job Ranker pick up new files without a server restart.

---

## Code Guidelines

Follow these guardrails strictly for all implementation:

### Scope & Approvals
1. Implement only the features explicitly described in this document. Do NOT add extra features, abstractions, or refactors.
2. If any additional capability seems necessary, STOP and list them under "Approval Needed" with a short rationale. Wait for approval before implementing.
3. Preserve existing job-ranker behavior unless explicitly authorized.

### Minimal Changeset
4. Apply the Smallest-Diff Principle: change only what is required to meet the spec. No large-scale rewrites, renames, file moves, or stylistic reformatting of existing files.
5. No "hidden" changes. At the end, output a "Change Summary" listing every file touched and the purpose of each change.
6. Prefer incremental updates. If >100 lines change in an existing file or any public API changes, request approval first.

### Simplicity & Readability
7. Avoid unnecessary complexity: shallow call graphs, minimal indirection, early returns, small functions, low cyclomatic complexity.
8. Prefer clear, boring code over clever patterns. No deep nesting, no over-generalization.

### Dependencies & Security
9. **Backend (Python):** Only approved dependencies from the main `requirements.txt` — no new Python packages needed for this feature.
10. **Extension (JavaScript):** Vanilla JavaScript only. No npm, no bundlers, no frameworks, no external libraries. All extension code is plain `.js`, `.html`, and `.css`.
11. No secrets in code. The extension does not handle any credentials.
12. Input validation on the new backend endpoint.

### Tests & Quality
13. For every backend change, add/update unit tests covering happy-path + key edge cases. Run with `pytest -q`.
14. Keep code style consistent with the existing repo.

### Output Format (always)
- Plan: Brief steps to meet the spec.
- Patch: Unified diff (include full content for new files).
- Tests: New/updated tests and how to run them.
- Change Summary: Files touched, why, and risk.
- Follow-ups (if any): Only list; do not implement without approval.
- Approval Needed (if any): List items requiring sign-off before proceeding.

---

## Architecture

```
[User on LinkedIn]
       |
       v
[LinkedIn Jobs Page]  -->  [Chrome Extension content.js]  -->  [Save As .json]  -->  [jobs/ folder]
     (DOM reading)          (scrape + paginate + transform)     (browser download)      |
                                                                                        v
                                                                              [GET /api/reload]
                                                                                        |
                                                                                        v
                                                                              [Job Ranker App]
```

### Directory Layout

```
job-ranker/
├── server.py                          # Existing — add GET /api/reload
├── test_server.py                     # Existing — add reload test
├── static/
│   └── index.html                     # Existing — add optional "Reload Jobs" button
├── jobs/                              # User saves scraped JSON files here
└── web-scrapers/
    └── linkedin/
        ├── manifest.json              # Manifest V3 configuration
        ├── popup.html                 # Extension popup UI
        ├── popup.js                   # Popup logic and message passing
        ├── content.js                 # Core: DOM scraping, pagination, download
        ├── background.js             # Minimal: last-result cache
        └── icons/
            ├── icon16.png             # Toolbar icon
            ├── icon48.png             # Extensions page icon
            └── icon128.png            # Chrome Web Store icon
```

---

## User Workflow

1. User logs into LinkedIn in their browser (Brave, Chrome, or Edge).
2. User navigates to `https://www.linkedin.com/jobs/` and clicks **"Show all"** on "Top job picks for you" to get the paginated list view.
3. User clicks the extension icon in the browser toolbar.
4. Popup opens showing a **"Go"** button and a **"Max pages"** number input (default: 10).
5. User clicks **"Go"**. The extension begins scraping.
6. The popup displays live progress:
   - Current page: "Page 3 / 10"
   - Jobs scraped: "62 jobs scraped"
   - Current action: "Loading job details..." / "Moving to next page..."
7. When scraping completes, the popup shows: "Done! 187 jobs scraped across 10 pages"
8. A **Save As** dialog opens automatically. User saves the `.json` file to the `jobs/` folder.
9. User opens the Job Ranker app at `localhost:5000` and clicks **"Reload Jobs"** (or calls `GET /api/reload`) to load the new file.

---

## Part 1: Backend Changes

### New Endpoint: `GET /api/reload`

**File:** `server.py` (add after existing routes, ~line 395)

| Attribute | Value |
|---|---|
| Method | GET |
| Path | `/api/reload` |
| Purpose | Re-scan `jobs/` folder and reload all jobs into memory |
| Response | `{"jobs_loaded": N}` where N is the count of non-duplicate jobs |

**Behaviour:**
- Clear `jobs_by_id` and `job_source_map` dictionaries.
- Re-run `load_jobs()` which handles file scanning, parsing, and deduplication.
- Return the count of loaded (non-duplicate) jobs.
- ~10 lines of code.

### Optional: "Reload Jobs" Button in Frontend

**File:** `static/index.html`

- Add a small "Reload Jobs" button in the toolbar area (near the Analyse button).
- On click: call `GET /api/reload`, then re-fetch `GET /api/jobs` and refresh the table.
- Show a brief status message: "Reloaded — 52 jobs loaded".

### Test: Reload Endpoint

**File:** `test_server.py`

Add a test that:
1. Starts the app (loads initial jobs from test fixtures).
2. Writes a new JSON file to the `jobs/` test directory.
3. Calls `GET /api/reload`.
4. Verifies the response contains the updated job count.
5. Calls `GET /api/jobs` and verifies the new job is present.

---

## Part 2: Chrome Extension

### 2.1 Manifest (`manifest.json`)

Manifest V3 format, compatible with Chrome, Brave, and Edge.

```json
{
  "manifest_version": 3,
  "name": "Job Ranker — LinkedIn Scraper",
  "version": "1.0.0",
  "description": "Scrape LinkedIn job listings into Job Ranker",
  "permissions": ["activeTab", "scripting", "storage"],
  "host_permissions": ["https://www.linkedin.com/jobs/*"],
  "action": {
    "default_popup": "popup.html",
    "default_icon": {
      "16": "icons/icon16.png",
      "48": "icons/icon48.png",
      "128": "icons/icon128.png"
    }
  },
  "content_scripts": [
    {
      "matches": ["https://www.linkedin.com/jobs/*"],
      "js": ["content.js"],
      "run_at": "document_idle"
    }
  ],
  "background": {
    "service_worker": "background.js"
  },
  "icons": {
    "16": "icons/icon16.png",
    "48": "icons/icon48.png",
    "128": "icons/icon128.png"
  }
}
```

**Permission rationale (minimal):**
- `activeTab` — interact with the current LinkedIn tab when user clicks the extension.
- `scripting` — programmatic content script injection if needed.
- `storage` — persist "Max pages" setting across sessions via `chrome.storage.local`.
- Host permission for `linkedin.com/jobs/*` only — no broad access.

### 2.2 Popup UI (`popup.html` + `popup.js`)

**Layout:**
- **Header:** "LinkedIn Job Scraper"
- **Max pages input:** Number field, default 10, min 1, max 50. Value stored in `chrome.storage.local` and restored on popup open.
- **"Go" button:** Primary action. Disabled while scrape is running.
- **Progress area** (hidden until scrape starts):
  - Page progress: "Page 3 / 10"
  - Job count: "62 jobs scraped"
  - Current action: "Loading job details..." / "Scrolling for more cards..." / "Moving to next page..."
- **Completion area** (hidden until scrape finishes):
  - Summary: "Done! 187 jobs scraped across 10 pages"
  - The Save As dialog triggers automatically.
- **Error area:** Clear error message if something goes wrong (e.g. "Not on a LinkedIn jobs page").

**Style:** Vanilla CSS, clean light theme. No external frameworks.

**Message flow:**
1. Popup sends `{action: "startScrape", maxPages: N}` to content script via `chrome.tabs.sendMessage`.
2. Content script sends progress updates back via `chrome.runtime.sendMessage`:
   - `{action: "progress", page: 3, maxPages: 10, jobsScraped: 62, status: "Loading job details..."}`
   - `{action: "complete", totalJobs: 187, totalPages: 10}`
   - `{action: "error", message: "..."}`
3. Popup listens for these messages and updates the UI.
4. Background service worker caches the last result so re-opening the popup shows final state.

### 2.3 Content Script (`content.js`) — Core Scraping Logic

#### DOM Selector Registry

All selectors verified against the live LinkedIn DOM (April 2026). Stored at the top of the file for easy maintenance.

```js
const SELECTORS = {
    // Job cards (left panel list)
    jobCard:            'li[data-occludable-job-id]',
    cardTitleLink:      'a.job-card-container__link',
    cardCompany:        '.artdeco-entity-lockup__subtitle span',
    cardMetadata:       '.job-card-container__metadata-wrapper li span',

    // Detail panel (right panel)
    detailContainer:    '.jobs-search__job-details--container',
    detailDescription:  'div#job-details .mt4',
    detailDescFallback: '.jobs-description__content',
    detailCompany:      '.job-details-jobs-unified-top-card__company-name a',

    // Pagination (bottom of left panel)
    paginationList:     'ul.jobs-search-pagination__pages',
    pageButton:         'button.jobs-search-pagination__indicator-button',
    activePageButton:   'button.jobs-search-pagination__indicator-button--active',
};
```

**Helper function:** `queryFirst(selectorOrArray, context)` — accepts a string or array of fallback selectors, tries each in order, returns first match or null. Makes selector updates easy when LinkedIn changes their DOM.

#### Phase 1: Scrape Current Page

For each page of results:

1. **Scroll the job list container** to trigger lazy-loading of all cards.
   - Scroll incrementally by viewport height.
   - **1.5 second delay** between scrolls.
   - Stop when no new `li[data-occludable-job-id]` elements appear, or after 10 scroll iterations.

2. **Collect all job card elements** via `querySelectorAll(SELECTORS.jobCard)`.

3. **For each card:**

   a. **Extract from card DOM:**
   - **Job ID:** `card.getAttribute('data-occludable-job-id')` → e.g. `"4380344872"`
   - **Title:** `card.querySelector(SELECTORS.cardTitleLink).getAttribute('aria-label')` → e.g. `"Technical Product Manager (100% Remote)"`
   - **URL:** `card.querySelector(SELECTORS.cardTitleLink).getAttribute('href')` → strip query string → prefix `https://www.linkedin.com` → e.g. `"https://www.linkedin.com/jobs/view/4380344872/"`
   - **Company:** `card.querySelector(SELECTORS.cardCompany).textContent.trim()` → e.g. `"Tether.io"`
   - **Metadata items:** `card.querySelectorAll(SELECTORS.cardMetadata)` → array of `<li>` text values:
     - First item = **location** (always present) → e.g. `"United Kingdom (Remote)"`
     - Second item = **salary** (if present) → e.g. `"£65K/yr - £80K/yr"`

   b. **Click the card** to load its details in the right panel.

   c. **Wait for the detail panel to load:** Poll every 200ms (max 5 seconds) until `div.jobs-search__job-details--container`'s `aria-label` attribute changes to match the new job's title.

   d. **Extract from detail panel:**
   - **Description:** `document.querySelector(SELECTORS.detailDescription).innerText` — the full job description as plain text. Falls back to `SELECTORS.detailDescFallback` if primary selector fails.

   e. **Build the job object** in Job Ranker schema (see Data Mapping below).

   f. **Wait 2.5 seconds** before clicking the next card (rate limiting for safety).

   g. **Report progress** to popup: `{action: "progress", page, maxPages, jobsScraped, status}`.

4. **Error handling per card:** If any extraction fails for a single card (selector not found, timeout waiting for detail panel), skip that card, log the error, increment a failure counter, and continue with the next card. Do not abort the entire scrape.

#### Phase 2: Navigate to Next Page

After all cards on the current page are scraped:

1. Read the current page number from the button with class `--active` → parse its `aria-label` (e.g. `"Page 2"` → `2`).
2. If current page >= configured max pages → skip to Phase 3.
3. Find the next page button: `button[aria-label="Page {N+1}"]`.
   - If the button is not visible (LinkedIn shows `"…"` for distant pages), click the `"…"` button first to reveal more page numbers, then find and click the target.
4. Click the next page button.
5. Wait for page transition: poll every 200ms (max 5 seconds) until the `--active` class moves to the new page button.
6. Wait an additional **1.5 seconds** for the new card list to render.
7. Report progress: `{action: "progress", status: "Moving to page N..."}`.
8. Return to Phase 1.

#### Phase 3: Download JSON File

After all pages are scraped (or max pages reached):

1. Build the full JSON array of all scraped job objects.
2. Create a `Blob` with `type: 'application/json'`.
3. Create a temporary `<a>` element with `href = URL.createObjectURL(blob)` and `download = "linkedin_jobs_{YYYYMMDD_HHMMSS}.json"`.
4. Click the link to trigger the browser's **Save As** dialog.
5. Clean up the object URL.
6. Report completion: `{action: "complete", totalJobs, totalPages}`.

### 2.4 Background Script (`background.js`)

Minimal — caches the last scrape result so the popup can display it if closed and re-opened mid-scrape or after completion.

```js
let lastResult = null;

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
    if (msg.action === "complete" || msg.action === "error") {
        lastResult = msg;
    }
    if (msg.action === "getLastResult") {
        sendResponse(lastResult);
        lastResult = null;
    }
});
```

### 2.5 Icons

Generate simple placeholder PNG icons at 16x16, 48x48, and 128x128 pixels. A solid blue square with a white "LI" or "J" letter is sufficient. These are functional placeholders, not production artwork.

---

## Data Mapping: LinkedIn DOM → Job Ranker Schema

| Job Ranker Field | Source | Extraction Logic |
|---|---|---|
| `title` | Card: `a.job-card-container__link` | `.getAttribute('aria-label')` |
| `company` | Card: `.artdeco-entity-lockup__subtitle span` | `.textContent.trim()` |
| `country` | Card: first metadata `<li>` | Parse location string: strip parenthetical, split by comma, take last segment |
| `city` | Card: first metadata `<li>` | Parse location string: split by comma, take first segment (if >1 segment), else `""` |
| `location_type` | Card: first metadata `<li>` | If contains `"(Remote)"` → `"remote"`, `"(Hybrid)"` → `"hybrid"`, else `"on-site"` |
| `description` | Detail: `div#job-details .mt4` | `.innerText` for clean plain text |
| `requirements` | Derived from description | Attempt to split at section headers: "Requirements", "Qualifications", "What you'll need", "What we're looking for". If no split point found → `""` |
| `perks` | Derived from description | Attempt to split at: "Benefits", "Perks", "What we offer". If not found → `""` |
| `salary_range` | Card: second metadata `<li>` (if exists) | `.textContent.trim()` — e.g. `"£65K/yr - £80K/yr"`, or `""` if not present |
| `url` | Card: `a.job-card-container__link` href | Strip query string, prefix `https://www.linkedin.com` → `"https://www.linkedin.com/jobs/view/4380344872/"` |
| `datetime` | Generated at scrape time | `new Date().toISOString()` |
| `fit` | N/A | Always `null` — set later by LLM analysis |
| `interest` | N/A | Always `null` — set later by LLM analysis |
| `rating` | N/A | Always `null` — set later by user |

### Location Parsing Logic

LinkedIn location strings follow these patterns:
- `"United Kingdom (Remote)"` → country: `"United Kingdom"`, city: `""`, location_type: `"remote"`
- `"Munich, Bavaria, Germany"` → country: `"Germany"`, city: `"Munich"`, location_type: `"on-site"`
- `"Berlin, Germany (Hybrid)"` → country: `"Germany"`, city: `"Berlin"`, location_type: `"hybrid"`
- `"London Area, United Kingdom"` → country: `"United Kingdom"`, city: `"London Area"`, location_type: `"on-site"`

**Algorithm:**
1. Check for `(Remote)`, `(Hybrid)`, or `(On-site)` in the string → set `location_type`. Default to `"on-site"` if none found.
2. Remove the parenthetical from the string.
3. Split remaining string by comma, trim each part.
4. Last part → `country`.
5. First part → `city` (only if there are 2+ parts, otherwise `""`).

---

## Example Output

A scraped JSON file will contain an array of objects like:

```json
[
  {
    "title": "Technical Product Manager (100% Remote)",
    "company": "Tether.io",
    "country": "United Kingdom",
    "city": "",
    "location_type": "remote",
    "description": "Join Tether and Shape the Future of Digital Finance\n\nAt Tether, we're not just building products...",
    "requirements": "",
    "perks": "",
    "salary_range": "",
    "url": "https://www.linkedin.com/jobs/view/4380344872/",
    "datetime": "2026-04-23T14:30:00.000Z",
    "fit": null,
    "interest": null,
    "rating": null
  },
  {
    "title": "Senior Product Manager",
    "company": "Lorien",
    "country": "United Kingdom",
    "city": "",
    "location_type": "remote",
    "description": "We are looking for a Senior Product Manager to lead...",
    "requirements": "5+ years of product management experience...",
    "perks": "Competitive salary, flexible working...",
    "salary_range": "£65K/yr - £80K/yr",
    "url": "https://www.linkedin.com/jobs/view/4318487745/",
    "datetime": "2026-04-23T14:30:05.000Z",
    "fit": null,
    "interest": null,
    "rating": null
  }
]
```

---

## Safety Measures

| Measure | Detail |
|---|---|
| Rate limiting | **2.5 second delay** between card clicks. **1.5 second delay** between scroll events and page transitions. |
| Volume cap | Max pages configurable in popup (default 10, max 50). Each page has ~25 jobs, so default max is ~250 jobs. |
| User-initiated only | Scraping starts only when the user clicks "Go". Never runs automatically or in the background. |
| DOM reading only | The extension reads the DOM of pages the user has already loaded. No LinkedIn API calls are made. |
| Normal navigation | Page transitions use LinkedIn's own pagination buttons — same as manual clicking. |
| No credentials | The extension never accesses, stores, or transmits LinkedIn login credentials. |
| Graceful failures | Individual card failures are skipped. The scrape continues and reports failures at the end. |

---

## Implementation Order

Implement in this exact sequence, verifying each step before proceeding:

1. **`server.py`** — Add `GET /api/reload` endpoint (~10 lines).
2. **`test_server.py`** — Add reload endpoint test. Run `pytest -q` to verify.
3. **`web-scrapers/linkedin/manifest.json`** — Extension manifest.
4. **`web-scrapers/linkedin/icons/`** — Generate placeholder icons.
5. **`web-scrapers/linkedin/popup.html` + `popup.js`** — Popup UI with Go button, max pages, progress display.
6. **`web-scrapers/linkedin/content.js`** — Core scraping logic:
   - Phase 1: Single-page scraping (scroll + card extraction + detail loading).
   - Phase 2: Pagination (navigate between pages).
   - Phase 3: JSON download with Save As dialog.
7. **`web-scrapers/linkedin/background.js`** — Result cache.
8. **`static/index.html`** — Add "Reload Jobs" button (optional).

---

## Verification Checklist

1. `pytest -q` — all existing tests + new reload test pass.
2. Load extension in Brave or Chrome:
   - Navigate to `chrome://extensions` → enable Developer mode → "Load unpacked" → select `web-scrapers/linkedin/`.
3. Navigate to `https://www.linkedin.com/jobs/` → click "Show all" on "Top job picks for you".
4. Click extension icon → set max pages to 2 → click "Go".
5. Verify the popup shows live progress updates (page number, job count, current action).
6. Verify the Save As dialog opens when scraping completes.
7. Save the downloaded JSON file to the `jobs/` folder.
8. Open `http://localhost:5000` → click "Reload Jobs" (or call `GET /api/reload`).
9. Verify scraped jobs appear in the Job Ranker table with correct titles, companies, locations, and descriptions.
10. Run the scrape again → verify the Job Ranker's deduplication marks repeated jobs correctly.

---

## Files Changed (Summary)

| File | Action | Purpose |
|---|---|---|
| `server.py` | Modify | Add `GET /api/reload` endpoint (~10 lines) |
| `test_server.py` | Modify | Add reload endpoint test |
| `static/index.html` | Modify (optional) | Add "Reload Jobs" button |
| `web-scrapers/linkedin/manifest.json` | Create | Manifest V3 extension config |
| `web-scrapers/linkedin/popup.html` | Create | Extension popup UI |
| `web-scrapers/linkedin/popup.js` | Create | Popup logic and message handling |
| `web-scrapers/linkedin/content.js` | Create | Core scraping, pagination, download |
| `web-scrapers/linkedin/background.js` | Create | Minimal result cache |
| `web-scrapers/linkedin/icons/icon16.png` | Create | Placeholder icon 16x16 |
| `web-scrapers/linkedin/icons/icon48.png` | Create | Placeholder icon 48x48 |
| `web-scrapers/linkedin/icons/icon128.png` | Create | Placeholder icon 128x128 |
