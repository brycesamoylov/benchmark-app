# Entirely synthetic fixtures

Every identity, goal, threshold, value, alias and agreement in this directory is fictional.
These scenarios were authored independently for development, not obtained by renaming operational
schools or retaining their performance values. Names explicitly include Synthetic or Fictional.

The generator `python -m packages.development.synthetic --workspace /absolute/new/path` creates
public-source-style aggregate CSV/XLSX inputs and Schema 1.1 NWEA JSON outside the source tree.
No source data is downloaded. It does not inspect user configuration or an existing database.
The destination must be new; it cannot overwrite a previous workspace.

Four fictional organizations include single and multiple buildings, elementary and secondary
coverage, two assessment/index years, attendance and assessment rules, exact district evidence,
building comparisons, reviewed NWEA mappings, Met/Not Met/Not Evaluated outcomes, unavailable
metrics, aliases and suppressed results. Tests exercise the minimum-size boundary at 9/10/11;
suppressed exported results carry null values and counts, not an exact small sample size.
