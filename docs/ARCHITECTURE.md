# Architecture after repository separation

The application structure is retained:

- apps/api: FastAPI routes for the dashboard, goal revisions, both NWEA systems, School Index,
  MI School Data, Assessment Trends, review coverage, reports and exports.
- apps/dashboard: Next.js/React components, filters, Chart.js views and static export. FastAPI
  serves that export and same-origin API paths.
- database/models and alembic: unchanged normalized aggregate/reference/import/revision schema
  and existing migration history. No automatic migration is added to startup.
- packages/importers: bounded profiling, CSV/XLSX normalization, reference linking, aggregate
  paste parsing and snapshot construction. Reviewed aggregate sources enter at runtime.
- packages/nwea and packages/nwea_results: distinct legacy school-summary analytics and strict
  Schema 1.1 calculator-import results. They remain separate.
- packages/goals: catalog/rule parsing, explicit evidence selection, reviewed evaluator and
  persisted revision lookup. Organization-specific values are external.
- packages/assessment_trends, school_index, mi_school_data: independent aggregate import and
  reporting services with runtime archiving.
- packages/reports and reviewer: CSV/PDF/worksheet exports and local desktop packaging/workspace
  support. Existing reviewer databases are preserved across launches.
- packages/configuration: external local paths, bounded configuration loaders and explicit
  new-database initialization. It contains no school identities or operational defaults.
- packages/development and examples/synthetic: opt-in fictional demonstration generation.
- scripts and publication: reusable packaging tools and exact source publication allowlists.

```text
Reviewed public CSV/XLSX -> header/format validation -> normalization/matching
                       -> external SQLite + external archived source
Local calculator aggregate JSON -> Schema 1.1/privacy validation -> SQLite aggregate results
External portfolio/catalog/rules -> imported membership + first goal revision
External evidence/aliases/policy -> exact evidence selection + unchanged calculation engines
SQLite + current goal revisions -> FastAPI -> Next.js filters/charts/tables
                               -> CSV / PDF / HTML worksheet / coverage report
```

The separate student-level calculator and encrypted records vault are outside this application.
Configuration is never substituted with synthetic examples implicitly. Generic source may be
published separately from each operator's school-specific data and evaluation configuration.
