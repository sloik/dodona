'use strict';
// Starting a command the kernel is given, and ending it with every process it started
// (conformance/README.md, "Session": the provider's process group on Unix, its job on
// Windows; "Host checks": the executor's the same).
//
// The kernel names no program of its own here: what it starts is the argument list it
// was given.
//
// On Linux and macOS the command is started in a process group of its own, and ending
// it signals the whole group at once; that reaches processes whose parent has already
// exited. A process that leaves the group by starting a session of its own is beyond
// what the contract promises.
//
// On Windows Node can make no job object. The kernel ends the tree first, before it
// reads anything: `taskkill /T` on the command while the command still holds its id,
// then the command itself. Only then does it confirm, from the process table read
// through the operating system's management interface: what the table shows below the
// command is ended and the table read again, until nothing started from the command is
// left, which reaches processes whose parent has already exited, since a process keeps
// its parent's id. A parent's id can be reused once the parent is gone, so a process
// counts as below another only if it was created after it, and below a command that has
// exited only if it was created before any process that took the command's id.
//
// Confirming (every read, every end of what was found, every read again) has one total
// bound, CONFIRM_BOUND_MS, apart from any deadline of the conversation (decision 0051).
// endTree never throws for a teardown it cannot confirm: it reports, and its caller
// answers `teardown` in place of a good ending. The report says which of these it was:
// the table could not be read in time or at all (`not-read`), the reader exited other
// than 0 (`exit-status`), the table came back empty (`empty`), a process was still there
// when the bound ran out (`survived`), or the bound ran out before a read could confirm
// (`out-of-time`).
//
// What endTree confirms against is `system` below. Tests replace it with `useSystem`, to
// judge the Windows teardown on any system; nothing in a request or the environment
// reaches it.

const { spawn, spawnSync } = require('node:child_process');

const POSIX = process.platform !== 'win32';
// How long ending the tree with the operating system's own command may take. Ending is
// always attempted, whatever deadline has passed.
const ENDING_LIMIT_MS = 30000;
// The one bound on confirming that every process is gone: a guess, no lower than what
// one read of the table was allowed before, to be revisited with the first `teardown`
// reports (decision 0051).
const CONFIRM_BOUND_MS = 60000;
// The pause between one read of the table and the next while something is still there.
const AGAIN_AFTER_MS = 250;
// FILETIME: 100-nanosecond intervals since 1601-01-01 UTC.
const FILETIME_AT_EPOCH = 116444736000000000n;
// How far a process's recorded creation may fall before the moment it was started from
// here, for clocks read in different ways.
const CREATION_SLACK = 20000000n; // two seconds

function fileTimeNow() {
  return FILETIME_AT_EPOCH + BigInt(Date.now()) * 10000n;
}

// Starts argv with its standard streams as pipes.
function start(argv, cwd) {
  const startedAt = fileTimeNow() - CREATION_SLACK;
  const child = spawn(argv[0], argv.slice(1), {
    cwd,
    stdio: ['pipe', 'pipe', 'pipe'],
    detached: POSIX,
    windowsHide: true,
  });
  child.startedAt = startedAt;
  child.hasExited = false;
  child.exited = new Promise((resolve) => {
    child.once('exit', () => resolve());
    child.once('error', () => resolve());
  }).then(() => {
    child.hasExited = true;
  });
  child.stdin.on('error', () => {});
  child.stdout.on('error', () => {});
  child.stderr.on('error', () => {});
  return child;
}

// The Windows process table as { table: [{ pid, parent, created }] }, created a FILETIME
// BigInt (0n when the system gives none), read within `limitMs`; or { failure, detail }
// when it cannot be: `not-read` (the reader could not start, or ran out of time),
// `exit-status` (it exited other than 0) or `empty` (it gave no process at all). `spawn`
// is spawnSync unless a test gives another.
function windowsTable(limitMs, spawn = spawnSync) {
  const run = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
    'Get-CimInstance Win32_Process | ForEach-Object { $c = 0; if ($_.CreationDate) { $c = $_.CreationDate.ToFileTimeUtc() }; '
    + '"$($_.ProcessId) $($_.ParentProcessId) $c" }'],
  { encoding: 'utf8', windowsHide: true, timeout: Math.max(1, Math.floor(limitMs)) });
  if (run.error !== undefined) {
    return { failure: 'not-read', detail: `the process table could not be read in time: ${run.error.code || run.error.message}` };
  }
  if (run.status !== 0) return { failure: 'exit-status', detail: `the process table reader exited with ${run.status}` };
  const table = [];
  for (const line of (typeof run.stdout === 'string' ? run.stdout : '').split(/\r?\n/)) {
    const fields = line.trim().split(/\s+/);
    if (fields.length === 3 && fields.every((field) => /^\d+$/.test(field))) {
      table.push({ pid: Number(fields[0]), parent: Number(fields[1]), created: BigInt(fields[2]) });
    }
  }
  if (table.length === 0) return { failure: 'empty', detail: 'the process table reader gave no process' };
  return { table };
}

