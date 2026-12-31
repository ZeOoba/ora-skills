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

Totals rows are skipped, and a portfolio or grand total ends the table. Amounts and dates typed as
text are converted. Anything that cannot be read with certainty stops the run: an amount or date that
is not one, a formula with no saved value, a tenant row with no property, or a second header row.
"""
import sys
import json
import argparse
import datetime
import math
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
    "escalation_pct": ("escalation", "escalation pct"),
    "status": ("status", "lease status"),
    "vacant": ("vacant",),
    "annual_rent": ("annual rent", "annualized rent", "annual base rent"),
}
# A sheet may lack these; the record then holds None and the run says so.
OPTIONAL = {"contact", "company", "rent_psf", "escalation_date", "escalation_pct", "status", "vacant",
            "annual_rent"}
DATES = ("lease_start", "lease_end", "escalation_date")
MONEY = ("monthly_rent", "rent_psf", "annual_rent")
NUMBERS = ("sf",) + MONEY
LABELS = ("property", "contact", "unit", "company")
DATE_FORMATS = ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y", "%m/%d/%y", "%m-%d-%Y", "%B %d %Y", "%b %d %Y")
# typed where a value belongs, meaning there is none
EMPTY = {"", "n a", "na", "none", "tbd", "mtm", "m t m", "month to month", "vacant"}
END = re.compile(r"(portfolio|grand) totals?")  # other tables may follow; they are not tenants
TOTAL = re.compile(r"(sub ?)?totals?")


class ColumnError(ValueError):
    """The columns could not be identified with certainty."""


def normalize(value):
    """Lower-case words. % and $ stay as words: a percent column is not a dollar or area column."""
    text = str(value if value is not None else "").lower().replace("%", " pct ").replace("$", " usd ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", re.sub(r"\bpercent\b", "pct", text)).split())


def header_name(value, field):
    """A $ in a rent header says nothing new; in any other header it does."""
    name = normalize(value)
    return " ".join(w for w in name.split() if w != "usd") if field in MONEY else name


def map_columns(header, overrides=None):
    """{field: column index} for one header row. Raises ColumnError on a missing or doubled column."""
    columns, problems = {}, []
    for field, accepted in HEADERS.items():
        given = (overrides or {}).get(field)
        if given == "":
            if field in OPTIONAL:
                continue
            problems.append(f"{field}: required, it cannot be left out")
            continue
        names = [header_name(h, field) for h in header]
        wanted = (header_name(given, field),) if given is not None else accepted
        hits = [i for i, n in enumerate(names) if n and n in wanted]
        if len(hits) == 1:
            columns[field] = hits[0]
        elif hits:
            problems.append(f"{field}: {len(hits)} columns match ({', '.join(str(header[i]) for i in hits)})")
        elif given is not None or field not in OPTIONAL:
            problems.append(f"{field}: no column found" + (f" named {given!r}" if given is not None else ""))
    if columns.get("contact") is None and columns.get("company") is None:
        problems.append("contact, company: neither was found, so no row would name a tenant")
    for i in sorted(set(columns.values())):
        sharing = [f for f, at in columns.items() if at == i]
        if len(sharing) > 1:
            problems.append(f"{', '.join(sharing)}: all point at the same column ({header[i]})")
    if problems:
        found = ", ".join(repr(str(h)) for h in header if h is not None) or "none"
        raise ColumnError("cannot map the columns:\n  " + "\n  ".join(problems) +
                          f"\nheaders in that row: {found}\nname a column with --map field=\"Header\"")
    return columns


def find_header(rows, overrides=None):
    """Index of the first row naming the property, square footage and monthly rent columns."""
    for i, row in enumerate(rows[:30]):
        if all({header_name(v, f) for v in row if v is not None}
               & ({header_name(overrides[f], f)} if (overrides or {}).get(f) else set(HEADERS[f]))
               for f in ("property", "sf", "monthly_rent")):
            return i
    raise ColumnError("no header row found in the first 30 rows; pass --header-row N, and --map for any "
                      "column with an unusual name")


def _number(value):
    """A finite number from a number or text such as "$2,500"; ValueError if it is not one."""
    if isinstance(value, bool):
        raise ValueError(value)
    if isinstance(value, str):
        text = value.strip().replace("$", "").replace(",", "")
        if re.fullmatch(r"\(.*\)", text):
            text = "-" + text[1:-1]
        value = float(text)
        value = int(value) if value.is_integer() else value
    if not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(value)
    return value


def _date(value):
    if isinstance(value, (datetime.datetime, datetime.date)):
        return value.strftime("%Y-%m-%d")
    if isinstance(value, str):
        text = " ".join(value.replace(",", " ").split())
        for form in DATE_FORMATS:
            try:
                return datetime.datetime.strptime(text, form).strftime("%Y-%m-%d")
            except ValueError:
                pass
    raise ValueError(value)


def _convert(field, value, number):
    if value is None or (isinstance(value, str) and normalize(value) in EMPTY):
        return None
    try:
        if field in DATES:
            return _date(value)
        if field in NUMBERS:
            return _number(value)
        if field == "escalation_pct" and isinstance(value, str) and value.strip().endswith("%"):
            return round(_number(value.strip()[:-1]) / 100, 10)
    except (ValueError, OverflowError):
        kind = "a date" if field in DATES else "a number"
        raise ColumnError(f"row {number}: {field} is {value!r}, not {kind}. Correct the cell; if the columns "
                          "are wrong use --map; if a second table starts there, copy the tenant table to its "
                          "own sheet") from None
    return value


def _total_kind(rec):
    """"end" for a portfolio or grand total, "total" for any other totals row, None for a tenant."""
    labels = {f: normalize(rec[f]) for f in LABELS}
    if any(END.fullmatch(t) for t in labels.values()):
        return "end"
    if any(TOTAL.fullmatch(t) for t in labels.values()):
        return "total"
    # "1 Sample Way Total" is a totals row; a tenant may be called "Total Something", a property is not
    if re.search(r"^(sub ?)?totals?\b|\btotals?$", labels["property"]):
        return "total"
    return None


def _fill_merged(ws, rows, column):
    """Give every row of a vertically merged cell in this column the value of its first row."""
    for area in ws.merged_cells.ranges:
        if area.min_col <= column + 1 <= area.max_col and area.max_row > area.min_row:
            value = ws.cell(area.min_row, area.min_col).value
            for r in range(area.min_row - 1, min(area.max_row, len(rows))):
                rows[r] = rows[r][:column] + (value,) + rows[r][column + 1:]


def parse(path, sheet_name=None, header_row=None, overrides=None):
    # resource-ok: a rent roll is a small sheet, and merged cells are only readable in this mode
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb[sheet_name] if sheet_name else wb.active
    # resource-ok: same small file, read again to tell an empty cell from an uncalculated formula
    formulas = openpyxl.load_workbook(path, data_only=False)[ws.title]
    others = [n for n in wb.sheetnames if n != ws.title]
    if others and not sheet_name:
        print(f"Read sheet {ws.title!r} only. Not read: {', '.join(others)}", file=sys.stderr)
    rows = [tuple(r) for r in ws.iter_rows(min_row=1, min_col=1, values_only=True)]
    at = header_row - 1 if header_row else find_header(rows, overrides)
    if not 0 <= at < len(rows):
        raise ColumnError(f"--header-row {header_row} is outside the sheet ({len(rows)} rows)")
    columns = map_columns(rows[at], overrides)
    absent = [f for f in HEADERS if f not in columns]
    if absent:
        print("Not in this sheet, left empty: " + ", ".join(absent), file=sys.stderr)
    _fill_merged(ws, rows, columns["property"])

    records, notes = [], []
    for number, row in enumerate(rows[at + 1:], at + 2):
        rec = {f: row[columns[f]] if f in columns else None for f in HEADERS}
        for f, c in columns.items():
            source = formulas.cell(number, c + 1).value
            if rec[f] is None and (isinstance(source, str) and source.startswith("=")
                                   or type(source).__name__ in ("ArrayFormula", "DataTableFormula")):
                raise ColumnError(f"row {number}: {f} is a formula with no saved value. Open the file in Excel, "
                                  "save it, and run again")
        if all(v is None or str(v).strip() == "" for f, v in rec.items() if f != "property"):
            if any(v is not None for v in row) and _total_kind(rec) is None:
                notes.append(number)
            continue
        kind = _total_kind(rec)
        if kind == "end":
            break
        if kind == "total":
            continue
        known = [f for f, v in rec.items() if isinstance(v, str) and header_name(v, f) in HEADERS[f]
                 and f != "vacant"]
        if len(known) >= 3:
            raise ColumnError(f"row {number} is another header row, so a second table starts there; copy the "
                              "tenant table to its own sheet")
        for f in HEADERS:
            rec[f] = _convert(f, rec[f], number)
        if rec["property"] is None:
            raise ColumnError(f"row {number}: no property, though the row holds data. Fill the cell in")
        records.append(rec)
    if notes:
        print("Rows with text but no tenant data, skipped: " + ", ".join(map(str, notes)), file=sys.stderr)
    if not records:
        raise ColumnError("no tenant rows were found between the header and the portfolio total")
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
    fields = [f for f, _ in args.map]
    if len(fields) != len(set(fields)):
        ap.error("--map names the same field twice")

    try:
        records = parse(args.input_xlsx, args.sheet, args.header_row, dict(args.map))
    except ColumnError as e:
        sys.exit(f"parse_rent_roll: {e}")
    with open(args.output_json, "w", encoding="utf-8") as f:
        json.dump(records, f, indent=1)

    print(f"Parsed {len(records)} records -> {args.output_json}")
