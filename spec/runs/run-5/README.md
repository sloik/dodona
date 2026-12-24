# Run 5: the main design case without a state view, 2026-11-17

Same checker and the same `EvidenceReuse.tla` and `MC.tla` as run 1; `design.cfg` (SHA-256 `5f767efdef33fd97ff843ae08cea81f6bce6d35150856d51faf0a9f76e4ce9b0`) at the main bounds with no state view. It could not complete before because one of the checker's working files exceeded the size allowed to a job; the project now has its own allowance.

| Case | Expected | Result | States generated / distinct |
|---|---|---|---|
| `design` | no violation of `TypeOK`, `Sound`, `Provenance`, `Consistent`, `NoPassOverFail` | no violation, search complete, depth 34 | 27,385,032 / 3,575,936 |

C1 to C3 now rest on runs 1 and 5. The state view and its module have been removed from the repository; run 2 is kept as a record.