// The processes in `table` below the root, as [{ pid, created }]. The root was started
// at `startedAt` and has exited when `exited` is true. A process is below another only if created after it;
// below an exited root only if created before whatever took the root's id since.
function below(table, root, startedAt, exited) {
  const created = new Map([[root, startedAt]]);
  let reusedAt = null;
  if (exited) {
    const taker = table.find((entry) => entry.pid === root);
    if (taker !== undefined) reusedAt = taker.created;
  }
  const found = [];
  let grew = true;
  while (grew) {
    grew = false;
    for (const entry of table) {
      if (created.has(entry.pid) || !created.has(entry.parent)) continue;
      if (entry.created < created.get(entry.parent)) continue;
      if (entry.parent === root && reusedAt !== null && entry.created >= reusedAt) continue;
      created.set(entry.pid, entry.created);
      found.push({ pid: entry.pid, created: entry.created });
      grew = true;
    }
  }
  return found;
}

function kill(pid) {
  try {
    process.kill(pid, 'SIGKILL');
  } catch (error) {
    // already gone
  }
}

function killGroup(pid) {
  try {
    process.kill(-pid, 'SIGKILL');
  } catch (error) {
    // the group is already empty
  }
}

function pause(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// The system as the Windows teardown sees it: reading the table, ending a tree with the
// operating system's own command, ending one process, the clock and a pause.
const WINDOWS = {
  readTable: windowsTable,
  endTree: (pid, limitMs) => {
    spawnSync('taskkill', ['/T', '/F', '/PID', String(pid)], { windowsHide: true, timeout: limitMs });
  },
  kill,
  now: () => performance.now(),
  pause,
  fileTimeNow,
};

// null: Unix, where a process group is ended at once and there is nothing to read.
let system = POSIX ? null : WINDOWS;

// Puts `replacement` in place of the system endTree confirms against, and returns what
// puts the one before back. For tests only.
function useSystem(replacement) {
  const before = system;
  system = replacement;
  return () => {
    system = before;
  };
}

function unconfirmed(why, detail) {
  return { confirmed: false, why, detail };
}

// Ends the child's tree first, then confirms within CONFIRM_BOUND_MS that nothing it
// started is left (see the head of this file). Returns { confirmed: true } or
// { confirmed: false, why, detail }.
async function endWindowsTree(child, on) {
  const pid = child.pid;
  const exitedBefore = child.hasExited;
  const endNow = () => {
    if (!exitedBefore) on.endTree(pid, ENDING_LIMIT_MS);
    on.kill(pid);
  };
  endNow();
  const endedAt = on.fileTimeNow();
  const started = on.now();
  const left = () => CONFIRM_BOUND_MS - (on.now() - started);
  // Every process started from the child that a read has shown, by id, with its creation.
  const tracked = new Map();
  let first = true;
  let stillThere = 0;
  const survived = () => unconfirmed('survived', `${stillThere} process(es) started from ${pid} still there when the ${CONFIRM_BOUND_MS} ms bound ran out`);
  for (;;) {
    if (left() <= 0) {
      return stillThere > 0 ? survived()
        : unconfirmed('out-of-time', `the ${CONFIRM_BOUND_MS} ms bound ran out before the process table could be read`);
    }
    const read = on.readTable(left());
    // A read cut short by the bound after a survivor was seen: the survivor is what is known.
    if (read.failure !== undefined) return stillThere > 0 && left() <= 0 ? survived() : unconfirmed(read.failure, read.detail);
    if (left() < 0) return unconfirmed('out-of-time', `the process table came after the ${CONFIRM_BOUND_MS} ms bound`);
    const { table } = read;
    const there = (id, created) => table.some((entry) => entry.pid === id && entry.created === created);
    if (first) {
      first = false;
      // The child itself, if the table still shows it: the same id, created after it was
      // started from here and before it was ended.
      const root = table.find((entry) => entry.pid === pid);
      const rootGone = exitedBefore || root === undefined || root.created < child.startedAt || root.created >= endedAt;
      if (!rootGone) tracked.set(pid, root.created);
      for (const found of below(table, pid, child.startedAt, rootGone)) tracked.set(found.pid, found.created);
    }
    // Anything started in the meantime below what is tracked.
    for (const [id, created] of [...tracked]) {
      for (const late of below(table, id, created, !there(id, created))) {
        if (!tracked.has(late.pid)) tracked.set(late.pid, late.created);
      }
    }
    const alive = [...tracked].filter(([id, created]) => there(id, created));
    stillThere = alive.length;
    if (stillThere === 0) return { confirmed: true };
    for (const [id] of alive) on.kill(id);
    await on.pause(Math.max(0, Math.min(AGAIN_AFTER_MS, left())));
  }
}

// Ends the child and every process it started, and reports whether that is confirmed:
// { confirmed: true }, or { confirmed: false, why, detail } (see the head of this file).
// It never throws for a teardown it cannot confirm. On Unix the group is ended at once,
// by one signal, and nothing is read: that is the whole teardown (the first kernel also confirms the group is empty).
async function endTree(child) {
  const pid = child.pid;
  if (pid === undefined) return { confirmed: true };
  let report = { confirmed: true };
  if (system === null) {
    killGroup(pid);
    kill(pid);
  } else {
    report = await endWindowsTree(child, system);
  }
  await Promise.race([child.exited, pause(2000)]);
  return report;
}

// Whether `report`, what endTree answered, confirms that every process is gone. Anything
// else, a missing report included, does not.
function confirmed(report) {
  return report !== null && typeof report === 'object' && report.confirmed === true;
}

module.exports = { start, endTree, confirmed, pause, below, useSystem, windowsTable, fileTimeNow, CONFIRM_BOUND_MS };
