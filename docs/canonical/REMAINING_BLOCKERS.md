# Remaining Blockers

1. **Live Supabase deployment (Owner: ChatGPT + Udarsh authorization):** Migration `0035_canonical_release_architecture.sql` and candidate canonical release registration/activation have not been executed against live Supabase (prohibited during Phases 1–3).
2. **GitHub Actions billing/spending limit (Owner: Anas / repo admin):** GitHub Actions jobs on `Anasarfeen123/MOBIUS` are currently blocked at runner start until billing/spending limit is resolved.
3. **Live openLCA IPC parity (if external IPC server is not running during isolated test runs):** NumPy/graph/SQL checks pass independently; full openLCA 2.7.1 IPC parity requires an active local openLCA IPC server on `http://localhost:8081`.
4. **Scientific evidence gaps (existing):** Strict `PUBLICATION` mode still blocks draft research datasets with `PARTIAL` cutoffs, `model_family_range` kerb mass (`1229 kg`), `MIXED_GWP_CHARACTERISATION`, and non-redistributable licences (`HACKATHON` mode discloses these as `WARNING`s without blocking screening calculations).
