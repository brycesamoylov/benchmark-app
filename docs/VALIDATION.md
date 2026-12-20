# Validation and behavior preservation

Run `python -m pytest` in an isolated environment. Set DASHBOARD_DATABASE_PATH to a disposable
path before importing the API; startup can ensure schemas on the selected database. Use
PYTHONDONTWRITEBYTECODE=1, an external TMPDIR and COVERAGE_FILE if preserving an existing checkout.
The test configuration explicitly selects fictional files and per-test data/state/cache directories.
Run `pnpm test` and `pnpm build` in apps/dashboard with Linux dependencies and telemetry disabled.

Preserved calculations include assessment proficiency and source suppression, portfolio school
means versus official district values, trend percentage-point differences, matched-period means,
legacy NWEA medians/changes, imported signed achievement/growth margins, exact cohort/window/subject
selection, all/any goal rules, exact numerator/denominator comparisons, and goal revision behavior.
The Schema 1.1 NWEA validator and reviewed NWEA evaluator remain unchanged.

New tests cover external configuration precedence and different launch directories, absence/invalid
configuration, original-file overwrite refusal, fresh initialization, stored revision IDs, synthetic
isolation, aggregate identifier rejection, and group-size boundaries 9/10/11. Suppressed results
are checked across available API paths; the existing CSV/PDF/source suppression tests remain.

Before operational adoption, compare old and new applications against independent copies of the
same database and explicitly supplied copies of the same configuration. Record only equality
checks/digests, never operational response bodies. Do not restart or modify the working runtime
for this check. Build and launch the Docker demo on the target platform as a separate check.

Automated schema and publication scans supplement source review. They cannot prove that arbitrary
free text or numeric columns contain no identifying information, establish source provenance, or
establish FERPA compliance. Inputs must still be approved aggregate sources.
