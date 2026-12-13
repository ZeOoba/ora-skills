# artifact-to-docx-report

Turns a published Claude artifact (a dashboard or review page with an embedded JSON dataset) into an ORA-styled Word report with charts, KPI tiles, callouts and an action plan. Companion to the `artifact-to-docx-report` skill, which carries the procedure and accuracy rules.

## Layout

| Path | Purpose |
|---|---|
| `lib/docx_helpers.js` | Reusable docx-js building blocks: `H1/H2/H3`, `lede`, `bullet`, `table` (navy header, zebra, dual widths, cantSplit), `tiles` (KPI row), `callout`, `img`, `cap`, ORA palette and `$k/$m/pc/sg/chg` formatters. Call `init(chartsDir)` first. |
| `lib/ora_chart_style.py` | matplotlib palette, rcParams, `$K` / `$M` axis formatters, `make_save(outDir)`. |
| `scripts/extract_artifact_data.py` | Pull `<script type="application/json" id="data">` out of the saved page, write `data.json`, print the schema. |
| `scripts/render_check.sh` | docx to PDF, page images, contact sheets, XSD validation. |
| `scripts/run_pipeline.sh` | Whole chain in one command. |
| `examples/property_financials/` | A property financials report on an invented portfolio: `charts.py` (10 charts plus `stats.json`, `dims.json`), `make.js` (about 16 pages) and `sample_data.json`. Every property, tenant and figure in it is fictional. |

## Run the example

```bash
# The sample data is already extracted, so run the two build steps directly, from this
# folder, writing to a scratch path (`docx` must resolve: set NODE_PATH if it is global):
OUT=$(mktemp -d); mkdir -p "$OUT/charts"
python3 examples/property_financials/charts.py examples/property_financials/sample_data.json "$OUT/charts"
node examples/property_financials/make.js examples/property_financials/sample_data.json "$OUT/charts" "$OUT/sample.docx"
```

Requirements: Python 3 with matplotlib and pillow, Node with `docx`, LibreOffice, poppler (`pdftoppm`). The render step expects the docx skill's validator at `/mnt/skills/public/docx/scripts/office/`.

## Make a new report from a different artifact

1. Save the full page locally (the plain read truncates at ~16K chars): `Artifact action:read url:<link> path:index.html`. Then `python3 -I scripts/extract_artifact_data.py index.html data.json` and read the printed schema.
2. Copy `examples/property_financials` to `examples/<name>`. Keep copies that hold real figures out of this public repo.
3. In `charts.py`, rewrite the chart blocks for the new data. Keep writing `stats.json` (numbers the document quotes) and `dims.json` (pixel sizes, so images keep their aspect ratio).
4. In `make.js`, rewrite the sections. Compute every figure in code from `data.json`; never retype numbers or reuse pre-rounded percentages.
5. `bash scripts/run_pipeline.sh index.html examples/<name> out.docx`, then Read the contact sheets and fix pagination.

## Data-specific code in the example

`charts.py` and `make.js` assume the property-review schema: `props`, `cube`, `sf`, `xt.debt`, `xt.tenants`, `insights`, `portfolio`. Only the example reads those keys; `lib/` and `scripts/` are schema-free.

## Known sharp edges

- Hard-coded in the example: 500 Elm common area of 300 SF (leasable SF net of common area) and an illustrative 7% cap rate tagged [FORECAST]. Change both if the data or house view changes.
- Fonts (EB Garamond, DM Sans) fall back when not installed; page count can shift a page in Word.
- Insurance statuses come from a tracker and may lag renewals; the report words them as verify, not as lapsed.
