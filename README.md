# Talent Market Scout Agent

An AI-powered, human-in-the-loop talent market research agent built for the Joveo technical assessment using **LangGraph, LangChain, Google Gemini, and the Adzuna Jobs API**.

The agent accepts a hiring request, identifies missing information, asks targeted clarification questions when needed, retrieves real job postings, removes duplicates, analyses market trends, and generates structured JSON and Markdown market reports.

## Live Demo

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

## System Architecture

The following diagram illustrates the six-layer architecture of the Talent Market Scout Agent, from recruiter interaction to final market intelligence reports.

![Talent Market Scout Agent – Six-Layer System Architecture](docs/architecture.png)

### Architecture Overview

1. **User Interaction Layer:** Recruiter input, Streamlit interface, and clarification questions.
2. **AI Orchestration Layer:** LangGraph StateGraph, typed state, conditional routing, clarification, and workflow resumption.
3. **AI & Tool Integration Layer:** Google Gemini, LangChain, job-search tool, and Pydantic validation.
4. **External Data Layer:** Adzuna API, pagination, job retrieval, and duplicate removal.
5. **Data Processing & Analytics Layer:** Normalization, batch processing, employer, skill, salary, recency, and demand analysis.
6. **Output & Reporting Layer:** Structured JSON, Markdown reports, market insights, and recommendations.

### Workflow

```text
Recruiter
   |
Streamlit Interface
   |
LangGraph Workflow
   |
Clarification Required?
   | Yes → Ask Questions → Resume Workflow
   | No
   |
Search Planning (Gemini)
   |
LangChain Job Search Tool
   |
Adzuna Jobs API
   |
Job Retrieval & Deduplication
   |
Market Analysis
   |
Pydantic Validation
   |
JSON & Markdown Reports
   |
Recruiter Results
```

The clarification workflow uses `interrupt()` and `Command(resume=...)` with the same thread ID. The application uses LangGraph's `InMemorySaver` checkpointer for the assessment implementation.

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
├── docs/
│   └── architecture.png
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

### Streamlit Interface

```powershell
python -m streamlit run frontend/streamlit_app.py
```

Open the local URL displayed in the terminal.

### CLI Application

```powershell
python -m app.main
```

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

These limits are safeguards and do not guarantee that every matching job in the market will be collected.

## Market Analysis Methodology

### Job Demand

Analyses the number of retrieved job postings and their distribution across employers.

### Employer Analysis

Counts postings by employer to identify organizations with repeated hiring activity.

### Skills Analysis

- Identifies skills from available job-posting information.
- Counts each skill at most once per posting.
- Normalizes common aliases such as `Postgres` and `PostgreSQL`.

### Salary Analysis

- Uses one salary observation per posting.
- Uses the midpoint when both salary bounds are available.
- Uses the disclosed bound when only one is available.
- Calculates percentiles only when salary observations have a consistent configured currency and period.
- Does not invent missing salary information.

### Recency Analysis

Analyses posting dates against the selected date range to estimate recent hiring activity.

### Confidence and Hiring Outlook

Confidence labels are implementation heuristics based on the number of supporting postings:

| Supporting postings | Confidence |
|---|---|
| 20 or more | High |
| 8–19 | Medium |
| Fewer than 8 | Low |

The hiring outlook uses one of the required classifications:

- Favourable
- Competitive
- Hard to fill

The classification is directional and based on observed job advertisements, employer spread, and recurring skill patterns. Job postings do not directly measure candidate supply, so the report communicates this limitation.

## Batching and Processing Limits

The analysis pipeline supports processing postings in batches of up to 200.

When more than 200 postings are supplied to the analysis pipeline:

1. Postings are divided into batches of up to 200.
2. Each batch is processed separately for LLM-based analysis.
3. Batch results are combined into the final market brief.

**Current retrieval limitation:** The Adzuna retrieval configuration caps the target at 200 postings per search. Therefore, the more-than-200-posting batch-processing path is supported by the analysis implementation but is not reached through the current default retrieval limit.

Search broadening is limited to two retries.

## Known Limitations

- Adzuna coverage varies by location and job category.
- Job descriptions may be missing or incomplete.
- Skill extraction depends on the configured skill dictionary.
- Salary comparisons require consistent currency and period information.
- Hiring outlook is directional because job advertisements do not provide direct candidate-supply data.
- `InMemorySaver` does not persist interrupted workflows across application restarts.
- The default retrieval target is capped at 200 postings per search.
- The application is an assessment/demo implementation, not a multi-user production service.

## Sample Outputs

The `samples/` directory contains examples for:

- Clear hiring requests that proceed without clarification.
- Ambiguous hiring requests that require clarification.
- Structured JSON market briefs.
- Readable Markdown market reports.

These examples demonstrate the application's input, clarification, and reporting workflows.

## Submission Deliverables

- Public GitHub repository
- `.env.example` without real credentials
- Sample JSON and Markdown market reports
- System architecture diagram
- One-page implementation write-up (`WRITEUP.md`)
- Live Streamlit demonstration
- 2–3 minute demo walkthrough video (link to be added after recording)

**Repository:** https://github.com/rak-shi/talent-market-scout-agent

**Live Application:** https://talent-market-scout-agent-rakshi.streamlit.app/

## Author

Developed as a technical assessment project demonstrating agent orchestration, human-in-the-loop workflows, external API integration, market data analysis, structured outputs, and automated testing.
