# Required assessment sample runs

The assessment asks for two actual runs, each with final JSON, final Markdown, original input and clarification questions/answers:

1. Clear request: `Data Analyst` in `Bangalore`. It should skip the clarification pause.
2. Ambiguous request: `Engineer` in `Texas`. It should pause and ask what engineering discipline and what Texas location to use. Example answer: `Software Engineer`, `Austin, Texas`.

Run `python -m app.main` from the repository root twice with those exact requests. The CLI writes `clear_request_*` and `ambiguous_request_*` files here. Review the outputs and make sure they contain real postings from your own API run before submission. Existing sample files are earlier development runs and should be overwritten by these assessment-specific runs. Do not present old Hyderabad/Data Science outputs as the requested Bangalore example.
