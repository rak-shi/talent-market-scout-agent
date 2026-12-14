# Talent Market Scout Agent

An AI-powered, human-in-the-loop talent market research agent built for the Joveo technical assessment using **LangGraph, LangChain, Google Gemini, and the Adzuna Jobs API**.

The agent accepts a hiring request, identifies missing information, asks targeted clarification questions when needed, retrieves real job postings, removes duplicates, analyses market trends, and generates structured JSON and Markdown market reports.

## Live Demo

Try the deployed Streamlit application:

**[Open Talent Market Scout](https://talent-market-scout-agent-rakshi.streamlit.app/)**

## Key Features

- **Human-in-the-loop clarification:** Uses LangGraph `interrupt()` to clarify ambiguous job titles, locations, and hiring requirements.
- **Resumable workflow:** Resumes interrupted executions using `Command(resume=...)` and the same thread ID.
- **LLM-directed job search:** Gemini selects search queries and invokes the Adzuna API through a LangChain `@tool`.
- **Real job data:** Retrieves job postings from the Adzuna API.
- **Pagination and deduplication:** Collects results across API pages and removes duplicate postings.
- **Search broadening:** Retries with broader search criteria when the initial result count is insufficient, up to two retries.
- **Market analysis:** Analyses posting volume, employer frequency, skills, salary information, and job recency.
- **Structured reporting:** Generates Pydantic-validated JSON and readable Markdown reports.
- **Fallback handling:** Handles insufficient results and common API or LLM failures without inventing market data.

## Technology Stack

| Component | Technology |
|---|---|
| Language | Python |
| Agent orchestration | LangGraph |
| LLM integration | LangChain |
| Language model | Google Gemini |
| Job data source | Adzuna API |
| Data validation | Pydantic |
| Frontend | Streamlit |
| Testing | Pytest |

## Architecture

The application follows a state-driven LangGraph workflow.

```text
                  START
                    |
                  Intake
                    |
          Is clarification needed?
               /         \
             Yes          No
              |            |
           Clarify       Plan
              |            |
          Resume          Plan
              \            /
                   Fetch
                     |
              Enough results?
                /        \
              No          Yes
              |            |
           Broaden       Analyse
              |            |
           Retry limit?   Brief
              |            |
           Fetch/Analyse   END
```

The clarification node uses `interrupt()`. The workflow resumes with `Command(resume=...)` using the same `thread_id`.

The application uses LangGraph's `InMemorySaver` checkpointer for the assessment implementation. Paused executions are not durable across application restarts.

## Project Structure

```text
market-scout-agent/
│
├── app/
│   ├── graph/
│   │   ├── state.py
│   │   ├── nodes.py
│   │   └── workflow.py
│   │
│   ├── schemas/
│   │   └── brief.py
│   │
│   ├── services/
│   │   ├── analysis.py
│   │   └── report.py
│   │
│   ├── tools/
│   │   └── jobs_api.py
│   │
│   └── main.py
│
├── frontend/
│   └── streamlit_app.py
│
├── samples/
│
├── tests/
│
├── .env.example
├── .gitignore
├── requirements.txt
├── README.md
└── WRITEUP.md
```

## Requirements

- Python 3.11 or later
- Adzuna API credentials
- Google AI Studio API key

Get API credentials:

- Adzuna: https://developer.adzuna.com/
- Google AI Studio: https://aistudio.google.com/apikey

## Installation and Setup

### 1. Clone the repository

```bash
git clone https://github.com/rak-shi/talent-market-scout-agent.git

cd talent-market-scout-agent
```

### 2. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv

.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```powershell
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy the example environment file:

```powershell
Copy-Item .env.example .env
```

Add your credentials to `.env`:

```env
ADZUNA_APP_ID=your_app_id
ADZUNA_APP_KEY=your_app_key
ADZUNA_COUNTRY=in

GOOGLE_API_KEY=your_google_api_key
GEMINI_MODEL=your_supported_gemini_model

ADZUNA_SALARY_PERIOD=
```

Configure the Adzuna country code for your target market. Configure the salary currency and period only after verifying the API's salary semantics for that market.

**Security:** Never commit `.env` or expose API credentials in screenshots, logs, or public repositories.

## Running the Application

### Streamlit interface

```powershell
python -m streamlit run frontend/streamlit_app.py
```

Open the local URL displayed in the terminal.

### CLI application

```powershell
python -m app.main
```

The CLI supports clarification and resumes the same LangGraph thread after the user provides an answer. Generated JSON and Markdown reports are written to `samples/`.

## Running Tests

Run the complete test suite:

```powershell
python -m pytest -v
```

The test suite covers:

- Graph routing and clarification
- Search broadening and retry limits
- API failure and quota handling
- Employer and skill analysis
- Salary validation and calculations
- Recency analysis
- Batch splitting
- Structured report generation
- JSON serialization and Markdown consistency

**Latest local test result:** 22 tests passed.

## Job Retrieval and Processing

The Adzuna integration is exposed as a LangChain `@tool` and bound to Gemini.

The model selects suitable job-search queries, while the tool performs the actual API requests.

The retrieval layer:

- Supports paginated Adzuna requests.
- Collects up to the configured target, capped at 200 postings.
- Uses a maximum of four API pages per search.
- Removes duplicate postings using job identifiers and URLs.
- Records the API-reported total and the number of postings actually retrieved.

The configured retrieval limits are safeguards, not a guarantee that every matching job in the market will be collected.

## Market Analysis Methodology

### Job demand

Analyses the number of retrieved job postings and their distribution across employers.

### Employer analysis

Counts postings by employer to identify organizations with repeated hiring activity.

### Skills analysis

- Identifies skills from available job-posting information.
- Counts each skill at most once per posting.
- Normalizes common aliases such as `Postgres` and `PostgreSQL`.

### Salary analysis

- Uses one salary observation per posting.
- Uses the midpoint when both salary bounds are available.
- Uses the disclosed bound when only one is available.
- Calculates percentiles only when salary observations have a consistent configured currency and period.
- Does not invent missing salary information.

Adzuna salary values must be interpreted carefully. The salary period is configured explicitly rather than inferred from the numeric value.

### Recency analysis

Analyses posting dates against the selected date range to estimate recent hiring activity.

### Confidence and hiring outlook

Confidence labels are implementation heuristics based on the number of supporting postings:

| Supporting postings | Confidence |
|---|---|
| 20 or more | High |
| 8–19 | Medium |
| Fewer than 8 | Low |

The hiring outlook uses one of the assessment's required classifications:

- Favourable
- Competitive
- Hard to fill

The classification is directional and based on observed job advertisements, employer spread, and recurring skill patterns. Job postings do not directly measure candidate supply, so the report communicates this limitation.

## Batching and Processing Limits

The analysis supports a batch size of up to 200 postings.

When the collected result set exceeds 200 postings:

1. The postings are divided into batches of up to 200.
2. Each batch is processed separately for LLM-based analysis.
3. Batch results are combined for the final market brief.

The retrieval layer is separately limited by the configured target, page count, and Adzuna API access.

Search broadening is limited to two retries. The minimum-posting threshold is an implementation setting, not a Joveo-prescribed value.

## Known Limitations

- Adzuna coverage varies by location and job category.
- Job descriptions may be missing or incomplete.
- Skill extraction depends on the configured skill dictionary.
- Salary comparisons require consistent currency and period information.
- Hiring outlook is directional because job advertisements do not provide direct candidate-supply data.
- `InMemorySaver` does not persist interrupted workflows across application restarts.
- The Streamlit application is an assessment/demo implementation, not a multi-user production service.

## Submission Deliverables

- Public GitHub repository
- `.env.example` with no real credentials
- Sample JSON and Markdown market reports in `samples/`
- One-page architecture and implementation write-up in `WRITEUP.md`
- Live Streamlit demonstration
- 2–3 minute demo walkthrough video (add its link here once uploaded)

**Repository:** https://github.com/rak-shi/talent-market-scout-agent

**Live application:** https://talent-market-scout-agent-rakshi.streamlit.app/

Do not commit the confidential assessment PDF or any API secrets.

---

## Author

Developed as a technical assessment project demonstrating agent orchestration, human-in-the-loop workflows, external API integration, market data analysis, structured outputs, and automated testing.