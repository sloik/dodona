---
id: "0047"
title: Serialise recoverable ledger writes for the lifetime of a writer
status: proposed
date: 2026-12-03
governs:
  - protocol/ledger.md
  - kernel/src/ledger.rs
  - kernel2/ledger-file.js
supersedes: []
---

# 0047. Serialise recoverable ledger writes for the lifetime of a writer

## Context

[Decision 0043](0043-recover-submissions-by-key-and-handle.md) records preparations, accepted handles and confirmed losses between process invocations. The exclusive marker in the [ledger append protocol](../protocol/ledger.md#appending) survives a writer's abrupt exit. A later host can read the durable journal but cannot append to it until someone removes the marker.

## Decision

A site that enables recoverable appends supplies a writer through configuration. The writer holds an exclusive operating-system lock and performs the complete bounded write itself. Both kernels and the reference host use the same locking protocol. The ledger entry format and each host's evidence rules remain the same.

The lock object stays at a stable file identity inside a directory at the existing marker path. Creating that directory and creating a legacy marker file compete for the same path. A legacy marker at that path refuses a recoverable open. A legacy writer refuses to append when the recoverable directory exists. A caller never removes either object or infers ownership from elapsed time, the apparent age of a file or a process number. Activation of the new writer at a ledger is explicit. All cooperating writers must see the same lock through their filesystem.

The writer acquires the lock and makes the current ledger available to its caller. The caller checks permission and freshness and constructs the chained entries under that lock. The writer alone truncates any detected torn ending, writes the accepted entries and synchronises them before reporting success. An abandoned caller without a completed commit request supplies nothing to write. A completed commit request can finish after the caller disappears. A later caller reads the ledger to distinguish that result from an uncompleted request. The writer releases the lock on exit and the lock object remains in place.

A torn tail is processed under the lock before the next write. Complete incompatible handle transitions remain a protocol refusal. Where the operating system cannot provide the lock or the writer cannot establish the ledger's state, the operation supplies no verification credit.

## What would show this wrong

Two writers acquire the same ledger concurrently, or a legacy writer and a recoverable writer both append. A caller disappears before commit and leaves entries or a lock that prevents the next caller from advancing. A crash during a write leaves a permanent lock or changes an earlier complete entry. A lost acknowledgement duplicates a durable transition or changes its handle. A competing writer sees different ledger bytes than its predecessor's completed append. A control on every supported platform must distinguish these cases from a live holder and prove reuse of a completed record.
