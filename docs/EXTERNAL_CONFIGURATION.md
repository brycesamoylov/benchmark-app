# Local configuration and runtime paths

On Fedora the documented defaults are:

```text
~/.config/benchmark/
  settings.env
  portfolio.csv
  organization.json
  goals/catalog.md
  goals/rules.json
  goals/evidence-links.json
~/.local/share/benchmark/
  data/benchmark.sqlite
  sources/
  reports/
  exports/
  backups/
~/.local/state/benchmark/logs/
~/.cache/benchmark/
  profiles/
  previews/
  temporary/
  build/
```

BENCHMARK_CONFIG_DIR, BENCHMARK_DATA_DIR, BENCHMARK_STATE_DIR and BENCHMARK_CACHE_DIR override
the four roots. XDG_CONFIG_HOME, XDG_DATA_HOME, XDG_STATE_HOME and XDG_CACHE_HOME supply their
standard parent defaults. Loaders do not create directories during import or search the checkout
for operational files. BENCHMARK_SETTINGS_FILE explicitly selects an alternative settings.env.
The config root/settings-file location is bootstrapped from the process environment.

Precedence is explicit function/CLI path, process environment, external settings.env, then XDG
local defaults. Relative paths in external settings resolve against the config directory; explicit
relative function/CLI arguments retain normal caller-directory meaning. Use absolute paths in
launch scripts. DASHBOARD_DATABASE_PATH, DASHBOARD_STATIC_PATH, DATABASE_URL, LOCAL_ADMIN_ENABLED,
APP_ENV and LOG_LEVEL remain supported. An old .env can be selected with BENCHMARK_SETTINGS_FILE;
it is no longer discovered implicitly from an arbitrary current directory.

Optional per-resource overrides: BENCHMARK_PORTFOLIO_PATH, BENCHMARK_ORGANIZATION_PATH,
BENCHMARK_GOAL_CATALOG_PATH, BENCHMARK_GOAL_RULES_PATH and BENCHMARK_EVIDENCE_LINKS_PATH.

organization.json contains a version, portfolio_title, exact evidence aliases, imported district display_names, paste-import school_aliases,
optional catalog_counts, legacy_nwea bindings/wording hash/window/population/subjects/components/note
and reviewed organizational policies. Evidence-link fingerprints and target/window/population
choices stay in goals/evidence-links.json. `config/schemas/` provides JSON schemas; the only
bundled examples are explicitly fictional under examples/synthetic.

Catalog Markdown and rules retain their existing formats and IDs. Catalog-count expectations are
optional external checks, not application constants. Initial imports persist goal metadata and its
first revision. Existing stored revisions remain authoritative for published wording/rules; merely
editing an external file does not override a published revision. Draft, preview, publish and rollback
continue to use the database unchanged. Evidence mappings and aliases load from external files.

Missing/invalid evidence configuration never supplies a fictional decision. Unmapped goals remain
Not Evaluated/need review, existing explicit stored rules continue to work, and unrelated assessment
pages remain available. Invalid optional organization configuration supplies no aliases or thresholds;
required loaders return a bounded configuration-unavailable error. Goals with no stored catalog
return a relevant 503; data coverage still reports the missing configuration safely.

New uploads are archived under BENCHMARK_DATA_DIR/sources by source family. Existing stored archive
paths are read unchanged. No database or archive is moved automatically. On a newly created reviewer
workspace only, verified bundled archives are rebased to that new workspace; existing reviewer
databases are never overwritten, reseeded, or path-repaired at startup.

These directories are implemented targets for the migration copy. The existing Fedora runtime under
processed_data/runtime remains separate, active, and unchanged; no external operational installation
has been performed by this migration.

Importer scratch files use the operating-system temporary directory or an explicitly exported TMPDIR.
Set TMPDIR to the external cache temporary directory when selecting that storage location. API logs
use stdout unless the launcher or operator selects a local log file. Path defaults do not create
log/report/export files by themselves.
