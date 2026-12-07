# New-client example: Brightwater Dental Labs (fictional)

Files for a from-scratch proof of concept: a new client repository, an ISO 27001 engagement, the client's intake
documents, the client site and the first reports. Everything here is invented: the company, the people, the
systems and the links.

| File | Use |
|---|---|
| `protect-main-ruleset.json` | Branch rules for `main` (Settings → Rules → Rulesets → New ruleset → Import a ruleset): changes only through pull requests whose `validate / validate` check passes, no bypass, no deletion or force-push |
| `brightwater-intake/controls.csv` | The client's own statements about what is in place (intake template `controls.csv`) |
| `brightwater-intake/evidence.csv` | Where the client keeps its records (intake template `evidence.csv`) |
| `brightwater-intake/gaps.csv` | What the client already knows is missing (intake template `gaps.csv`) |
| `brightwater-intake/Brightwater IT and security overview.docx` | A one-page overview, read by AI drafting when it is turned on |

Upload the four intake files to the client repository's `intake/` folder in a pull request; the **Ingest**
workflow drafts the record from them. Ingesting the three spreadsheets alone (no AI) gives 3 gaps, 4 evidence
pointers and 6 client claims, with nothing marked verified.
