# Qualification of recovered Nexon draft facts

The 45 recovered facts were compared to the original manuals (petrol PDF pages
292–296, 317; EV PDF pages 295–298, 313) and the petrol brochure (PDF page
40). The source text supports the recorded quantities; the petrol range is
not a trim-specific mass. The EV powertrain and weight tables describe the
45 kWh model. Original brochure bytes match the registered hash; the two
manuals were accessible as indexed page text but raw bytes could not be
materialized during review. The executable requires matching local original
bytes before a row can be verified.

The script binds the reviewed private audit by SHA-256 and compares each
candidate row with the immutable private evidence, exact variant, source,
unit and locator. It leaves all rights flags and publication guards intact.
The manufacturer nominal quantities are not measured values. Only the EV
kerb weight may be populated when its variant source is the same pinned
manual. It never picks a midpoint from the petrol model-family range.

Preview:
```bash
uv run --project api python scripts/qualify_recovered_nexon.py --confirm-disposable-db
```

Add --source-root pointing to a directory (or PDF) containing the original
manuals if they are not under ~/mobius-private. The existing private
MOBIUS_PUBLIC_INTEGRATION.zip is also searched for pinned brochure bytes.
No archive extraction or file modifications are performed. With the reviewed
audit unchanged and the source checks accepted, add --apply
--accept-source-checks. Missing documents remain held and are counted.
Re-running is safe. No public redistribution clearance is implied.
