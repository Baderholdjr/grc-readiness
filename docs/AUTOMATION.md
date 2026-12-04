# Automation setup

Two automations keep the engagement record current without hand-editing:

| | What it does | Trigger | Output |
|---|---|---|---|
| **Ingest** (`ingest.yml`) | Drafts engagement data from client documents uploaded to `intake/` | A PR that adds or changes files in `intake/` | A commit on that PR, plus a report comment |
| **Collect** (`collect.yml`) | Pulls fresh evidence from GitHub, Drata and the cloud | Daily, or **Actions → Collect evidence → Run workflow** | A rolling **Evidence refresh** PR |

Both only *propose* changes. A person merges every PR, and nothing automated can mark a control `verified`.

**One-time repository setting:** go to **Settings → Actions → General → Workflow permissions** and tick **Allow GitHub Actions to create and approve pull requests**. Without it, the collector can't open its refresh PR. Since June 2026 GitHub holds the checks of any pull request a
workflow opens or updates (they show *Approve workflows to run*); every engine workflow that opens one approves its
own held runs straight after (its job has `actions: write`), so the required `validate` check runs and the pull
request can be merged once it passes.

All credentials go in the repo under **Settings → Secrets and variables → Actions**. Anything that isn't configured is skipped, never failed. You can turn things on one at a time.

---

## 1. Document ingestion

