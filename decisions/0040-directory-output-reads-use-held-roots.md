---
id: "0040"
title: Directory output reads use held roots
status: proposed
date: 2026-11-30
governs:
  - ARCHITECTURE.md
  - protocol/
supersedes: []
---

# 0040. Directory output reads use held roots

## Context

A report of a directory output names a retained path and lists its entries. The kernel checks that listing against the retained bytes before asking the provider to interpret it. The site executor also reads and retains the directory a run produces. A pathname check followed by a separate open does not establish the no-follow rule in [0016](0016-provider-isolation-is-stated-not-assumed.md). Hosts run on more than one operating system, and some runtimes do not expose handle-relative directory operations.

## Decision

The site supplies the filesystem implementation for directory outputs. Both native kernels and the reference host use a backend with the same contract. The kernel names no tool and keeps the seed's standard-library binding in [0025](0025-the-first-seed-kernel.md).

The executor binds the working and retention roots before it starts a tool that can write under the working root. The host binds its retained-output root before it starts the provider or executor. A bound root is an already-open directory, supplied by the site from a trusted location. For each read, the backend opens one component relative to the held parent, with link following disabled. Directory enumeration and file content reads use the resulting handles. Links and other filesystem indirections, including Windows reparse points, and unsupported entry types cause an error. For an optional directory, absence is allowed. A link or unreadable entry is an error even at an optional path.

The executor retains only bytes read through that boundary. It stages the result in fresh held storage and publishes a complete report only after the copy and enumeration finish. The host independently measures retained bytes through its held root and checks the declared directory, path ordering and uniqueness, entry kinds, content identities and tree identity before forwarding the result. Limits apply to enumeration, content reads and the complete provider frame. The report's directory entry shape and content identity remain the same.

A site without a working backend cannot deliver declared directory outputs. It produces an error before the provider receives a run result for that output. Checks using only ordinary files keep their existing interface. The attained process isolation remains recorded as in [0016](0016-provider-isolation-is-stated-not-assumed.md).

## Consequences

- Cross-platform filesystem access is a site boundary. The validators still own the portable output rules and compare the report with a separate observation of retained bytes.
- The backend, as part of the evidence's trusted base, needs its own host and executor controls on every platform where directory outputs are enabled.
- The failed capture path can discard provisional output without sending a partial listing to a provider.

## What would show this wrong

A linked entry reaches the content reader, a changed retained file reaches the provider under the old identity, a partially retained tree is reported as complete, or a supported site refuses an ordinary directory complete within its limits.
