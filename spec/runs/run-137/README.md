# Run 137 — configured executor and reported identity

The bounded design, including the present-tool invariant, completed with 496 distinct states, 960 states generated and maximum depth 8. Eight planted configurations produced their expected invariant counterexamples. Eight reach controls completed with their expected witnesses. The matching retained-handle trace passed through a rejected report, then accepted a matching report on the same handle. The present and absent tool digest traces exercise distinct conditions. See the [cases](../../executor-boundary/expected.json) and [recorded outputs](executor-boundary/).

- `ExecutorBoundary.tla` SHA-256 `a0cba30bffcc99d59be373d29f0ed52724d3ac8029f8cebb2d18f7cd2774570a`.
- `ExecutorToolReach.tla` SHA-256 `0186d2157edca0a11c6a531b873925d4e582f33eb8c3a1fcb75ca40ba94dbf07`.

The local native fixture run on 6 December 2026 accepted both unchanged kernels. Each kernel's misrouting and fallback plants were rejected twice on their named run fixture, which recorded a batch on the alternate executor each time. This is a self check.
