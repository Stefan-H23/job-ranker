# Job Ranker — Requirements

## Overview

Job Ranker is a local web application that helps job seekers manage, analyse, and rate job opportunities scraped from multiple online job portals. A Python Flask backend serves the HTML frontend and provides REST API endpoints for file I/O. The application loads job descriptions from a local folder of JSON files, scores each job against the user's CV (PDF) and career aspirations (plain text) using an LLM, and presents the results in a configurable, sortable, filterable overview table.

---

## Architecture

- **Backend:** Python Flask server (`server.py`) — serves the frontend, reads/writes job JSON files, reads profile files, proxies LLM API calls.
- **Frontend:** Single `static/index.html` with embedded JavaScript and vanilla CSS. No external CSS/JS frameworks.
- **Configuration:** Non-secret settings in `config.json`; API keys and secrets in `.env` (loaded via `python-dotenv`).

### Directory Layout

```
job-ranker/
├── server.py              # Flask app — serves UI + REST API
├── config.json            # Non-secret config (LLM provider, model, region, concurrency)
├── .env                   # API keys (AWS creds, OpenAI key, Mistral key)
├── .env.example           # Template showing required env vars per provider
├── requirements.txt       # Python dependencies
├── static/
│   └── index.html         # Full frontend (HTML + JS + CSS)
├── jobs/                  # Drop scraped JSON files here
└── profile/
    ├── cv.pdf             # User's CV in PDF format
    └── aspirations.txt    # Free-text career aspirations
```

### REST API Endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/` | Serve `index.html` |
| GET | `/api/jobs` | Return all non-duplicate jobs |
| GET | `/api/profile` | Return CV text + aspirations text (for frontend status display) |
| POST | `/api/analyse` | Trigger analysis (body: `{"mode": "all" \| "new"}`) |
| GET | `/api/analyse/status` | SSE stream or poll for analysis progress |
| PUT | `/api/jobs/<id>/rating` | Set rating for a job (body: `{"rating": "applied" \| "dismissed" \| "maybe" \| null}`) |
| GET | `/api/config` | Return non-secret config to frontend |

### Python Dependencies

| Package | Purpose | License |
|---|---|---|
| Flask | Web server + REST API | BSD |
| python-dotenv | Load `.env` file | BSD |
| boto3 | AWS Bedrock API calls | Apache 2.0 |
| httpx | Async HTTP for OpenAI / Mistral API calls | BSD |
| PyPDF2 | Extract text from CV PDF | BSD |

---

## Actors

- **Job seeker** — the primary user, who scrapes job portals, configures their profile, and evaluates job opportunities through the application.

---

## Use Cases

### UC-1: Provide Job Descriptions
**Goal:** Make scraped job listings available to the application.

- The job seeker scrapes job portals using external tooling (outside the scope of this application).
- Each scraped job is saved as a JSON file in a designated input folder within the application directory.
- A single JSON file may contain one or multiple job entries.
- The application loads all JSON files found in the folder at startup.
- If the same job appears in more than one file (duplicate, identified by a stable key such as the combination of title + company + URL), only one instance is displayed in the table. The duplicate entry in the JSON file is flagged (e.g. a `"duplicate": true` key is written back) and not loaded again.

### UC-2: Provide User Profile
**Goal:** Supply the personal context required for AI-powered scoring.

- The job seeker places their current CV as a **PDF file** (`cv.pdf`) in the `profile/` folder. The application extracts text from the PDF at startup using PyPDF2.
- The job seeker places an aspirations file (`aspirations.txt`) in the same folder. The aspirations file is plain text and may describe one or more future development goals (e.g. desired roles, skills to grow, industries of interest).
- Both files are read by the application at startup and used as context when invoking the LLM for analysis.

### UC-3: Browse Job Listings
**Goal:** Get a structured overview of all loaded job opportunities.

- All loaded (non-duplicate) jobs are shown in a paginated table.
- The table contains the following columns:
  - Job Title
  - Company
  - Country
  - City
  - Location type (On-site / Hybrid / Remote)
  - Salary Range
  - Fit (0–100 %, shown after analysis)
  - Interest (0–100 %, shown after analysis)
  - Date (when the job was scraped or posted)
  - Rating (badge showing current rating if set)
  - Link (icon or label that opens the original job posting URL in a new browser tab)
  - Action Menu (three vertical dots; see UC-5)
- Each column is independently sortable (ascending / descending) by clicking the column header.
- **Default sort:** Date descending (most recent job first).
- The user can show or hide individual columns via a column-configuration control.
- Column visibility and sort preferences are persisted in browser local storage and restored on next visit.
- Filter state is **not** persisted across sessions; filters reset to their defaults on page reload (see UC-6).
- The table supports pagination with page-size options of 10, 20, 50, and 100 items per page.
- The application has no dedicated job detail view; to read the full job description the user follows the link to the original posting.

