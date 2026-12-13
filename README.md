# Talent Market Scout Agent

A human-in-the-loop talent market research agent built for the Joveo technical assessment. It accepts a hiring request, clarifies ambiguous inputs, uses a model-directed LangChain tool to fetch Adzuna job postings, deduplicates them, analyses demand/compensation/skills, and produces a Pydantic-backed JSON and Markdown market brief.

## Live Demo

Try the deployed Streamlit application:

**[Open Talent Market Scout](https://talent-market-scout-agent-rakshi.streamlit.app/)**

## Requirements

- Python 3.11 or 3.12
- Adzuna API credentials: https://developer.adzuna.com/
- Google AI Studio API key: https://aistudio.google.com/apikey

## Setup in VS Code (Windows PowerShell)

```powershell
python -m venv venv
.\\venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` and set `ADZUNA_APP_ID`, `ADZUNA_APP_KEY`, and `GOOGLE_API_KEY`.

Set `ADZUNA_COUNTRY` to the two-letter Adzuna market code (for example `in` or `us`) and set the corresponding `ADZUNA_CURRENCY`. Set `ADZUNA_SALARY_PERIOD` only after verifying the period represented by the salary values for your market/account.

## Run the CLI

```powershell
python -m app.main
```

The CLI pauses for clarifications and resumes the same LangGraph thread. It writes the final JSON and Markdown reports into `samples/`.

## Run the Streamlit interface

```powershell
streamlit run frontend/streamlit_app.py
```

## Run tests

```powershell
pytest -q
```

## Graph workflow

`START -> intake -> (clarify or plan) -> plan -> fetch -> (broaden or analyse) -> brief -> END`

The clarification node uses `interrupt()`. The caller resumes it with `Command(resume=...)` and the same `thread_id`. The checkpointer is LangGraph `MemorySaver` (an alias of `InMemorySaver`) for this local assessment implementation. It is not durable across application restarts.

The Adzuna API is exposed as a LangChain `@tool` and bound to Gemini. The model decides which title variants to search. The tool executes real Adzuna requests; returned records are stored in graph state and deduplicated by job ID/URL.

## Analysis methodology

- Employer frequency and skill occurrence are counted from retrieved postings.
- Each skill is counted at most once per posting; aliases such as `Postgres` and `PostgreSQL` map to one canonical skill.
- Salary analysis uses one observation per posting: the midpoint when both salary bounds exist, otherwise the one disclosed bound. The report identifies this calculation basis.
- Salary percentiles are calculated only if the collected salary records share one configured currency and period.
- Adzuna's public example response exposes `salary_min` and `salary_max`, but does not label a salary period in that example. Therefore, `ADZUNA_SALARY_PERIOD` is an explicit configuration assumption and must be checked against the market/account before reporting salaries as annual/monthly/hourly.
- Confidence tags use a documented implementation heuristic in `brief_node`: High at 20+ postings for a skill; Medium at 8–19; Low below 8. These cutoffs are project choices, not Joveo-prescribed thresholds.
- Hiring outlook is a directional classification derived from posting volume, employer spread and repeated skill patterns. Job advertisements do not directly measure candidate supply; the report states that limitation.

## Batching and limits

`split_batches()` supports the required 200-posting batch size. The local starter analysis aggregates all collected records in one pass, which is deterministic and does not send all descriptions to the LLM. For the assessment's more-than-200 case, test the splitter and keep any LLM extraction calls batch-scoped before merging. Adzuna retrieval is limited by configured pages/title and API access.

The configured `MINIMUM_POSTINGS` value (default 30) is a project threshold, not a requirement defined by Joveo. Search broadening is limited to two retries.

## Known limitations

- Adzuna coverage varies by market and may omit or truncate job description text.
- The skill dictionary is intentionally explicit and should be extended for niche roles.
- Salary period is not inferred from the numeric value; verify provider semantics before sharing a salary figure.
- `MemorySaver` is in-memory and loses paused threads after process restart. Use persistent checkpoint storage for a deployed service.
- Hiring outlook is directional because the input data contains job ads, not direct candidate supply data.
- The starter UI supports one active run per browser session; it is not a multi-user production service.

## Submission files to prepare

- Public GitHub repository
- `.env.example` (never commit `.env`)
- `samples/` containing one clear run and one ambiguous run, each with JSON and Markdown output and captured clarification Q&A where applicable
- One-page architecture write-up
- 2–3 minute demo walkthrough

Do not commit the confidential assessment PDF.
