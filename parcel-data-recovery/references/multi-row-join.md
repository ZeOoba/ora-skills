# Multi-row join resolution (Iron rule 9, v1.14)

Origin: off-market master refresh Phases 1-9 (2026-07-11/12), patch `2026-07-12_PATCH_parcel-data-recovery_DedupHelper-FlagTaxonomy_v01.md`, merged in v1.14.

## The problem

Three unrelated sources returned more than one row per join key on first contact:

- Polk Co IA: the Owners_Mail table returns separate Deed and Mail-To `OwnerType` rows.
- Henrico VA: the CAMA table returns a primary "Warehouse" record and a small secondary "Communications" (antenna easement) record.
- Chesterfield VA: three similar multi-row keys.

A last-row-wins join (`live[key] = feature`) picked the wrong record every time:

- Polk: a false 20.5% delta rate (163 of 795). After the fix it fell to 100.
- Henrico: six false value collapses of 85-95%. After the fix, one genuine delta remained.

Assume multi-row keys on the first run of every new county endpoint, not as a fix after a delta rate looks wrong.

## Resolution order

1. **Role field first.** When the layer has an explicit type, role or status field (`OwnerType == 'DEED'`, `IsCurrent`, `Primary`, the most recent `DeedDate`), keep the row it selects.
2. **Owner or deed tables with no role field: quarantine.** Tag the parcel `NO-OWNER(ambiguous)` and resolve it by hand (Iron rule 9). Never pick an owner by value or by row order.
3. **Value or CAMA tables with no role field: largest summed value.** Keep the row with the largest total over the value fields (land + improvements, or total assessment). The small secondary records are easements, antennas and outbuildings, so the dominant record is the parcel's real assessment.
4. **Nothing to rank on: quarantine** (`NO-SF(recover)` or `NO-OWNER(ambiguous)`). Never fall back to the first row.

Log the count of keys that needed disambiguation for each county. A nonzero count is a finding.

## Reference implementation

This generalizes `fetch_county()` from `outputs/2026-07-12_refresh_richmond_phase8.py` and assumes that run's `query()` helper.

```python
def resolve_multi_row_join(base, join_field, out_fields, keys, *, table_kind,
                           value_fields=None, role_field=None, role_value=None,
                           batch=25, ctx=None):
    """One record per join key from an ArcGIS layer that can return several rows per key.

    table_kind: "owner" (owner, deed or mail-to) or "value" (CAMA or assessment).
    Returns (resolved, quarantined, multi_row_count):
      resolved:    {key: attributes dict}
      quarantined: {key: reason tag}. Never guess these.
    """
    import time
    rows = {}
    for i in range(0, len(keys), batch):
        chunk = keys[i:i + batch]
        where = f"{join_field} IN (" + ",".join(f"'{k}'" for k in chunk) + ")"  # IN, not = (Iron rule 8)
        for f in query(base, where, out_fields, ctx=ctx):
            rows.setdefault(f[join_field], []).append(f)
        time.sleep(0.2)

    resolved, quarantined, multi = {}, {}, 0
    for k, fl in rows.items():
        if len(fl) == 1:
            resolved[k] = fl[0]
            continue
        multi += 1
        if role_field and role_value is not None:
            pick = [f for f in fl if f.get(role_field) == role_value]
            if len(pick) == 1:
                resolved[k] = pick[0]
                continue
        if table_kind == "value" and value_fields:
            resolved[k] = max(fl, key=lambda f: sum((f.get(v) or 0) for v in value_fields))
            continue
        quarantined[k] = "NO-OWNER(ambiguous)" if table_kind == "owner" else "NO-SF(recover)"
    return resolved, quarantined, multi
```

Two changes from the 2026-07-12 draft:

- The draft fell back to the largest value for every table and, failing that, to the first row. Both contradicted Iron rule 9 (v1.2) for owner tables. Owner tables now quarantine, and no table takes the first row.
- The `WHERE` clause uses `IN (...)` rather than `=` joined with `OR`, per Iron rule 8.