### UC-6: Filter Job Listings
**Goal:** Narrow the table to jobs matching specific criteria.

- The table header area provides filter controls for the following dimensions:
  - **Date:** A date picker that filters on the date portion of the `datetime` field (shows jobs on or after the selected date).
  - **Country:** A dropdown populated dynamically from the distinct countries in the loaded data.
  - **Rating:** A dropdown with options: All, Unrated, Applied, Dismissed, Maybe.
- **Default filter on page load:** Show only jobs where `rating` is `null` (unrated) **or** `rating` is `"maybe"`. This ensures the user sees actionable items first.
- Filters can be combined (logical AND). For example: date >= 2025-10-01 AND country = "Germany" AND rating = Unrated.
- Changing a filter immediately updates the table. Pagination resets to page 1 when filters change.
- Filters reset to defaults when the page is reloaded — they are not persisted in local storage.

### UC-4: Analyse Jobs
**Goal:** Score each job for personal fit and career interest using an LLM.

- A prominent **Analyse** button is displayed in the top-right area of the application.
- Adjacent to the button is a toggle with two states:
  - **All** — every loaded job is considered for analysis, regardless of whether it has been analysed before. Existing scores are **overwritten silently**.
  - **New only** — only jobs that have not yet been analysed are considered. The application displays the count of unanalysed jobs next to the toggle (a job is considered analysed when its `fit` and `interest` fields in the JSON are non-null).
- When the user presses **Analyse**, the application submits each relevant job to the configured LLM API endpoint, providing:
  - The job's `description` and `requirements` fields
  - The user's CV content (extracted from PDF)
  - The user's aspirations content
- The LLM is instructed to return a JSON object with `fit` (0–100), `interest` (0–100), and brief one-line reasoning for each score.
- The returned scores are written back into the respective `fit` and `interest` fields of the job's JSON file, persisting the results across sessions.
- Analysis runs up to **5 jobs in parallel** (configurable via `max_concurrency` in `config.json`). This balances speed with API rate limits.
- Analysis progress is communicated to the user (e.g. a progress indicator showing "Analysing 12 of 47…").
- Individual job failures do not abort the entire analysis run; failed jobs are reported to the user after the run completes.

#### LLM Provider Support

The application supports three LLM providers, configured in `config.json`:

| Provider | `provider` value | Authentication | Notes |
|---|---|---|---|
| AWS Bedrock (Anthropic) | `"bedrock"` | AWS credentials from `.env` or `~/.aws/credentials` | Default. Uses `us-east-1` region. Model: `us.anthropic.claude-opus-4-6-v1` |
| OpenAI | `"openai"` | `OPENAI_API_KEY` in `.env` | Compatible with any OpenAI chat model |
| Mistral | `"mistral"` | `MISTRAL_API_KEY` in `.env` | Compatible with Mistral chat models |

Example `config.json`:
```json
{
  "llm": {
    "provider": "bedrock",
    "model": "us.anthropic.claude-opus-4-6-v1",
    "region": "us-east-1",
    "max_concurrency": 5
  }
}
```

Example `.env`:
```
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_SESSION_TOKEN=...
OPENAI_API_KEY=...
MISTRAL_API_KEY=...
```

### UC-5: Rate a Job
**Goal:** Record the job seeker's personal decision on a specific opportunity.

- Each row in the table has an **Action Menu** (three vertical dots icon).
- Clicking the menu opens a dropdown with the option **Rate job**.
- Selecting **Rate job** opens a modal dialogue with three rating options:
  - Applied
  - Dismissed
  - Maybe
- When the user selects a rating and confirms, the value is written back into the `rating` field of the corresponding job entry in its JSON file, persisting the decision across sessions.
- The current rating, if set, is reflected in the table row (e.g. as a badge or label in the Action Menu column).

---

## Job Data Schema

Each job entry in a JSON file must support at least the following fields:

| Field | Type | Description |
|---|---|---|
| `id` | string | Deterministic identifier, generated by hashing `title + company + url`. Not stored in JSON; computed at load time and used as the API identifier for each job. |
| `title` | string | Job title |
| `company` | string | Hiring company name |
| `country` | string | Country of the role |
| `city` | string | City of the role |
| `location_type` | string | `"on-site"`, `"hybrid"`, or `"remote"` |
| `description` | string | Verbose job description text (used for LLM analysis) |
| `requirements` | string | Verbose job requirements text (used for LLM analysis) |
| `perks` | string | Job perks and benefits |
| `salary_range` | string | Salary range as advertised (free text) |
| `url` | string | Link to the original job posting |
| `datetime` | string (ISO 8601) | When the job was scraped or posted |
| `fit` | number \| null | LLM-generated fit score 0–100, null if not yet analysed |
| `interest` | number \| null | LLM-generated interest score 0–100, null if not yet analysed |
| `rating` | string \| null | User-assigned rating: `"applied"`, `"dismissed"`, `"maybe"`, or null |
| `duplicate` | boolean | Set to `true` if this entry was identified as a duplicate and suppressed |

