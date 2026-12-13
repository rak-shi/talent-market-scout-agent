# Talent Market Scout Agent – Technical Approach

## Overview

I built the Talent Market Scout Agent to help recruiters understand hiring activity for a particular job role and location. Instead of relying on a single job search, the agent collects job postings, analyses the available information and generates a structured market brief with supporting evidence.

## Architecture and Workflow

I used **LangGraph** to manage the agent workflow through a `StateGraph` and a typed `ScoutState`. I separated the process into smaller stages: request validation, clarification, search planning, job retrieval, search broadening, analysis and report generation.

For job data, I integrated the **Adzuna API** using a LangChain `@tool`, which is made available to the Gemini model. The agent can select relevant job titles, retrieve postings and broaden the search when the initial results are insufficient. Duplicate postings are removed before analysis.

## Human-in-the-Loop

One important part of the implementation is handling unclear hiring requests. For example, if someone enters "Engineer" and "Texas", the agent asks targeted questions to understand the engineering role and the preferred location.

I implemented this using LangGraph's `interrupt()` and `Command(resume=...)`, with a checkpointer and the same thread ID to resume the workflow. Clear requests, such as "Data Analyst in Bangalore", can proceed without this clarification step.

## Data Analysis and Report Generation

I used Python for the main calculations, including posting volume, recent job activity, employer counts, skill frequency and salary statistics. Skills are counted only once per posting, and supported aliases are grouped together.

For larger datasets, postings are processed in batches of up to 200. Gemini generates the final structured brief using a Pydantic schema. The application also produces a Markdown report.

Salary figures are handled carefully: predicted salaries are not treated as employer disclosures, and comparable salary statistics are only reported when the currency and salary period are known and consistent.

## Testing and Limitations

I tested both clear and ambiguous requests, including searches that returned no results and searches with a larger number of postings. The automated test suite contains **22 tests, all of which passed**.

The agent uses Adzuna data, so the results depend on API coverage and search relevance. A small sample may not represent the entire hiring market. Job postings also cannot establish candidate supply, applicant competition or time-to-fill. For this reason, the hiring outlook is presented as directional rather than a measured supply-demand conclusion.

The current implementation uses an in-memory checkpointer, so workflow checkpoints are not retained after the application process restarts.

## Future Improvements

I would like to add persistent checkpoint storage, improve job-title and location matching, introduce search-plan approval and strengthen skill extraction. I would also add monitoring for API usage, latency, retries and report quality.