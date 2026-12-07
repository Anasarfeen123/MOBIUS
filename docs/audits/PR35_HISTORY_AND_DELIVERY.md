# PR #35 history and clean-delivery audit

Checked locally on 6 December 2026. PR #35 targets `Anasarfeen123/MOBIUS:main`
from `udarshcodes/MOBIUS:track3`; its reviewed head was `6c445a4`. The latest
fetched upstream `main` is `330a30c`, newer than PR #35's `64ec1ba` base.
No remote branch or pull request was changed by this audit.

## Historical exposure

The existing `track3` ancestry includes `cb74acd`, which introduced 409 staged
scientific YAML records, and `99c94dd`, which introduced 100 vehicle variant
YAML records and duplicated catalogues with numerical specifications.
`9285997` added supporting numerical review material. Some introduced values
were subsequently classified as 114 source-rights holds, 47 USLCI method
holds, or 436 OEM specification holds. The corrective commits remove those
held values from the proposed final tree and keep private originals under the
ignored `data/private/` directory. `git ls-files data/private` returns no
tracked paths. The old commits remain reachable from PR #35's branch and may
be viewed independently of the current file diff. Do not paste their held
numbers into a new review document.

Squash-merging would put the final squashed tree on upstream `main`, but it
does not erase old commits from the fork, PR discussion, caches, or copies
already fetched by others. A clean branch based on latest upstream can avoid
*new* exposure in a replacement contribution; removing existing exposure is
a separate repository-owner remediation decision. No force-push or history
rewrite is proposed here.

## Final-tree scope and upstream compatibility

The current public staging validator reports 204 physical candidates, 44
economic screening records, 114 rights-held metadata rows, 47 USLCI-held
metadata rows, and 100 metadata-only vehicles. It contains no public OEM
numerical specifications. The 196 admitted scientific candidates are an
unverified draft, not published factors. The final patch must be inspected
for secrets, source documents, held values, and generated duplicates before
any new branch is proposed.

A read-only `git merge-tree --write-tree HEAD shared/main` check against
upstream `330a30c` reported a content conflict in
`web/src/data/seedRecords.generated.json`. Upstream Track 1 source changes
auto-merged. A clean contribution must regenerate and review the web seed
from current upstream data, preserving teammates' newer Track 1 and Track 2
work. Neither branch was merged during this audit.

## Proposed clean-branch procedure after authorization

1. Fetch the then-current upstream main and record its exact SHA.
2. Create a separate branch at that SHA. Keep the existing `track3` and PR #35
   intact.
3. Build a patch from the **final Track 1/3 tree** relative to the old common
   ancestor, with an explicit path allowlist for API, migration, staging,
   scripts, tests, and Track 1/3 documentation. Do not cherry-pick `cb74acd`,
   `99c94dd`, `9285997`, or their corrective descendants.
4. Apply the patch with three-way conflict review. Reconcile `data/records`
   source registry with current upstream. Regenerate the web seed from the
   combined sources and review its disclosure behavior. Exclude unrelated
   Track 2/4/5 changes and duplicate generated catalogues.
5. Audit every staged file and the one or more proposed new commits for held
   numbers, documents, credentials, and scientific status claims. Re-run fresh
   and upgrade migrations, tests, licence disclosure checks, and publication
   blockers before asking the repository owners to review a replacement PR.

The current PR cannot be made history-clean merely by adding another
corrective commit. This document is a delivery plan, not approval to create
a branch, close PR #35, push, or rewrite history.