1. **Spreadsheet templates (no AI).** These work with no setup. Send the client the files in `templates/intake/`. Uploaded CSV or XLSX files with those headers are imported exactly as written.
2. **AI drafting.** This is for any Word, PDF, Excel, Markdown or text document.
   - Get the client's agreement first. Document text is sent to the Anthropic API.
   - Give it access to the Anthropic API, in one of two ways:
     - **Workload identity (recommended, no stored key):** see [Signing in to the Anthropic API without a key](#signing-in-to-the-anthropic-api-without-a-key) below.
     - **API key:** add a **secret** named `ANTHROPIC_API_KEY` (from the Claude Console), one key per repository.
   - In `engagement/engagement.yaml`, set:
     ```yaml
     ingest:
       ai_drafting: true
       model: claude-sonnet-5-5   # or claude-opus-5-5 for harder documents
     ```
3. **Use it.** Go to **Add file → Upload files** and upload into `intake/`. Choose **Create a new branch** and start a pull request. Within a couple of minutes, the PR gets a drafted commit and a report comment with:
   - new gaps, evidence pointers, inventory items and claims
   - **open questions** for the analyst
   - anything that was dropped or left unchanged

**What ingestion will and won't do:**
- Fills `client.overview`, `ai_usage`, `scope.statement` and `in_place` only if they're empty. Otherwise it lists them as suggestions in the report.
- Adds gaps, evidence pointers and inventory items with new IDs. It skips near-duplicates of existing items.
- Moves a control leg from `not_started` to `claimed` when a document says the control exists. It never touches a leg that's already `partial` or `verified`, and it never sets `verified`.
- Drops anything without a source citation, or that uses a requirement ID not in the catalog.
- Records each processed file and its hash in `intake/.processed.yaml`. Uploading a changed version re-reads it.


### Signing in to the Anthropic API without a key

With Workload Identity Federation, GitHub proves which repository and event is running, and Anthropic gives the job
a short-lived token for that run. There's no API key to store, rotate or leak. When `ANTHROPIC_API_KEY` is set it
still wins, so you can switch over and then delete the secret.

1. **In the Claude Console** (once): **Settings → Workload identity → Connect workload → GitHub Actions**. The
   wizard registers GitHub as an issuer (`https://token.actions.githubusercontent.com`, discovery mode), creates a
   service account and a federation rule:
   - **Subject prefix:** an exact match unless it **ends with `*`**, which makes it a prefix match. GitHub's
     subject now carries the owner's and repository's numeric ids:
     `repo:<owner>@<owner id>/<repo>@<repo id>:pull_request`. So for every repository whose name starts with
     `test-`: `repo:<owner>@<owner id>/test-*`; for one repository: `repo:<owner>@<owner id>/<repo>@<repo id>:*`.
     Leave the event part open: ingestion runs on pull requests (`…:pull_request`), document fill on
     `…:workflow_dispatch`-style subjects, not only on `main`. The owner id is in any failed attempt's
     Authentication event (`repository_owner_id`), or at `https://api.github.com/users/<owner>`.
   - **Audience:** `https://api.anthropic.com`. **Claims:** `repository_owner` = `<owner>`.
   - **Allowed events:** not "only push": ingestion runs on `pull_request` and document fill on `workflow_dispatch`.
     Use the advanced match with the subject prefix above, which allows any event for those repositories (GitHub
     never gives fork pull-request runs an identity token).
   - **Workspace:** the one the repositories' usage should count against; the token lifetime can stay at 10
     minutes (the engine asks again when it runs out).
2. **Give the repository the ids** (identifiers, not credentials), in either place:
   - in `engagement/engagement.yaml`, through a reviewed pull request:
     ```yaml
     ingest:
       ai_drafting: true
       anthropic_identity:
         federation_rule_id: fdrl_…
         organization_id: 00000000-0000-0000-0000-000000000000
         service_account_id: svac_…
         workspace_id: wrkspc_…        # optional when the rule covers one workspace
     ```
   - or as repository **variables** (Settings → Secrets and variables → Actions → Variables):
     `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`,
     `ANTHROPIC_WORKSPACE_ID`. A variable that is set wins over the record.
3. **The workflows** `ingest.yml` and `docs.yml` need `id-token: write` (client repositories made from engine 0.32.0
   on have it; older ones need that line added once, since the upgrade PR can't change workflow files).
4. Run an ingestion. If Anthropic refuses the exchange, the report says so; the Console's **Authentication
   history** tab gives the reason (most often `match_subject_prefix`: a prefix without the trailing `*`, or without the `@<id>` parts). Then delete the
   `ANTHROPIC_API_KEY` secret and revoke the key.

The repository variables are read by the engine's workflows only to request that token. A job with `id-token: write`
can ask GitHub for an identity token for any audience, so keep each cloud's trust (AWS roles, for example) pinned to
the repository and branch it is meant for.

---

## 2. Evidence collection

Edit `engagement/collectors.yaml` to point the checks at the client's real repos, buckets, Drata policies and so on. Then add the credentials below. Use **read-only** access everywhere.

### GitHub (client repos)

Create a **secret** `GH_COLLECTOR_TOKEN`: a fine-grained personal access token, or better, a GitHub App token, that can read only the client's repositories. Repository permissions, all **Read-only**:

- Metadata
- Contents
- Pull requests
- Actions
- Administration (needed only to read classic branch protection; rulesets are readable without it)

The three self-checks (EV-101 to EV-103) use the workflow's own token and need nothing.

| Collector | Proves | Typical requirement |
|---|---|---|
| `github.branch_protection` | Required reviews, required checks, and blocked force pushes on a branch | A.6.2.5 |
| `github.pr_reviews` | Share of merged PRs independently approved, optionally filtered by label | A.6.2.5, A.6.2.4 |
| `github.workflow_runs` | A gate workflow runs regularly and passes | A.6.2.4, A.6.2.6 |
| `github.file_present` | A policy or config file exists; records its hash and last change | A.6.1.3 |

### Drata

Create a **secret** `DRATA_API_KEY` (a read-only API key from Drata). For a non-US region, add a **variable** `DRATA_API_BASE`. The default is `https://public-api.drata.com/public/v2`.

| Collector | Proves |
|---|---|
| `drata.policies` | Named policies exist, are approved, and are within renewal |
| `drata.risks` | The AI risk register is populated; every risk has an owner and a treatment |
| `drata.vendors` | AI suppliers are in the vendor program; reviews aren't overdue |
| `drata.training` | AI-awareness training completion rate (counts only, no names) |
| `drata.monitoring_tests` | Selected Drata monitoring tests are passing (needs `workspace_id`) |

### AWS (OIDC; no stored keys)

1. In the client's AWS account, create an IAM OIDC identity provider for `token.actions.githubusercontent.com`.
2. Create a role that this repo can assume. Restrict the trust policy's `sub` to `repo:<owner>/<repo>:ref:refs/heads/main`.
3. Attach this read-only policy:
   ```json
   {"Version": "2012-10-17", "Statement": [{"Effect": "Allow", "Resource": "*", "Action": [
     "cloudtrail:DescribeTrails", "cloudtrail:GetTrailStatus",
     "s3:GetEncryptionConfiguration", "s3:GetBucketVersioning", "s3:GetBucketPublicAccessBlock",
     "logs:DescribeLogGroups"]}]}
   ```
4. Add **variables** `AWS_ROLE_ARN` and optionally `AWS_REGION` (default `us-east-1`). In `collectors.yaml`, write `region: "${AWS_REGION}"` to use it.

### Azure (OIDC)

Create an app registration with a federated credential for this repo's `main` branch, and grant it **Reader** on the subscription. Add **variables** `AZURE_CLIENT_ID`, `AZURE_TENANT_ID` and `AZURE_SUBSCRIPTION_ID`. In `collectors.yaml`, set `enabled: true` on the Azure checks.

### Google Cloud (workload identity federation)

Create a workload identity pool and provider for GitHub, and a service account with `logging.sinks.list` and `storage.buckets.get` (a custom role, or Logging Viewer plus Storage Legacy Bucket Reader). Add **variables** `GCP_WORKLOAD_IDENTITY_PROVIDER` and `GCP_SERVICE_ACCOUNT`, then enable the GCP checks.

---

### Jira (incidents, changes, approvals, concerns)

Add **variables** `JIRA_BASE_URL` (e.g. `https://acme.atlassian.net`) and `JIRA_EMAIL` (a read-only user), and the **secret** `JIRA_API_TOKEN` (that user's API token). One collector, `jira.issues`, runs a JQL query and checks what the process promises:

```yaml
- evidence: EV-140
  title: AI incidents are assigned and resolved within 30 days
  collector: jira.issues
  type: record
  params:
    jql: 'project = AIOPS AND issuetype = "AI Incident" AND created >= -180d'
    min_count: 0
    require_assignee: true
    resolved_within_days: 30        # resolved tickets took longer -> fail
    max_open_age_days: 30           # open tickets older than this -> fail
    require_fields: [customfield_10050]   # e.g. an approval or root-cause field must be filled
  supports: ["A.8.4:evidenced"]
```

Use the same collector for model release approvals, change requests (6.3), reported concerns (A.3.3) or risk treatment tickets. The ticket keys become the population an internal audit samples from.

### SharePoint (Microsoft Graph)

Register an app with the **application** permission `Sites.Read.All` (or `Sites.Selected` scoped to the AIMS site) and admin consent. Add **variables** `MS_TENANT_ID`, `MS_CLIENT_ID` and the **secret** `MS_CLIENT_SECRET`.

```yaml
- evidence: EV-141
  title: Approved AI policies are published and current in SharePoint
  collector: sharepoint.documents
  type: document
  params:
    site: "acme.sharepoint.com:/sites/AIMS"
    library: Documents
    folder: Policies/AI
    names: ["AI Policy", "Impact Assessment Procedure"]
    max_age_days: 400
    require_major_version: true     # latest version must be published (3.0), not a draft (3.1)
```

### Google Drive

Uses the same GCP sign-in as the cloud checks (workload identity). Enable the **Google Drive API** in that project and share the folder (or the shared drive) with the service account as **Viewer**. Then `gdrive.documents` takes `folder_id`, `names` and `max_age_days`, like the SharePoint check; for a folder in a shared drive, add `drive_id`.

### Identity providers (MFA and unused accounts)

Four checks look at the client's sign-in system: every active account uses MFA, MFA is required by policy, and accounts nobody has used are switched off. Snapshots keep the provider's account **ids** (for example `00u1a2b3` or a GUID), statuses and dates only, never names or email addresses. The client looks an id up in their own admin console.

| Collector | Fails when | Sign-in |
|---|---|---|
| `okta.users` | An active account has no active MFA factor (security questions and email don't count), or hasn't signed in for `max_inactive_days` | **Variable** `OKTA_BASE_URL` (e.g. `https://acme.okta.com`), **secret** `OKTA_API_TOKEN`: a token created by a **Read-only Administrator** |
| `entra.users` | An enabled account isn't registered for MFA, or hasn't signed in for `max_inactive_days` | The Azure OIDC sign-in below (no secret), or `MS_TENANT_ID`, `MS_CLIENT_ID` and the secret `MS_CLIENT_SECRET` |
| `entra.mfa_enforced` | Security defaults are off **and** no enabled Conditional Access policy requires MFA for all users and all apps; or that policy leaves out more than `max_excluded` users (default 2, for break-glass accounts), or any group or role | Same |
| `google_workspace.users` | An active account isn't enrolled in 2-Step Verification (with `require_enforced: true`, also not *enforced*), or hasn't signed in for `max_inactive_days` | The GCP workload-identity sign-in below (no key) |

Shared settings: `require_mfa` (default true), `max_inactive_days` (default 90; `null` turns the check off; an account that never signed in counts from the day it was created) and `exclude`, a list of account ids left out on purpose, such as break-glass accounts. Excluded ids are listed in the snapshot, and any that no longer exist are flagged, so an auditor can see and question them. Suspended, archived, disabled and never-activated accounts are not checked. Entra guests are left out unless `include_guests: true`.

**Microsoft Entra ID.** Give the app the Azure sign-in already uses (variables `AZURE_CLIENT_ID`, `AZURE_TENANT_ID`) these Microsoft Graph **application** permissions, with admin consent: `User.Read.All`, `AuditLog.Read.All`, `UserAuthenticationMethod.Read.All` and `Policy.Read.All`. `AZURE_SUBSCRIPTION_ID` may be left empty when the client has no Azure subscription. Sign-in activity, the MFA registration report and Conditional Access need **Entra ID P1 or P2**. Without them the checks say what they couldn't read, rather than passing.

**Google Workspace.** In the Admin console, go to **Account → Admin roles**, create a role with only **Admin API privileges → Users → Read**, and assign it to the GCP service account by its email address. No domain-wide delegation and no key are needed. Enable the **Admin SDK API** in the workload-identity project.

**Okta.** Create a token while signed in as a user who holds only the **Read-only Administrator** role, and store it as the secret `OKTA_API_TOKEN`. The check reads one list of users, then each active user's factors, so a large tenant takes a few minutes; `max_users` (default 2000) caps it and marks the result truncated. A client repository created before engine 0.33.0 needs one line added to its `collect.yml` wrapper to pass this secret: `OKTA_API_TOKEN: ${{ secrets.OKTA_API_TOKEN }}`.

```yaml
- evidence: EV-150
  title: Every active account uses MFA and unused accounts are switched off
  collector: entra.users            # or okta.users, google_workspace.users
  type: config
  params:
    max_inactive_days: 90
    exclude: ["8f1c2d3e-0000-4000-8000-000000000001"]   # break-glass account, see the access standard
  supports: ["A.8.5:implemented", "A.5.18:implemented"]
- evidence: EV-151
  title: MFA is required for everyone by Conditional Access
  collector: entra.mfa_enforced
  type: config
  params: {max_excluded: 2}
  supports: ["A.8.5:implemented"]
```

Typical requirements: ISO/IEC 27001 A.5.17, A.5.18 and A.8.5; SOC 2 CC6.1 and CC6.2; HIPAA 164.312(d); FedRAMP 20x KSI-IAM-APM (MFA) and KSI-IAM-AAM (account management).

### Model registries

- **SageMaker Model Registry** (`aws.sagemaker_model_registry`) uses the AWS sign-in; the role needs `sagemaker:ListModelPackages` and `sagemaker:DescribeModelPackage`. For each model package group it checks the latest version is **Approved**, nothing has waited longer than `max_pending_days` for approval, and optionally that the approver differs from the creator (`require_independent_approval`, based on `CreatedBy` / `LastModifiedBy`, so sample the approvals in the audit as well; identities aren't stored in the snapshot, only whether they differ) and that a model card is attached (`require_model_card`).
- **MLflow** (`mlflow.models`, open source or Databricks): add the **variable** `MLFLOW_TRACKING_URI` (the server URL; for Databricks the workspace URL `https://….cloud.databricks.com`, not `databricks`) and either the **secret** `MLFLOW_TRACKING_TOKEN` or `MLFLOW_TRACKING_USERNAME` (variable) and `MLFLOW_TRACKING_PASSWORD` (secret). For each model it checks there is a description, the required model tags (e.g. `model_card`, `impact_assessment`), a production version (`production_alias`, e.g. `champion`, or a legacy `production_stage` such as `Production`; `champion` if neither is set), the required version tags on it (e.g. `validation_report`), and, with `approver_tag`, that the approver named in that tag isn't the version's creator.

```yaml
- evidence: EV-142
  title: Production models were validated and independently approved
  collector: aws.sagemaker_model_registry
  type: record
  params: {groups: [triage-chatbot, readmission-risk], max_pending_days: 14,
           require_independent_approval: true, require_model_card: true}
  supports: ["A.6.2.5:evidenced"]
```

Approved model versions become the audit population for release-approval testing.

## How collected evidence affects readiness

- Each check writes a snapshot to `engagement/evidence/collected/<ID>.json`. The snapshot holds metadata only (settings, counts, IDs) plus a SHA-256 hash. It also writes an index entry to `engagement/evidence/collected.yaml`, which is machine-owned. Humans keep editing `evidence/index.yaml`.
- Evidence from collectors expires after `valid_for_days` (default 30), so a control kept `verified` on collected evidence needs the daily refresh to keep passing.
- If a check **fails**, its evidence stops counting. Any leg marked `verified` only on that evidence fails CI (E015) until the problem is fixed. Failing checks also show as warnings (W108).
- The refresh PR lists **regressions** (passed before, fails now) and **passing evidence not yet cited**, with the requirements it could support. An analyst then cites it in the control files through a normal PR.

## Required check on automated PRs

GitHub doesn't start workflows for PRs or pushes made with the built-in token. So both automations start the `validate` check explicitly on their branch, which keeps your branch protection's required check satisfied. If you'd rather have it trigger natively, use a GitHub App token for the automation's pushes.

---

## Linking collected evidence to controls

Give each check a `supports` list of the control legs its evidence backs:

```yaml
  - evidence: EV-110
    collector: github.workflow_runs
    params: {repo: client-org/ml-release, workflow: release-gate.yml}
    supports: ["A.6.2.4:implemented", "A.6.2.4:evidenced"]
```

When the check passes, the refresh PR cites the evidence on those legs. It also moves `not_started` or `claimed` legs to `partial`, but only when the control has an owner. It never sets `verified`. Merging the refresh PR is the one click; confirming `verified` is still an analyst decision.

## Owners, assignments and reminders

`engagement/owners.yaml` maps the role names used in `owner:` fields to GitHub users:

```yaml
owners:
  - role: Head of Platform
    github: [alice, client-org/platform-team]
```

- **Issues:** gap Issues are assigned to the owner's users. Teams can't be assignees, and users without repo access are skipped with a note.
- **Reminders:** each day, an overdue gap gets one reminder comment mentioning its owners. There's one reminder per due date; moving the due date re-arms it.
- **Approvals:** `python -m grc codeowners` writes a managed block into `.github/CODEOWNERS`, so changes to a control file need its owner's approval.
- **Missing owners:** an owner name that isn't in `owners.yaml` triggers warning W111.

## Sandbox mode (no credentials)

```yaml
# engagement/engagement.yaml
sandbox:
  enabled: true
  dir: sandbox
```

| Service | Answered from |
|---|---|
| Drata | `sandbox/drata.yaml`: API path → response. Supports `pages:` for pagination and `by_param:` for filtered counts. |
| AWS | `sandbox/aws.yaml`: CloudTrail trails and status, S3 buckets, log groups |
| Azure / GCP | `sandbox/cli.yaml`: CLI command prefix → JSON output |
| Jira, Microsoft Graph (SharePoint, Entra ID), Google Drive and Workspace, Okta, MLflow | `sandbox/http.yaml`: URL path → response |
| AI drafting | `sandbox/ai_draft.json`: returned for any intake document. No document leaves GitHub. |

GitHub checks still run for real. Evidence, snapshots, PRs and reports produced in sandbox mode are all labelled `[SANDBOX]`. Turn the sandbox off once real credentials are in place.
