# Job Ranker

A local web application that helps job seekers manage, analyse, and rate job opportunities scraped from online job portals. Drop in JSON files with job listings, provide your CV and career aspirations, and let an LLM score every job for **personal fit** and **career interest** — all from a clean, filterable overview table.

![Python](https://img.shields.io/badge/Python-3.10+-blue)
![Flask](https://img.shields.io/badge/Flask-3.x-green)
![License](https://img.shields.io/badge/License-MIT-yellow)
![Frontend](https://img.shields.io/badge/Frontend-Vanilla%20HTML%2FJS%2FCSS-orange)

---

## Why This Exists

Job hunting means juggling dozens of listings across multiple portals. Copy-pasting into spreadsheets gets old fast, and it is hard to objectively compare opportunities against your own profile. Job Ranker automates the tedious part: it reads your CV and career goals, sends each job description to an LLM, and returns a **fit score** (how well your experience matches) and an **interest score** (how well the role aligns with your aspirations) — both on a 0-100 scale. You keep control by rating each job as *Applied*, *Dismissed*, or *Maybe*.

---

## Features

- **Drag-and-drop job ingestion** — place any number of JSON files in the `jobs/` folder; the app loads them all at startup
- **Duplicate detection** — jobs with the same title + company + URL are automatically flagged across files
- **LLM-powered analysis** — score jobs for fit and interest using AWS Bedrock (Claude), OpenAI, or Mistral
- **Concurrent analysis** — analyse up to N jobs in parallel (configurable), with live progress updates
- **Manual ratings** — mark each job as Applied, Dismissed, or Maybe via a quick action menu
- **Rich filtering** — filter by date, country, and rating status; default view shows unrated + maybe jobs
- **Sortable columns** — click any column header to sort ascending/descending
- **Column visibility** — show/hide columns to focus on what matters; preferences persist in local storage
- **Pagination** — page sizes of 10, 20, 50, or 100 rows
- **Zero external frontend dependencies** — single HTML file with vanilla CSS and JavaScript, no build step

---

## Architecture

```
job-ranker/
├── server.py              # Flask backend — serves UI + REST API
├── config.json            # Non-secret config (LLM provider, model, region, concurrency)
├── .env                   # API keys (not committed — see .env.example)
├── .env.example           # Template showing required env vars per provider
├── requirements.txt       # Python dependencies
├── static/
│   └── index.html         # Full frontend (HTML + JS + CSS, single file)
├── jobs/                  # Drop scraped JSON files here
│   └── sample_jobs.json   # Example data to get started
└── profile/
    ├── cv.pdf             # Your CV in PDF format
    └── aspirations.txt    # Free-text career aspirations
```

- **Backend:** Python Flask server — serves the frontend, reads/writes job JSON files, reads profile files, proxies LLM API calls.
- **Frontend:** Single `static/index.html` with embedded JavaScript and vanilla CSS. No external CSS/JS frameworks, no build step.
- **Configuration:** Non-secret settings live in `config.json`; API keys and secrets live in `.env` (loaded via `python-dotenv`).

---

## Getting Started

### Prerequisites

- Python 3.10+
- An API key for at least one supported LLM provider (AWS Bedrock, OpenAI, or Mistral)

### Installation

```bash
# Clone the repository
git clone https://github.com/<your-username>/job-ranker.git
cd job-ranker

# Install dependencies
pip install -r requirements.txt

# Set up your environment
cp .env.example .env
# Edit .env and add your API credentials
```

### Configure the LLM Provider

Edit `config.json` to select your provider and model:

```json
{
  "llm": {
    "provider": "bedrock",
    "model": "us.anthropic.claude-sonnet-4-6-v1",
    "region": "us-east-1",
    "max_concurrency": 5
  }
}
```

| Provider | `provider` value | Authentication | Notes |
|---|---|---|---|
| AWS Bedrock (Anthropic) | `"bedrock"` | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` in `.env` | Default provider |
| OpenAI | `"openai"` | `OPENAI_API_KEY` in `.env` | Any OpenAI chat model |
| Mistral | `"mistral"` | `MISTRAL_API_KEY` in `.env` | Any Mistral chat model |

### Add Your Profile

1. Place your CV as `profile/cv.pdf`
2. Create `profile/aspirations.txt` with your career goals in free text, for example:

```
I am looking for senior product management or technical leadership roles
in AI, clean energy, or electric mobility. I want to leverage my technical
background in a strategic role that combines technology and business impact.
```

### Add Job Data

Drop one or more JSON files into the `jobs/` folder. Each file can contain a single job object or an array of jobs. See `jobs/sample_jobs.json` for the expected format:

```json
[
  {
    "title": "Senior Product Manager - AI Platform",
    "company": "Acme Corp",
    "country": "Germany",
    "city": "Munich",
    "location_type": "hybrid",
    "description": "Full job description text...",
    "requirements": "Requirements text...",
    "perks": "Flexible working, learning budget",
    "salary_range": "€90,000 - €120,000",
    "url": "https://example.com/jobs/1",
    "datetime": "2026-04-15T10:30:00Z",
    "fit": null,
    "interest": null,
    "rating": null
  }
]
```

### Run

```bash
python server.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.

---

## Usage

### Browsing Jobs

All loaded jobs appear in a paginated, sortable table. The default view shows jobs sorted by date (newest first) and filtered to show only **unrated** and **maybe** jobs — so you always see actionable items first.

Click any column header to sort. Use the filter bar at the top to narrow by date, country, or rating status. Show or hide columns via the **Columns** button.

### Analysing Jobs

1. Make sure your profile is loaded (the header shows **Profile ready**)
2. Toggle between **New only** (skip already-scored jobs) and **All** (re-score everything)
3. Click **Analyse**
4. Watch the progress indicator as jobs are scored in parallel
5. Fit and Interest scores appear in the table as each job completes

The LLM receives your CV, aspirations, and each job's description + requirements, then returns:
- **Fit (0-100):** How well your experience and skills match the job requirements
- **Interest (0-100):** How well the role aligns with your stated career aspirations

Scores are saved back into the JSON files immediately, so partial runs are never lost.

### Rating Jobs

Click the three-dot menu on any row and select **Rate job** to open a modal with three options:
- **Applied** — you have applied or plan to apply
- **Dismissed** — not a match, hide from default view
- **Maybe** — keep for later review

Ratings are persisted to the JSON files and reflected as badges in the table.

---

## Job Data Schema

| Field | Type | Description |
|---|---|---|
| `title` | string | Job title |
| `company` | string | Hiring company name |
| `country` | string | Country of the role |
| `city` | string | City of the role |
| `location_type` | string | `"on-site"`, `"hybrid"`, or `"remote"` |
| `description` | string | Full job description (used for LLM analysis) |
| `requirements` | string | Job requirements (used for LLM analysis) |
| `perks` | string | Benefits and perks |
| `salary_range` | string | Salary range as advertised (free text) |
| `url` | string | Link to the original job posting |
| `datetime` | string (ISO 8601) | When the job was scraped or posted |
| `fit` | number or null | LLM-generated fit score 0-100, null if not yet analysed |
| `interest` | number or null | LLM-generated interest score 0-100, null if not yet analysed |
| `rating` | string or null | `"applied"`, `"dismissed"`, `"maybe"`, or null |

A deterministic `id` is computed at load time by hashing `title + company + url`. It is used in API calls but not stored in the JSON files.

---

## REST API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Serve the frontend |
| `GET` | `/api/jobs` | Return all non-duplicate jobs |
| `GET` | `/api/profile` | Profile status (CV loaded, aspirations loaded) |
| `GET` | `/api/config` | Non-secret LLM configuration |
| `POST` | `/api/analyse` | Start analysis (body: `{"mode": "all" or "new"}`) |
| `GET` | `/api/analyse/status` | Poll analysis progress |
| `PUT` | `/api/jobs/<id>/rating` | Set rating (body: `{"rating": "applied", "dismissed", "maybe", or null}`) |

---

## Testing

```bash
pytest -q
```

Tests cover server logic including job loading, duplicate detection, rating persistence, and API endpoints.

---

## Design Principles

- **Local-first:** All data stays on your machine. Nothing is transmitted except LLM API calls for analysis.
- **Portal-agnostic:** Any scraper that produces JSON conforming to the schema can feed the app. The application is not tied to any specific job portal.
- **Zero build step:** The frontend is a single HTML file. Clone, install Python deps, run.
- **Minimal dependencies:** Flask, boto3, httpx, PyPDF2, python-dotenv — that's it. No frontend frameworks.

---

## Dependencies

| Package | Purpose | License |
|---|---|---|
| Flask | Web server + REST API | BSD |
| python-dotenv | Load `.env` file | BSD |
| boto3 | AWS Bedrock API calls | Apache 2.0 |
| httpx | HTTP client for OpenAI / Mistral | BSD |
| PyPDF2 | Extract text from CV PDF | BSD |
| pytest | Testing | MIT |

---

## License

MIT