---

## Functional Requirements

### Data Loading
- FR-1: On startup, the Flask server scans the `jobs/` folder and loads all JSON files found there.
- FR-2: Each JSON file may contain either a single job object or an array of job objects.
- FR-3: Duplicate jobs (same `title + company + url`) are detected across all loaded files. Only the first occurrence is shown in the table; subsequent duplicates have `"duplicate": true` written back to their JSON file and are not displayed.
- FR-4: Loading errors for individual files are reported non-fatally; other files continue to load.
- FR-5: Each job is assigned a deterministic `id` by hashing `title + company + url`. This ID is used in API endpoints but is not stored in the JSON files.

### Table
- FR-6: The table displays all columns listed in UC-3.
- FR-7: All columns are sortable (ascending / descending) by clicking the column header.
- FR-8: **Default sort:** Date descending (most recent first).
- FR-9: Column visibility is user-configurable via a column-settings control.
- FR-10: Column visibility and the current sort preference are stored in browser local storage and restored on page load.
- FR-11: Filter state is **not** persisted; filters reset to defaults on page reload.
- FR-12: Pagination supports page sizes of 10, 20, 50, and 100 rows; the current page and page size are preserved while the user navigates the application.
- FR-13: The Link column renders a clickable element for each job that opens the job's `url` in a new browser tab.
- FR-14: Fit and Interest columns display `—` when a job has not yet been analysed.
- FR-15: The Rating column displays a badge (Applied / Dismissed / Maybe) when a rating is set.

### Filtering
- FR-16: The table provides filter controls for: **Date** (date picker), **Country** (dropdown), and **Rating** (dropdown).
- FR-17: The Country dropdown is populated dynamically from the distinct countries present in the loaded job data.
- FR-18: **Default filter on page load:** Show only jobs where `rating` is `null` (unrated) **or** `rating` is `"maybe"`.
- FR-19: Filters combine with logical AND.
- FR-20: Changing a filter immediately updates the table and resets pagination to page 1.

### Analysis
- FR-21: The LLM provider, model, region, and authentication are configured in `config.json` and `.env` — not entered by the user at runtime.
- FR-22: The Analyse button triggers parallel submission of relevant jobs to the LLM API, with a configurable concurrency limit (default: 5).
- FR-23: The toggle state (All / New only) determines which jobs are submitted (see UC-4).
- FR-24: In **All** mode, existing `fit` and `interest` scores are overwritten silently.
- FR-25: When in **New only** mode, the count of unanalysed jobs is displayed adjacent to the toggle and updates after each analysis run.
- FR-26: After each job is analysed, its `fit` and `interest` values are written back to the source JSON file immediately, so a partial run is not lost if the user closes the application.
- FR-27: Analysis progress is shown to the user (e.g. "Analysing 12 of 47…").
- FR-28: Individual job analysis failures do not abort the batch; failed jobs are reported after the run completes.

### Rating
- FR-29: The Action Menu is accessible on every table row.
- FR-30: Selecting **Rate job** opens a modal with three options: Applied, Dismissed, Maybe.
- FR-31: The selected rating is written back to the `rating` field in the source JSON file.
- FR-32: The current rating for a job is visible as a badge on the table row without needing to open the menu.

### Profile Files
- FR-33: The application reads `profile/cv.pdf` (PDF, text extracted via PyPDF2) and `profile/aspirations.txt` (plain text) at startup.
- FR-34: If either file is missing, the application warns the user and disables the Analyse function.

---

## Non-Functional Requirements

- NFR-1 **Local server:** The application requires a running Python Flask server for all operations (browsing, filtering, rating, analysis). The server is started with a single command (`python server.py`).
- NFR-2 **Performance:** The table must remain responsive with up to 1,000 job entries loaded.
- NFR-3 **Generalisability:** The application is not tied to any specific job portal. Any scraper that produces JSON files conforming to the schema can feed the application.
- NFR-4 **Data locality:** Job data, analysis results, and ratings are stored in local JSON files and browser local storage. No data is transmitted to any service other than the configured LLM API.
- NFR-5 **Simplicity:** The frontend is a single HTML file (`static/index.html`) with embedded JS and vanilla CSS. No build step, no external CSS/JS frameworks, no npm dependencies.
- NFR-6 **Multi-provider LLM support:** The application supports AWS Bedrock (Anthropic), OpenAI, and Mistral as LLM providers, configurable via `config.json`.

---

## Out of Scope

- Scraping / crawling job portals (handled by external tooling)
- A dedicated job detail view inside the application (users follow the link to the original posting)
- User authentication or multi-user support
- Mobile-native applications
- Automated job application submission
