---
id: "0004"
title: The same project gives the same answers on every platform
owner: project owner
worker: the agents building dodona
parent: "0001"
touches:
  - conformance/vectors
  - protocol/
criteria: [{"id": "1", "words": "The canonical encoding and the path check exist as test vectors", "gate": "hard", "checked_by": "The counted check reads both committed vector catalogues. See intents/README.md.", "checks": ["conformance/project/vector-catalogues.test.js*", "out/platform-vectors/conformance/project/vector-catalogues.test.js*"], "scopes": {"dodona-vector-evidence": ["conformance/project/vector-catalogues.test.js*"], "dodona-trace-platform-vectors": ["out/platform-vectors/conformance/project/vector-catalogues.test.js*"], "dodona": ["out/platform-vectors/conformance/project/vector-catalogues.test.js*"]}}, {"id": "2", "words": "The vectors give identical results on macOS and Linux", "gate": "hard", "checked_by": "The counted check requires both kernels to match the committed vectors on Linux and macOS. See intents/README.md.", "checks": ["conformance/project/platform-vectors.test.js*", "out/platform-vectors/conformance/project/platform-vectors.test.js*"], "scopes": {"dodona-vector-evidence": ["conformance/project/platform-vectors.test.js*"], "dodona-trace-platform-vectors": ["out/platform-vectors/conformance/project/platform-vectors.test.js*"], "dodona": ["out/platform-vectors/conformance/project/platform-vectors.test.js*"]}}, {"id": "3", "words": "The vectors give identical results on Windows", "gate": "hard", "checked_by": "The counted check requires both kernels to match the committed vectors on Windows, from the Windows kernel job's receipts. See intents/README.md.", "checks": ["conformance/project/platform-vectors-windows.test.js*", "out/platform-vectors/conformance/project/platform-vectors-windows.test.js*"], "scopes": {"dodona-vector-evidence": ["conformance/project/platform-vectors-windows.test.js*"], "dodona-trace-platform-vectors": ["out/platform-vectors/conformance/project/platform-vectors-windows.test.js*"], "dodona": ["out/platform-vectors/conformance/project/platform-vectors-windows.test.js*"]}}]
---

# 0004. The same project gives the same answers on every platform

What is set up on one operating system gives the same results on another: macOS first, then Linux, then Windows.

## Criteria

<!-- criteria: written by tools/intents.py from the front matter; do not edit -->
| # | Criterion | Gate | Checked by | Observed after delivery |
|---|---|---|---|---|
| 1 | The canonical encoding and the path check exist as test vectors | hard | checks named `conformance/project/vector-catalogues.test.js*`, `out/platform-vectors/conformance/project/vector-catalogues.test.js*`; in project `dodona`: `out/platform-vectors/conformance/project/vector-catalogues.test.js*`; in project `dodona-trace-platform-vectors`: `out/platform-vectors/conformance/project/vector-catalogues.test.js*`; in project `dodona-vector-evidence`: `conformance/project/vector-catalogues.test.js*`. The counted check reads both committed vector catalogues. See intents/README.md. |  |
| 2 | The vectors give identical results on macOS and Linux | hard | checks named `conformance/project/platform-vectors.test.js*`, `out/platform-vectors/conformance/project/platform-vectors.test.js*`; in project `dodona`: `out/platform-vectors/conformance/project/platform-vectors.test.js*`; in project `dodona-trace-platform-vectors`: `out/platform-vectors/conformance/project/platform-vectors.test.js*`; in project `dodona-vector-evidence`: `conformance/project/platform-vectors.test.js*`. The counted check requires both kernels to match the committed vectors on Linux and macOS. See intents/README.md. |  |
| 3 | The vectors give identical results on Windows | hard | checks named `conformance/project/platform-vectors-windows.test.js*`, `out/platform-vectors/conformance/project/platform-vectors-windows.test.js*`; in project `dodona`: `out/platform-vectors/conformance/project/platform-vectors-windows.test.js*`; in project `dodona-trace-platform-vectors`: `out/platform-vectors/conformance/project/platform-vectors-windows.test.js*`; in project `dodona-vector-evidence`: `conformance/project/platform-vectors-windows.test.js*`. The counted check requires both kernels to match the committed vectors on Windows, from the Windows kernel job's receipts. See intents/README.md. |  |
<!-- end of criteria -->
