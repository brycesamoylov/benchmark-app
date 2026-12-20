# Set up Benchmark from the shared folder

Open **Setup & Import** in Benchmark (`/setup/`).

1. Download the shared folder from Google Drive. Drive will prepare a ZIP; alternatively,
   zip the downloaded folder on your computer. Keep the six files and seven folders below together.
2. Upload that ZIP directly. **Do not unzip it first.** One enclosing folder is accepted.
3. Choose **Preview package**. Review the matched workbook folders, school count, saved goal
   revisions and NWEA aggregate counts. Resolve any validation errors before continuing.
4. Confirm that the package is an approved aggregate-only backup with no individual student
   records, then choose **Install & open portfolio**. Open the overview or authorizer goals.

Required structure (the top-level folder name is your choice):

```text
Benchmark setup/
  2026_MICIP_Charter_Goal_Context.md
  2026_goal_evaluations.json
  authorizer_evidence_links.json
  demo_portfolio.local.csv
  organization.json
  benchmark.sqlite
  01-core-k12/
    original workbook.xlsx
  02-school-index/
    original workbook.xlsx
  03-assessment-trends-mstep/
    original workbook.xlsx
  04-assessment-trends/
    original workbook.xlsx
  05-assessment-trends/
    original workbook.xlsx
  06-assessment-trends/
    original workbook.xlsx
  07-mi-school-data/
    original workbook.xlsx
```

Workbook filenames can differ; keep each file inside the correct numbered folder. Each folder
must have at least one `.xlsx` or `.csv`; multiple files per folder are supported. The workbook
bytes must match the saved database's source checksums. Do not re-save spreadsheets before
packaging them. Include a **consistent SQLite backup**, not a changing live database file or
an incomplete copy without its uncheckpointed transactions. ZIPs with WAL/journal sidecars are
rejected: make a proper backup first.

## What setup preserves

Setup restores the database's saved results, manual edits, aliases and goal revisions. NWEA
calculator aggregates already in that database are preserved even if the original calculator JSON
is unavailable. Configuration files are mapped to the external configuration names automatically.
Each source archive path is reconnected using its SHA-256 checksum. The same workbook can satisfy
multiple historical references without losing their separate import records.

Workbooks are preserved as sources; they are **not reimported or recalculated** during restoration.
Setup never rebuilds or migrates an existing database. It rejects incompatible schemas. Stored
published goal revisions remain authoritative; external catalog files do not overwrite them.

After setup, use the linked import screens for later updates: MI School Data under Data Status,
School Index, Assessment Trends, and NWEA Results for new aggregate calculator JSON. Legacy NWEA
paste imports remain separate. Setup is one-time per installation root; it refuses to overwrite an
already restored installation. Creating a separate installation or recovering a damaged selection
is an administrator task.

## Fictional development and private hosting

The default is **fictional-only**. Use **Download fictional example ZIP** to exercise the wizard.
It is generated independently from bundled synthetic fixtures, contains a synthetic marker and
does not read your current database/configuration. Real ZIPs without that marker are rejected in
development before their member contents are extracted. Fictional identity checks supplement the
marker; neither proves provenance or privacy compliance. Operators remain responsible for approved
aggregate sources and the confirmation step.

Only a private hosted runtime, outside AI-accessible development environments, should enable
operational uploads. Its administrator must explicitly set all of:

```text
APP_ENV=production
LOCAL_ADMIN_ENABLED=true
SETUP_ALLOW_OPERATIONAL=true
```

Keep `SETUP_ALLOW_OPERATIONAL` false for AI-assisted development. No AI services are called by
setup or any import. Configure staff access controls before hosting; `LOCAL_ADMIN_ENABLED` is a
feature switch, not authentication. This change does not implement or deploy multi-user access.

An administrator can set `BENCHMARK_SHARED_DRIVE_URL` in private external settings to show an
**Open shared Drive folder** button. Only HTTPS links on drive.google.com or docs.google.com are
accepted. No actual company URL is stored in source, examples or tests. Users still download and
upload files themselves; Benchmark does not connect to Drive or request Google credentials.

## Storage and activation

The setup root is `setup/` beside the originally selected dashboard database. The ZIP is spooled
there temporarily and removed after preview/install. Previews are temporary and do not create a
selected installation. Every installation is written to a **new** `setup/workspaces/<id>/` with
its own config, database, archives and receipt. The old workspace remains untouched. Failed
installation staging is removed without changing the active selection.

Only after validation/copying succeeds is `setup/active.json` atomically committed. Requests then
use that workspace immediately, and the selection survives application restarts. Configuration
uses request-local context, not mutable process environment. Separate workers read the same atomic
selection on shared persistent storage. SQLite remains a local/shared-filesystem deployment
consideration; this is not a design for multiple independent hosts or network filesystems.

Mount persistent runtime data outside the Docker image when hosting. Back up the selected
workspace, source archives, config and selection together. Preview errors are bounded and do not
include uploaded field values or arbitrary filenames. Application code does not log payloads.

Safety checks cover ZIP traversal/links/duplicates, expansion and upload limits, configuration
formats, portfolio/catalog references, workbook identifier headers, database integrity/foreign
keys, matching schema, executable database objects, NWEA aggregate schema/suppression and source
checksums. These checks cannot prove that arbitrary free text contains no personal information.

Limits: 512 MB compressed upload, 1 GB expanded package, 128 ZIP entries, 64 MB per workbook,
4 MB per configuration file. Invalid or changed packages require a fresh preview. A stale
`.installing` directory after a process crash requires administrator review before removal;
the application does not force-unlock an installation.
