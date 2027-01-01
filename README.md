# (Example Client) — ISO 42001 readiness reports


<!-- Published automatically from the main branch. Do not edit this branch. -->

**As of 2027-01-01.** Rebuilt automatically after every change to `main` and once a day. Use the branch history to see any earlier day; for a frozen copy to share with an auditor, publish a Release.

| Report | What it shows |
|---|---|
| [Analyst brief](brief.md) | The 9-section orientation brief · [download Word](example-client-iso42001-brief.docx?raw=1) |
| [Control matrix](control-matrix.md) | Every requirement with the four-part evidence test ([CSV](control-matrix.csv)) |
| [Statement of Applicability](soa.md) | Which requirements apply, with justification and status ([CSV](soa.csv)) |
| [Gap register](gap-register.md) | Open and closed gaps with owners and due dates ([CSV](gap-register.csv)) |
| [Evidence index](evidence-index.md) | Requirement → evidence traceability ([CSV](evidence-index.csv)) |
| [Excel workbook](example-client-iso42001-workbook.xlsx?raw=1) | Control matrix, SoA, gaps, evidence, findings, impact assessments, documents and review actions (and hours, in the internal reports) in one workbook, with a live summary sheet |
| [Client view](client-view.md) | For the client's people: progress, dates and 78 open request(s) by owner ([HTML to share](client-view.html?raw=1)) |
| [Gap assessment](gap-assessment.md) | Client-facing: how far the existing setup goes, the gaps to close and the roadmap ([Word](gap-assessment.docx?raw=1)) |
| [Policies and procedures](documents.md) | 0 of 17 library documents approved and current |
| [Internal audit](internal-audit.md) | Audit programme, per-audit reports and workpaper results (9.2) |
| [Corrective actions](corrective-actions.md) | Nonconformities, OFIs and corrective actions (10.2) ([CSV](corrective-actions.csv)) |

## Readiness summary


- **Ready:** 0 / 65 applicable requirements
- **Evidence-test legs verified:** 5.4%
- **Open gaps:** 12 of 13
- **Open nonconformities:** 0 major · 1 minor

- **Policies and procedures:** 0 of 17 approved and current

- **Expired evidence:** 3 · **Failing collector checks:** 2
- **Budget:** 18 / 200 hours

| Test | ✅ Verified | 🟡 Partial | ❔ Claimed | ⬜ Not started |
|---|---|---|---|---|
| Documented | 2 | 13 | 9 | 41 |
| Implemented | 7 | 12 | 7 | 39 |
| Evidence exists | 5 | 3 | 0 | 57 |
| Tested | 0 | 1 | 0 | 64 |

**Validation:** 1 errors · 32 warnings · 16 unverified claims

<details><summary>Errors (1)</summary>

- `E007` A.6.2.6.implemented is 'verified' but all cited evidence has expired. — `engagement/controls/A.6.2.6.yaml`

</details>

<details><summary>Warnings (32)</summary>

- `W101` 6.1.2.implemented: EV-004 expires 2027-01-28. — `engagement/controls/6.1.2.yaml`
- `W101` 6.1.2.evidenced: EV-004 expires 2027-01-28. — `engagement/controls/6.1.2.yaml`
- `W101` 8.2.implemented: EV-004 expires 2027-01-28. — `engagement/controls/8.2.yaml`
- `W101` 8.2.evidenced: EV-004 expires 2027-01-28. — `engagement/controls/8.2.yaml`
- `W101` A.4.2.implemented: EV-002 expires 2027-01-03. — `engagement/controls/A.4.2.yaml`
- `W101` A.4.2.implemented: EV-003 expires 2027-01-05. — `engagement/controls/A.4.2.yaml`
- `W101` A.6.2.4.implemented: EV-009 expires 2027-01-03. — `engagement/controls/A.6.2.4.yaml`
- `W101` A.6.2.4.evidenced: EV-011 expires 2027-01-29. — `engagement/controls/A.6.2.4.yaml`
- `W102` A.6.2.4 operates in practice but is not codified in an approved document. — `engagement/controls/A.6.2.4.yaml`
- `W101` A.6.2.5.implemented: EV-009 expires 2027-01-03. — `engagement/controls/A.6.2.5.yaml`
- `W101` A.6.2.5.implemented: EV-011 expires 2027-01-29. — `engagement/controls/A.6.2.5.yaml`
- `W101` A.6.2.5.evidenced: EV-011 expires 2027-01-29. — `engagement/controls/A.6.2.5.yaml`
- `W102` A.6.2.5 operates in practice but is not codified in an approved document. — `engagement/controls/A.6.2.5.yaml`
- `W101` A.6.2.8.implemented: EV-019 expires 2027-01-02. — `engagement/controls/A.6.2.8.yaml`
- `W102` A.6.2.8 operates in practice but is not codified in an approved document. — `engagement/controls/A.6.2.8.yaml`
- `W101` A.7.5.implemented: EV-018 expires 2027-01-02. — `engagement/controls/A.7.5.yaml`
- `W101` A.7.5.evidenced: EV-018 expires 2027-01-02. — `engagement/controls/A.7.5.yaml`
- `W102` A.7.5 operates in practice but is not codified in an approved document. — `engagement/controls/A.7.5.yaml`
- `W104` GAP-01 is past due (2026-11-20). — `engagement/gaps.yaml`
- `W104` GAP-02 is past due (2026-12-18). — `engagement/gaps.yaml`
- `W104` GAP-03 is past due (2026-12-18). — `engagement/gaps.yaml`
- `W104` GAP-04 is past due (2026-11-25). — `engagement/gaps.yaml`
- `W104` GAP-05 is past due (2026-12-18). — `engagement/gaps.yaml`
- `W104` GAP-06 is past due (2026-11-30). — `engagement/gaps.yaml`
- `W104` GAP-07 is past due (2026-11-30). — `engagement/gaps.yaml`
- `W104` GAP-10 is past due (2026-11-20). — `engagement/gaps.yaml`
- `W104` GAP-11 is past due (2026-11-13). — `engagement/gaps.yaml`
- `W104` GAP-12 is past due (2026-12-11). — `engagement/gaps.yaml`
- `W108` EV-101 (Engagement repo: main branch protection) collector check is failing: Baderholdjr/grc-readiness@main: 0 approval(s), checks=['Code scan (bandit)', 'Dependency locks are current', 'Dependency vulnerabilities (pip-audit)', 'Workflow scan (zizmor)', 'validate'] | requires 0 approval(s); expected — `engagement/evidence/collected.yaml`
- `W108` EV-102 (Engagement repo: independent review of merged changes (90 days)) collector check is failing: Baderholdjr/grc-readiness: 0/72 merged PRs independently approved (90d) | 72 of 72 merged PRs had no independent approval: #89, #88, #87, #86, #85, #84, #83, #82, #81, #80, #79, #78, #77, #76, #75, # — `engagement/evidence/collected.yaml`
- `W140` 17 of 17 library documents not started: DOC-SCOPE, DOC-AI-POLICY, DOC-ROLES, DOC-RISK, DOC-IMPACT, DOC-OBJECTIVES, DOC-PEOPLE, DOC-DOCINFO, DOC-RESOURCES, DOC-LIFECYCLE, DOC-DATA, DOC-COMMS, DOC-USE, DOC-THIRDPARTY, DOC-AUDIT, DOC-REVIEW, DOC-IMPROVE (`grc docs new all`). — `engagement/documents`
- `W151` No management review has been held, and the Stage 1 audit date is 2027-02-22. — `engagement/reviews`

</details>

