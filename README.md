# Talent Market Scout Agent

A human-in-the-loop hiring-market research agent built with **LangGraph**, **LangChain**, **Gemini**, and the **Adzuna Jobs API**. It collects job advertisements, removes duplicates, calculates posting-based demand, employer, skill and salary statistics, and produces a validated JSON brief plus Markdown report.

## Requirements

- Python 3.11+ (the project was also developed with Python 3.14)
- Adzuna API credentials
- Google AI API key for Gemini narrative analysis (the deterministic report fallback still works when Gemini is unavailable)

## Setup (Windows PowerShell)

```powershell
py -3.14 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
```

Edit `.env` with your own API keys. Never commit `.env`. Keep `ADZUNA_SALARY_PERIOD` blank unless you have verified the unit returned by the selected Adzuna API/country. The application deliberately withholds salary percentiles when the period is unknown.

## Run the Streamlit app

```powershell
python -m streamlit run frontend/streamlit_app.py
```

## Run the CLI

```powershell
python -m app.main
```

## Run tests

```powershell
python -m pytest -v
```

Tests are offline and mock external services where appropriate. They do not consume Gemini or Adzuna quota.

## Architecture

`ScoutState` is the typed LangGraph state. The graph runs `intake → clarify (conditional) → plan → fetch → broaden (at most twice) → analyse → brief`. The clarification node uses `interrupt()` and the same thread ID is resumed with `Command(resume=...)`; `InMemorySaver` stores the paused state for the lifetime of the process. The Adzuna search is exposed as a LangChain `@tool` and bound to Gemini. If Gemini tool selection fails, the agent still calls Adzuna using the validated planned title rather than abandoning the search.

Python owns all countable metrics: unique postings, posting recency, top employers, per-posting skill frequency, salary disclosure, median and P25/P75 when comparable. Gemini produces structured narrative output using the Pydantic `MarketBrief` schema. For more than 200 postings, records are split into batches of at most 200 and each batch receives structured analysis.

## Important limitations

- Job advertisements measure advertised demand, not candidate supply, applicant competition, or time-to-fill. The hiring outlook is therefore conservative and explicitly caveated.
- Adzuna salary fields may not provide a verified currency/period on every country endpoint. Do not set a salary period without checking the API contract; mixed or unknown periods must not be compared. Predicted salary records are excluded from employer-disclosed salary statistics.
- Adzuna search results are a sample, not a complete census of all vacancies. A low result count is not proof that few jobs exist.
- `InMemorySaver` does not survive a server restart and is intended for this assessment/demo. A persistent checkpointer would be needed in production.
- Search relevance depends on title variants and Adzuna coverage. The app records errors and fallback behaviour in run notes.

## Assessment deliverables checklist

- [x] LangGraph `StateGraph`, typed state, conditional routing
- [x] Human-in-the-loop `interrupt()` and same-thread resume
- [x] LangChain `@tool` bound to the LLM; real Adzuna API
- [x] Pydantic structured output
- [x] Search broadening capped at two retries
- [x] Batch processing for more than 200 postings
- [ ] Run and save the two required live examples from the assessment: enter `Data Analyst` / `Bangalore` for the clear request; then `Engineer` / `Texas` and clarify it as a specific engineering role and city/region for the ambiguous request. The CLI saves JSON, Markdown, input and clarification files under `samples/`.
- [ ] Review the two sample JSON/Markdown outputs and questions files before submission
- [ ] Record the 2–3 minute walkthrough and publish the repository

Do not add the confidential assessment PDF or API keys to the public repository.
