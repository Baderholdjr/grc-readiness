# Intake

Drop client documents here, in a pull request, to draft the engagement record automatically.

**How:** On GitHub choose **Add file → Upload files**, select the documents, and choose
*Create a new branch … and start a pull request*. The **Ingest** workflow:

1. Imports any file that matches an intake template (see `templates/intake/`) exactly as written, and any
   **control register** (your GRC tool's controls export, or your own controls spreadsheet with a column of
   framework mappings) into `existing-controls.yaml`, with claims and gaps from each control's status.
   (A file whose first row matches an intake template is imported as that template instead.)
2. Sends every other document (Word, PDF, Excel, Markdown, text) to Claude to draft:
   client profile, AI usage, what's in place, AI inventory, gaps, evidence pointers, and
   client *claims* against the four-part evidence test. Every item cites its source.
   This only happens if `ingest: {ai_drafting: true}` is set in `engagement/engagement.yaml`, and the engine can
   sign in to the Anthropic API: either through workload identity (`ingest.anthropic_identity`, no stored key) or
   with an `ANTHROPIC_API_KEY` secret.
3. Commits the drafted YAML to your PR and comments a report: what was added, open questions,
   anything dropped.

Nothing is ever marked `verified` by ingestion. Client statements become `claimed` legs; an
analyst confirms them with evidence in later PRs.

Files already ingested are listed with their hash in `.processed.yaml`; changed files are re-read.

**Confidentiality:** documents committed here live in this (private) repo's history, and with AI
drafting enabled their text is sent to the Anthropic API. Don't upload anything the client hasn't
agreed to share that way.

**Timesheets** go in `intake/timesheets/` (Toggl, Harvest, Clockify or CSV exports). They are read by the *Hours* workflow, not by ingestion.
