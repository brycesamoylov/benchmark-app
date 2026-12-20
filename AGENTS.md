# AI access boundary — synthetic data only

AI development tools may inspect reusable application source and explicitly fictional fixtures only.
Never open, profile, query, sample, import, export, or summarize actual company/school data,
operational configuration, databases, reports, backups, or private logs. Do not connect AI tools
to the company Drive, private runtime APIs, staff browser sessions, or operational credentials.
Use fictional reproductions for testing and troubleshooting. If real data appears, stop before
reading its contents and ask the user to handle it in the private environment.
The profiling instructions below apply only to explicitly fictional development sources.
Filesystem/runtime access restrictions must enforce the operational boundary separately.
CS Partners branding is intentionally retained; real school/portfolio content is not bundled.

# Benchmark Data Handling

Large CSV/XLSX files in this repository are data sources, not model context.

## Required behavior

- Never print, open, or read an entire dataset into the conversation.
- Run `uv run python -m packages.importers.cli profile <path>` before inspecting a new source.
- Read the generated bounded JSON profile under the configured external cache `profiles/` directory, not the source file.
- Use only bounded aggregate queries when validating a full dataset.
- Never dump a dataframe, query result, CSV, or worksheet to the terminal.
- Limit displayed examples and validation errors.
- Treat student names, identifiers, birth dates, addresses, email addresses, and phone numbers as
  sensitive. Do not include them in profiles, samples, logs, tests, or committed files.
- Real source files and generated profiles/samples stay outside the source checkout under the
  configured external data/cache directories. Legacy ignored `raw_data/` and `processed_data/` remain local. Only sanitized synthetic fixtures belong in Git.
- Preserve raw source files unchanged. Corrections happen in normalization, never in raw data.

The operating principle is: Codex understands the schema; DuckDB/Python/PostgreSQL process the
rows.
