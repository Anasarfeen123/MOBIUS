# Guarded Owner-Only Supabase Precision Hash Repair Handoff (Future Phase)

> **Status:** Prepared during Phase 2 local verification. **NOT executed on live Supabase.**
> Live Supabase currently retains the original `4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56` fingerprint and `internal_demo_pins.json` pins.

## Root Cause Summary

`api/app/production_model.py` sets `SET extra_float_digits = 3` (matching PostgreSQL's full IEEE-754 roundtrip precision) before loading `mobius.exchange.amount` values. Six canonical product systems had previously been pinned under `extra_float_digits = 0` (`15` significant digits), causing at most `<= 5e-14` text serialization differences in `float8` exchange amounts with identical IEEE-754 binary representations.

## Before / After Pin Manifest (6 Affected Variants)

| Vehicle | `variant_id` | Old `model_content_sha256` (`efd=0`) | New `model_content_sha256` (`efd=3`) |
| --- | --- | --- | --- |
| Tata Ace EV | `4209fd9f-2a50-6749-6cec-822e43f3f54b` | `5cbaceb37b34f35be91fc1e6eaa599cfd91da8258a14610db2e4cef1e726c118` | `a8f52c3fbed6d3e7f58b000696c6acde0cf9694d4d93a320317f9284469af466` |
| TVS iQube ST | `f88836c3-d003-5d9d-aa74-6149eca7e1ae` | `160f9dc9cd775b299b8def03914830ea6483f21781ab48ab846cc73682622874` | `e1cd2ebf1f3eb2acb16ea075abc98a57d39a7495b6d54a487e78243c204843bf` |
| Bajaj Maxima C | `9d8b34cd-8625-7000-76b5-9052ee0e4fc9` | `e8ad51cfb739f8445accc644fb6f34ef9c00c50fa8396bc753394b8a8d4e247c` | `f6800b63eb9c1d087bcd9a869dbb1d7447b8091a68db9462e7aae46ac8b6e3e3` |
| Hero Xtreme 125R | `a50bc35d-e9d3-ac65-1ea7-3f7b7bbefe73` | `06436f2e53f5b4166046fbb3f613d636e176a370d6124381218be146927b5b77` | `046d64c148832ec02cdb294b218364d3237403a7feac9ab44ad487f705840948` |
| TVS Apache RTR 160 | `fdeddb8f-a3c6-0745-470e-2a5abba513ec` | `9d16f60488cd28234a04982193e67057093b4311d0d6be1b68492b344f99eb0a` | `13fe82e37b5f67bed39d7cf7f20439fcf7e109cf1b88a5ecc973a1481dfe4e40` |
| TVS Raider 125 | `b37cfcb8-cabe-0a20-d3d9-30ad9f426f4d` | `eb201cec5680806dbbe2b3cabd1ae8183eeaf5cb0e76944fa547504757b0cbb5` | `66bee6512ca1bd6292d69fa5baa81926f0cdc4df5f4dc72f16d902280d8fc7b9` |

## Expected Post-Repair Release Fingerprints

- With `SET extra_float_digits = 0` (Supabase pooler default):
  `d88bc18690cb92183bf30e8982992a524c43236e5d5da22fd5b9a01ab1d86df3`
- With `SET extra_float_digits = 1` (PG17 default):
  `04020a8669963c78606ca03d67f3cc6bfaff6d8fd0394c0675394ecf7ebbe6e5`

## Guarded Owner Execution Procedure (When Explicitly Authorized)

1. Run read-only preflight first:
   ```bash
   cd ~/MOBIUS/api
   uv run python ../scripts/verify_canonical_hashes.py \
     --release-key canon-2026-v1 \
     --dsn "$SUPABASE_OWNER_DSN" \
     --allow-authorized-target
   ```
   Confirm `matched: 94` and that `mismatched` contains ONLY the 6 `variant_id`s above.
2. Apply the guarded atomic update with `--expected-fingerprint`, `--expected-old-hashes-file`, and `--allow-authorized-target`:
   ```bash
   uv run python ../scripts/verify_canonical_hashes.py \
     --release-key canon-2026-v1 \
     --dsn "$SUPABASE_OWNER_DSN" \
     --write \
     --allow-authorized-target \
     --expected-db-name postgres \
     --expected-fingerprint 4edabd0f74ed92f11b9e3a57a8d2341e49eeb76cc1c5ed73f6099fc6a8c9be56 \
     --expected-old-hashes-file /path/to/expected_old_6.json
   ```
3. Only AFTER live Supabase is updated, promote `api/app/internal_demo_pins_local_efd3.json` -> `api/app/internal_demo_pins.json` in a dedicated PR.
