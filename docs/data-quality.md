# Data quality and provenance fields

The eight labels describe different things, so they are **not one ranking**. Each value carries **six independent fields**; the labels are how a combination is shown to users. A value can be peer-reviewed, adapted and verified at once. Filters and the dashboard's proxy and estimate shares are computed from the fields, never from a single label.

## Six fields (stored)

| Field | Column | Values |
|---|---|---|
| Source type | `source_type` | `government`, `peer_reviewed`, `industry`, `manufacturer`, `team` |
| Verification | `verification` | `verified` (read from the primary source by a curator; team decision 4 Dec 2026, migration 0004), `unverified` |
| Origin | `origin` + `origin_geography`, `origin_year` | `india`, `foreign_or_generic` |
| Transformation | `transformation` + `transformation_note` | `none`, `derived` (formula stored), `adapted` (documented adjustment) |
| Estimation basis | `estimation_basis` + `estimation_method` | `measured`, `estimated` (stated method) |
| Publication status | `publication_status` | `draft`, `reviewed`, `published`, `placeholder` (never published) |

## Eight labels (shown)

| Label | Meaning | Derived from |
|---|---|---|
| VERIFIED | Read from the primary source by a curator | `verification = verified` |
| PEER_REVIEWED | Paper with stated unit and boundary | `source_type = peer_reviewed` |
| INDUSTRY | Industry or analyst report; range kept | `source_type = industry` |
| DERIVED | Computed from sourced inputs; formula stored | `transformation = derived` |
| ADAPTED | Foreign/generic origin with a documented adjustment | `origin = foreign_or_generic` and `transformation = adapted` |
| PROXY | Foreign/generic origin, no transformation | `origin = foreign_or_generic` and `transformation = none` |
| ESTIMATED | Team estimate from a stated method | `estimation_basis = estimated` |
| PLACEHOLDER | Never allowed in a published version | `publication_status = placeholder` |

## Quality shares on a result

- Within each field, values partition the result, so that field's shares sum to 100% (V11).
- PROXY, ADAPTED and ESTIMATED shares cut across fields and may overlap; they are reported separately.
- Credits reported separately are excluded from the base for these shares.

## Colour

Colour is never the only carrier of meaning. Every badge also carries its word.
