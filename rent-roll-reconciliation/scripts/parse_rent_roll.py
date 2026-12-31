"""
Parse a rent-roll .xlsx export into a normalized JSON list of tenant records.

Usage:
    python parse_rent_roll.py <rent-roll.xlsx> <output.json> [--sheet NAME] [--header-row N]
                              [--map field="Column header"] ...

Columns are found by their header text, never by position. The header row is the first of the top
30 rows that names the property, square footage and monthly rent columns; --header-row fixes it.
Property managers name columns differently: if a column is not recognized, or two columns match one
field, the script stops, prints the headers it found, and writes nothing. Name the column with
--map, e.g. --map sf="Leased Area", or --map vacant= for a column the export does not have.
"""
import sys
import json
import argparse
import re
import openpyxl

# field -> header names, compared after normalize()
HEADERS = {
    "property": ("property", "property name", "building"),
    "contact": ("tenant contact name", "tenant", "tenant name", "contact", "contact name"),
    "unit": ("unit", "suite", "unit suite"),
    "company": ("company", "company name"),
    "sf": ("sq ft", "sqft", "sf", "square feet", "square footage", "rentable sf", "rsf"),
    "monthly_rent": ("monthly rent", "monthly base rent", "rent month"),
    "rent_psf": ("rent sf", "rent psf", "rent sq ft", "annual rent sf"),
    "lease_start": ("lease start", "start date", "lease from", "commencement date"),
    "lease_end": ("lease end", "end date", "lease to", "expiration date", "lease expiration"),
    "escalation_date": ("escalation date", "next escalation date"),
    "escalation_pct": ("escalation", "escalation pct", "escalation percent"),
    "status": ("status", "lease status"),
    "vacant": ("vacant",),
    "annual_rent": ("annual rent", "annualized rent", "annual base rent"),
}
# A sheet may lack these; the record then holds None and the run says so.
OPTIONAL = {"contact", "company", "rent_psf", "escalation_date", "escalation_pct", "status", "vacant",
            "annual_rent"}
DATES = ("lease_start", "lease_end", "escalation_date")
TOTALS = ("TOTALS", "TOTAL")
END = ("PORTFOLIO TOTALS", "PORTFOLIO TOTAL")  # other tables may follow; they are not tenants


class ColumnError(ValueError):
    """The columns could not be identified with certainty."""


def normalize(value):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).split())


def map_columns(header, overrides=None):
    """{field: column index} for one header row. Raises ColumnError on a missing or doubled column."""
    names = [normalize(h) for h in header]
    columns, problems = {}, []
    for field, accepted in HEADERS.items():
        given = (overrides or {}).get(field)
        if given == "":
            if field in OPTIONAL:
                continue
            problems.append(f"{field}: required, it cannot be left out")
            continue
        wanted = (normalize(given),) if given is not None else accepted
        hits = [i for i, n in enumerate(names) if n and n in wanted]
        if len(hits) == 1:
            columns[field] = hits[0]
        elif hits:
            problems.append(f"{field}: {len(hits)} columns match ({', '.join(str(header[i]) for i in hits)})")
        elif given is not None or field not in OPTIONAL:
            problems.append(f"{field}: no column found" + (f" named {given!r}" if given is not None else ""))
    if columns.get("contact") is None and columns.get("company") is None:
        problems.append("contact, company: neither was found, so no row would name a tenant")
    if problems:
        found = ", ".join(repr(str(h)) for h in header if h is not None) or "none"
        raise ColumnError("cannot map the columns:\n  " + "\n  ".join(problems) +
                          f"\nheaders in that row: {found}\nname a column with --map field=\"Header\"")
    return columns


def find_header(rows, overrides=None):
    """Index of the first row naming the property, square footage and monthly rent columns."""
    for i, row in enumerate(rows[:30]):
        names = {normalize(v) for v in row if v is not None}
        if all(names & ({normalize((overrides or {})[f])} if (overrides or {}).get(f) else set(HEADERS[f]))
               for f in ("property", "sf", "monthly_rent")):
            return i
    raise ColumnError("no header row found in the first 30 rows; pass --header-row N, and --map for any "
                      "column with an unusual name")


def _is_number(value):
    try:
        float(str(value).replace(",", ""))
    except ValueError:
        return False
    return True


def parse(path, sheet_name=None, header_row=None, overrides=None):
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet_name] if sheet_name else wb.active
    rows = [tuple(r) for r in ws.iter_rows(values_only=True)]
    at = header_row - 1 if header_row else find_header(rows, overrides)
    if not 0 <= at < len(rows):
        raise ColumnError(f"--header-row {header_row} is outside the sheet ({len(rows)} rows)")
    columns = map_columns(rows[at], overrides)
    absent = [f for f in HEADERS if f not in columns]
    if absent:
        print("Not in this sheet, left empty: " + ", ".join(absent), file=sys.stderr)

    records = []
    for number, row in enumerate(rows[at + 1:], at + 2):
        if all(v is None for v in row):
            continue
        rec = {f: row[columns[f]] if f in columns else None for f in HEADERS}
        label = str(rec["property"] or "").strip().upper()
        if label in END:
            break
        if label in TOTALS:
            continue
        if rec["sf"] is not None and not _is_number(rec["sf"]):
            raise ColumnError(f"row {number}: square footage is {rec['sf']!r}, not a number. The columns are "
                              "wrong, or a second table starts there; copy the tenant table to its own sheet")
        for f in DATES:
            rec[f] = str(rec[f])[:10] if rec[f] else None
        records.append(rec)
    return records


def _override(text):
    field, sep, header = text.partition("=")
    if not sep or field not in HEADERS:
        raise argparse.ArgumentTypeError(f"expected field=Header, with field one of: {', '.join(HEADERS)}")
    return field, header


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("input_xlsx")
    ap.add_argument("output_json")
    ap.add_argument("--sheet", default=None)
    ap.add_argument("--header-row", type=int, default=None)
    ap.add_argument("--map", type=_override, action="append", default=[], metavar="FIELD=HEADER")
    args = ap.parse_args()

    try:
        records = parse(args.input_xlsx, args.sheet, args.header_row, dict(args.map))
    except ColumnError as e:
        sys.exit(f"parse_rent_roll: {e}")
    with open(args.output_json, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=1)

    print(f"Parsed {len(records)} records -> {args.output_json}")
