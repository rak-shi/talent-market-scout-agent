# Talent Market Scout Agent — Design Notes

## Architecture
The solution uses a LangGraph `StateGraph` with a typed `ScoutState`. Nodes separate intake, clarification, search planning, API retrieval, broadening, analysis and brief generation. Conditional edges make both required decisions explicit: whether to pause for clarification and whether the collected sample is large enough to stop searching. This keeps routing inspectable and makes each stage independently testable.

## Human-in-the-loop
Vague roles or broad locations (for example, “Engineer” and “Texas”) route to a clarification node. It emits one to three targeted questions through LangGraph `interrupt()`. The UI/CLI collects answers and resumes with `Command(resume=answers)` using the same thread ID and checkpointer. Clear requests skip this pause. If the answer remains vague, the run stops safely instead of searching an ambiguous market.

## Failure modes and limitations
The agent uses Adzuna postings as a sample, so coverage and relevance depend on the API and search terms. Gemini quota/timeout failures can affect tool selection or narrative quality; in that case, Adzuna search uses the planned title and the brief falls back to deterministic evidence. Salary fields are not comparable unless currency and period are known and consistent; predicted salary records are excluded. Job ads do not reveal candidate supply, applicant competition or time-to-fill, so the hiring outlook is explicitly directional rather than a measured supply-demand balance. The in-memory checkpointer is lost on process restart.

## What I would build next
Persist checkpoints in a database, add a reviewable search-plan approval step, improve role/location relevance validation, verify salary units and currencies from source metadata, and evaluate the agent against a larger labelled set of job postings. I would also add observability for API latency, retries, result quality and LLM usage.
