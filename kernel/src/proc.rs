//! A process started with everything it starts in turn, so that the whole tree
//! can be ended at once and its ending confirmed. On Unix the process leads a
//! process group of its own: ending kills the group, and confirming waits until
//! the group holds no process. On Windows the process is started suspended,
//! placed in a job object and only then let run: ending terminates the job, and
//! confirming waits until the job holds no process.
//!
//! Ending always comes first, whatever deadline has passed, and nothing is read
//! before it. Confirming follows, with one bound of its own, `CONFIRM_BOUND`,
//! apart from any deadline of the conversation (conformance/README.md, "Ending
//! what a host started"; decision 0051). An ending that cannot be confirmed in
//! that bound is reported, never thrown: `Tree::ending` answers it, and each
//! caller says what it makes of the work it was doing (`teardown` in place of
//! a good ending; a reason that already stands, stands).
//!
//! What confirming sees can be replaced only by a test (`testing`, compiled
//! into tests alone): nothing in a request or the environment reaches it.
//!
//! This is the one module with unsafe code: calls to the operating system,
//! declared here, that the standard library does not offer.
use std::io;
use std::process::{Child, Command};
use std::time::{Duration, Instant};

/// The one bound on confirming that every process of a tree is gone: a guess,
/// no lower than what one read of a process table was allowed before, to be
/// revisited with the first `teardown` reports (decision 0051).
pub const CONFIRM_BOUND: Duration = Duration::from_secs(60);

/// A process that was started but could not be confined to a tree of its own.
/// It has been ended; a host must not go on as if it had been confined.
#[derive(Debug)]
pub struct Unconfined(pub String);
impl std::fmt::Display for Unconfined {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(
            f,
            "a process could not be confined to a tree of its own: {}",
            self.0
        )
    }
}
impl std::error::Error for Unconfined {}

/// Whether a failure to start is a failure to confine.
pub fn unconfined(e: &io::Error) -> bool {
    e.get_ref().is_some_and(|inner| inner.is::<Unconfined>())
}

/// A tree whose ending could not be confirmed, and why.
#[derive(Clone, Debug, PartialEq)]
pub struct Teardown(pub String);
impl std::fmt::Display for Teardown {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "its processes could not be confirmed gone: {}", self.0)
    }
}

/// How ending a tree went: confirmed, or why not.
pub type Ending = Result<(), Teardown>;

/// What one look at a tree being ended shows.
enum Probe {
    Gone,
    There(String),
}

pub struct Tree {
    pub child: Child,
    /// How `end` went, once it has.
    ending: Option<Ending>,
    #[cfg(windows)]
    job: windows::Handle,
    /// The command as started, for `testing` to single a tree out.
    #[cfg(test)]
    command: String,
}

impl Tree {
    /// Start `command` as the root of a tree that `end` can take down whole.
    pub fn spawn(command: &mut Command) -> io::Result<Tree> {
        #[cfg(test)]
        let started = format!("{command:?}");
        #[cfg(unix)]
        {
            use std::os::unix::process::CommandExt;
            command.process_group(0);
            Ok(Tree {
                child: command.spawn()?,
                ending: None,
                #[cfg(test)]
                command: started,
            })
        }
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(windows::CREATE_SUSPENDED);
            let mut child = command.spawn()?;
            match windows::confine(&child) {
                Ok(job) => Ok(Tree {
                    child,
                    ending: None,
                    job,
                    #[cfg(test)]
                    command: started,
                }),
                Err(why) => {
                    // The process was never let run (`confine` resumes it last,
                    // and fails only before or at that step), so it has started
                    // nothing: if ending it fails, it stays suspended and runs no code.
                    let _ = child.kill();
                    let _ = child.wait();
                    Err(io::Error::other(Unconfined(why.into())))
                }
            }
        }
    }
    /// Whether the root process has ended. What it started may still be running.
    pub fn exited(&mut self) -> bool {
        !matches!(self.child.try_wait(), Ok(None))
    }
    /// End the root and everything it started, collect the root, and confirm
    /// within `CONFIRM_BOUND` that no process of the tree is left. Once only:
    /// a second call does nothing. `ending` says how it went.
    pub fn end(&mut self) {
        if self.ending.is_some() {
            return;
        }
        // Ending first, before anything is read.
        self.end_all();
        let bound = self.bound();
        self.ending = Some(confirm_within(bound, || self.gone()));
    }
    #[cfg(not(test))]
    fn bound(&self) -> Duration {
        CONFIRM_BOUND
    }
    /// A tree a test plants is given a short bound: its processes are seen
    /// still there however often they are looked at (`gone`).
    #[cfg(test)]
    fn bound(&self) -> Duration {
        match testing::planted(&self.command) {
            true => testing::BOUND,
            false => CONFIRM_BOUND,
        }
    }
    /// How `end` went: confirmed, or why not. A tree not ended yet is not
    /// confirmed gone.
    pub fn ending(&self) -> Ending {
        self.ending
            .clone()
            .unwrap_or_else(|| Err(Teardown("the tree was never ended".into())))
    }
    /// Signal every process of the tree to end. Nothing here needs its result:
    /// whether a process is left is what `gone` asks next, and a call that
    /// failed leaves the process it was for in the tree, where `gone` finds it.
    fn end_all(&mut self) {
        #[cfg(unix)]
        unix::kill_group(self.child.id());
        #[cfg(windows)]
        windows::terminate(self.job);
        // The root itself, in case it is not in its group or job any more.
        let _ = self.child.kill();
    }
    /// One look at the tree being ended. The root first: until it is
    /// collected, it is still a process of the tree. Anything still there is
    /// ended again before the next look.
    fn gone(&mut self) -> Probe {
        let probe = match self.child.try_wait() {
            Ok(Some(_)) => self.members_gone(),
            Ok(None) => Probe::There("the root process has not ended".into()),
            Err(e) => Probe::There(format!("the root process cannot be collected: {e}")),
        };
        #[cfg(test)]
        let probe = match testing::planted(&self.command) {
            true => Probe::There("a test keeps a process there".into()),
            false => probe,
        };
        if matches!(probe, Probe::There(_)) {
            self.end_all();
        }
        probe
    }
    #[cfg(unix)]
    fn members_gone(&self) -> Probe {
        unix::group_gone(self.child.id())
    }
    #[cfg(windows)]
    fn members_gone(&self) -> Probe {
        windows::job_empty(self.job)
    }
}

impl Drop for Tree {
    fn drop(&mut self) {
        self.end();
        #[cfg(windows)]
        windows::close(self.job);
    }
}

/// Look with `gone` again and again, each pause a little longer than the
/// last, until it finds the tree gone, or until `bound` has passed since the
/// first look; then what it found last is why the ending is not confirmed.
/// It looks at least once, whatever the bound.
fn confirm_within(bound: Duration, mut gone: impl FnMut() -> Probe) -> Ending {
    let start = Instant::now();
    let mut pause = Duration::from_millis(1);
    loop {
        let why = match gone() {
            Probe::Gone => return Ok(()),
            Probe::There(why) => why,
        };
        let spent = start.elapsed();
        if spent >= bound {
            return Err(Teardown(format!(
                "{why} when the {} ms bound ran out",
                bound.as_millis()
            )));
        }
        std::thread::sleep(pause.min(bound - spent));
        pause = (pause * 2).min(Duration::from_millis(50));
    }
}

#[cfg(unix)]
mod unix {
    use super::Probe;
    extern "C" {
        fn kill(pid: i32, signal: i32) -> i32;
    }
    const SIGKILL: i32 = 9;
    /// "No such process": no process has the id, or no process is in the
    /// group. 3 on every Unix the kernel is built for.
    const ESRCH: i32 = 3;
    /// Kill every process in the group the process `leader` leads. The result
    /// is not needed: it fails with ESRCH when the group is already empty,
    /// which leaves nothing running, and with EPERM when a member may not be
    /// signalled, which leaves that member in the group, where `group_gone`
    /// finds it.
    pub fn kill_group(leader: u32) {
        if let Ok(pid) = i32::try_from(leader) {
            if pid > 0 {
                // SAFETY: kill takes two integers and touches no memory of ours.
                unsafe {
                    kill(-pid, SIGKILL);
                }
            }
        }
    }
    /// Whether the group the process `leader` led holds no process: signal 0
    /// sent to the group, which checks without signalling, answers ESRCH. Any
    /// other answer means a process is still there, or one this process may
    /// not signal, which it cannot confirm gone. A member that has died stays
    /// in the group until its parent collects it; one whose parent was in the
    /// group too is collected by the system's own reaper. A process id is not
    /// given out again while a group with that id has a member, so the group
    /// asked about is the tree's.
    pub fn group_gone(leader: u32) -> Probe {
        let pid = match i32::try_from(leader) {
            Ok(pid) if pid > 0 => pid,
            _ => return Probe::There(format!("process id {leader} names no group")),
        };
        // SAFETY: kill takes two integers and touches no memory of ours.
        if unsafe { kill(-pid, 0) } == 0 {
            return Probe::There(format!("process group {pid} still has a process"));
        }
        let error = std::io::Error::last_os_error();
        if error.raw_os_error() == Some(ESRCH) {
            Probe::Gone
        } else {
            Probe::There(format!("process group {pid} cannot be seen empty: {error}"))
        }
    }
}

#[cfg(windows)]
mod windows {
    use super::Probe;
    use std::os::windows::io::AsRawHandle;
    use std::process::Child;
    pub type Handle = *mut std::ffi::c_void;
    pub const CREATE_SUSPENDED: u32 = 0x0000_0004;
    const TH32CS_SNAPTHREAD: u32 = 0x0000_0004;
    const THREAD_SUSPEND_RESUME: u32 = 0x0002;
    /// JobObjectBasicAccountingInformation, of JOBOBJECTINFOCLASS.
    const JOB_BASIC_ACCOUNTING: i32 = 1;
    #[repr(C)]
    struct ThreadEntry32 {
        size: u32,
        usage: u32,
        thread: u32,
        owner: u32,
        base_priority: i32,
        delta_priority: i32,
        flags: u32,
    }
    /// JOBOBJECT_BASIC_ACCOUNTING_INFORMATION.
    #[repr(C)]
    #[derive(Default)]
    struct BasicAccounting {
        total_user_time: i64,
        total_kernel_time: i64,
        this_period_total_user_time: i64,
        this_period_total_kernel_time: i64,
        total_page_fault_count: u32,
        total_processes: u32,
        active_processes: u32,
        total_terminated_processes: u32,
    }
    #[link(name = "kernel32")]
    extern "system" {
        fn CreateJobObjectW(attributes: *mut std::ffi::c_void, name: *const u16) -> Handle;
        fn AssignProcessToJobObject(job: Handle, process: Handle) -> i32;
        fn TerminateJobObject(job: Handle, code: u32) -> i32;
        fn QueryInformationJobObject(
            job: Handle,
            class: i32,
            information: *mut std::ffi::c_void,
            length: u32,
            returned: *mut u32,
        ) -> i32;
        fn CloseHandle(handle: Handle) -> i32;
        fn CreateToolhelp32Snapshot(flags: u32, process: u32) -> Handle;
        fn Thread32First(snapshot: Handle, entry: *mut ThreadEntry32) -> i32;
        fn Thread32Next(snapshot: Handle, entry: *mut ThreadEntry32) -> i32;
        fn OpenThread(access: u32, inherit: i32, thread: u32) -> Handle;
        fn ResumeThread(thread: Handle) -> u32;
    }
    fn invalid(h: Handle) -> bool {
        h.is_null() || h as isize == -1
    }
    /// Put a process started suspended in a job of its own, then let it run.
    /// Nothing it starts can escape the job, since it starts nothing before it is in it.
    /// Fails, and leaves the process suspended for the caller to end, when the job
    /// cannot be made, the process cannot be put in it, or it cannot be let run.
    pub fn confine(child: &Child) -> Result<Handle, &'static str> {
        // SAFETY: every pointer passed is either null or points to memory owned here
        // for the length of the call; every handle opened is closed.
        unsafe {
            let job = CreateJobObjectW(std::ptr::null_mut(), std::ptr::null());
            if invalid(job) {
                return Err("CreateJobObjectW failed");
            }
            if AssignProcessToJobObject(job, child.as_raw_handle() as Handle) == 0 {
                CloseHandle(job);
                return Err("AssignProcessToJobObject failed");
            }
            let mut resumed = 0;
            let snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPTHREAD, 0);
            if !invalid(snapshot) {
                let mut entry = ThreadEntry32 {
                    size: std::mem::size_of::<ThreadEntry32>() as u32,
                    usage: 0,
                    thread: 0,
                    owner: 0,
                    base_priority: 0,
                    delta_priority: 0,
                    flags: 0,
                };
                let mut more = Thread32First(snapshot, &mut entry) != 0;
                while more {
                    if entry.owner == child.id() {
                        let thread = OpenThread(THREAD_SUSPEND_RESUME, 0, entry.thread);
                        if !invalid(thread) {
                            if ResumeThread(thread) != u32::MAX {
                                resumed += 1;
                            }
                            CloseHandle(thread);
                        }
                    }
                    more = Thread32Next(snapshot, &mut entry) != 0;
                }
                CloseHandle(snapshot);
            }
            if resumed == 0 {
                // No thread was let run, so the process ran no code: whatever
                // this call does, it leaves nothing running that was started.
                TerminateJobObject(job, 1);
                CloseHandle(job);
                return Err("the process could not be let run");
            }
            Ok(job)
        }
    }
    /// End every process in the job. The result is not needed: a call that
    /// failed leaves the processes in the job, where `job_empty` counts them.
    pub fn terminate(job: Handle) {
        if !invalid(job) {
            // SAFETY: the handle was opened by `confine` and is still open: it
            // is closed only by `close`, as the tree is dropped.
            unsafe {
                TerminateJobObject(job, 1);
            }
        }
    }
    /// Whether the job holds no active process, from its basic accounting
    /// information. A job that cannot be read is not seen empty.
    pub fn job_empty(job: Handle) -> Probe {
        if invalid(job) {
            return Probe::There("the tree has no job to read".into());
        }
        let mut information = BasicAccounting::default();
        // SAFETY: the pointer is to memory owned here, of the length given,
        // for the length of the call; the handle is open (see `terminate`).
        let read = unsafe {
            QueryInformationJobObject(
                job,
                JOB_BASIC_ACCOUNTING,
                &mut information as *mut BasicAccounting as *mut std::ffi::c_void,
                std::mem::size_of::<BasicAccounting>() as u32,
                std::ptr::null_mut(),
            )
        };
        if read == 0 {
            return Probe::There(format!(
                "the job cannot be read: {}",
                std::io::Error::last_os_error()
            ));
        }
        match information.active_processes {
            0 => Probe::Gone,
            n => Probe::There(format!("the job still holds {n} process(es)")),
        }
    }
    /// Close the job's handle, once, as the tree is dropped.
    pub fn close(job: Handle) {
        if !invalid(job) {
            // SAFETY: the handle was opened by `confine`, and this is the one
            // place it is closed.
            unsafe {
                CloseHandle(job);
            }
        }
    }
}

/// For tests only: making one tree's ending unconfirmed, and starting a
/// stand-in process to end.
#[cfg(test)]
pub mod testing {
    use std::cell::RefCell;
    use std::time::Duration;
    /// The bound on confirming a planted tree.
    pub const BOUND: Duration = Duration::from_millis(100);
    thread_local! {
        static PLANTED: RefCell<Vec<String>> = const { RefCell::new(Vec::new()) };
    }
    /// While this lives, on this thread only.
    pub struct Planted(String);
    impl Drop for Planted {
        fn drop(&mut self) {
            PLANTED.with(|p| p.borrow_mut().retain(|m| *m != self.0));
        }
    }
    /// Until the answer is dropped, every tree this thread ends whose command
    /// holds `marker` is really ended, but confirming it sees a process still
    /// there each time it looks, until its bound (`BOUND`) runs out.
    pub fn unconfirm(marker: &str) -> Planted {
        PLANTED.with(|p| p.borrow_mut().push(marker.to_owned()));
        Planted(marker.to_owned())
    }
    pub(super) fn planted(command: &str) -> bool {
        PLANTED.with(|p| p.borrow().iter().any(|m| command.contains(m.as_str())))
    }
    /// A command that starts this test program running no test: it exits at
    /// once. `role` is in its command, so `unconfirm(role)` singles it out.
    pub fn stand_in(role: &str) -> Vec<String> {
        vec![
            std::env::current_exe()
                .unwrap()
                .to_str()
                .unwrap()
                .to_owned(),
            "--exact".to_owned(),
            format!("stand-in-{role}"),
            "--quiet".to_owned(),
        ]
    }
    /// A command that starts this test program running a test that waits two
    /// minutes. `role` is in its command, as in `stand_in`.
    pub fn sleeper(role: &str) -> Vec<String> {
        let mut c = stand_in(role);
        c.insert(1, "--ignored".to_owned());
        c.insert(3, "proc::tests::leaf".to_owned());
        c
    }
    /// The stand-in for `role` started as a tree, with its standard input and
    /// output piped and its standard error dropped.
    pub fn tree(role: &str) -> super::Tree {
        spawned(&stand_in(role))
    }
    pub fn spawned(c: &[String]) -> super::Tree {
        use std::process::{Command, Stdio};
        super::Tree::spawn(
            Command::new(&c[0])
                .args(&c[1..])
                .stdin(Stdio::piped())
                .stdout(Stdio::piped())
                .stderr(Stdio::null()),
        )
        .unwrap()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::process::Stdio;

    /// A process that starts another like it in its own tree, then waits.
    #[test]
    #[ignore = "a process a test of ending starts; not a test of its own"]
    fn sleeper() {
        let exe = std::env::current_exe().unwrap();
        let _leaf = Command::new(exe)
            .args(["--ignored", "--exact", "proc::tests::leaf", "--quiet"])
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn();
        std::thread::sleep(Duration::from_secs(120));
    }
    #[test]
    #[ignore = "a process a test of ending starts; not a test of its own"]
    fn leaf() {
        std::thread::sleep(Duration::from_secs(120));
    }

    /// Ending a live tree, the root and what it started, is confirmed at once:
    /// ending comes first, so confirming does not wait out its bound.
    #[test]
    fn a_live_tree_is_ended_and_confirmed_gone() {
        let exe = std::env::current_exe().unwrap();
        let mut tree = Tree::spawn(
            Command::new(exe)
                .args(["--ignored", "--exact", "proc::tests::sleeper", "--quiet"])
                .stdin(Stdio::null())
                .stdout(Stdio::null())
                .stderr(Stdio::null()),
        )
        .unwrap();
        // Long enough for the root to have started the leaf.
        std::thread::sleep(Duration::from_millis(500));
        assert!(!tree.exited());
        assert_eq!(
            tree.ending(),
            Err(Teardown("the tree was never ended".into()))
        );
        let started = Instant::now();
        tree.end();
        assert_eq!(tree.ending(), Ok(()));
        assert!(
            started.elapsed() < Duration::from_secs(10),
            "{:?}",
            started.elapsed()
        );
        assert!(tree.exited());
        // Asked again, the same answer, and nothing is ended twice.
        tree.end();
        assert_eq!(tree.ending(), Ok(()));
    }

    /// Confirming looks until the tree is gone, and no longer than its bound.
    #[test]
    fn confirming_looks_again_until_gone_and_stops_at_its_bound() {
        let mut looks = 0;
        let found = confirm_within(Duration::from_secs(5), || {
            looks += 1;
            if looks < 3 {
                Probe::There("still there".into())
            } else {
                Probe::Gone
            }
        });
        assert_eq!((found, looks), (Ok(()), 3));
        // Never gone: the answer comes once the bound has passed, not before
        // and not much after, and names what was seen last.
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let started = Instant::now();
            let found = confirm_within(Duration::from_millis(200), || {
                Probe::There("a process was there".into())
            });
            let _ = tx.send((found, started.elapsed()));
        });
        let (found, took) = rx
            .recv_timeout(Duration::from_secs(5))
            .expect("confirming went on past its bound");
        assert_eq!(
            found,
            Err(Teardown(
                "a process was there when the 200 ms bound ran out".into()
            ))
        );
        assert!(took >= Duration::from_millis(200), "{took:?}");
        // A bound already spent still looks once.
        assert_eq!(confirm_within(Duration::ZERO, || Probe::Gone), Ok(()));
    }

    /// The test seam: only the tree it names, only on its own thread, and
    /// the tree is still really ended.
    #[test]
    fn a_planted_ending_names_one_tree_and_still_ends_it() {
        let planted = testing::unconfirm("stand-in-planted");
        let mut named = testing::spawned(&testing::sleeper("planted"));
        let mut other = testing::tree("other");
        named.end();
        other.end();
        assert_eq!(
            named.ending(),
            Err(Teardown(
                "a test keeps a process there when the 100 ms bound ran out".into()
            ))
        );
        assert!(named.exited());
        assert_eq!(other.ending(), Ok(()));
        drop(planted);
        let mut again = testing::tree("planted");
        again.end();
        assert_eq!(again.ending(), Ok(()));
    }

    /// What confirming asks the system: a live tree's group or job holds a
    /// process, and once the tree is ended it holds none.
    #[test]
    fn a_tree_is_seen_with_its_processes_until_they_are_gone() {
        let mut tree = testing::spawned(&testing::sleeper("members"));
        std::thread::sleep(Duration::from_millis(200));
        assert!(matches!(tree.members_gone(), Probe::There(_)));
        tree.end();
        assert_eq!(tree.ending(), Ok(()));
        assert!(matches!(tree.members_gone(), Probe::Gone));
    }
}

/// Where an ending that cannot be confirmed is mapped, and the test seen
/// failing with that mapping removed (decision 0051, issue 252). Each line was
/// checked by removing the mapping in a copy of the kernel and running the
/// test; lines are those of the commit that added this table.
///
/// | site | mapped to | test that fails without it |
/// |---|---|---|
/// | proc.rs:133 `confirm_within` result kept | unconfirmed ending | `proc::tests::a_planted_ending_names_one_tree_and_still_ends_it` |
/// | proc.rs:216 the bound | `Err(Teardown)` when it runs out | `proc::tests::confirming_looks_again_until_gone_and_stops_at_its_bound` |
/// | proc.rs:266 group still has a member | `Probe::There` | `proc::tests::a_tree_is_seen_with_its_processes_until_they_are_gone` |
/// | proc.rs:153 never ended | `Err(Teardown)` | `proc::tests::a_live_tree_is_ended_and_confirmed_gone` |
/// | wire.rs:314 `Peer::ending` | the tree's ending | `session::tests::a_session_that_was_ok_answers_teardown_when_its_ending_cannot_be_confirmed` |
/// | session.rs:120 `held` | session `teardown` | same session test |
/// | host.rs:809 `report_of` | no report | `host::tests::an_executor_not_confirmed_gone_gives_no_report` |
/// | host.rs:1043 drive | `Outcome::Teardown`, provider not asked | `host::tests::a_check_ends_at_once_when_its_executor_is_not_confirmed_gone` |
/// | host.rs:1093 `answer_of` | verdict `error`, reason `teardown` | same |
/// | host.rs:1152 `hosted`, provider | verdict to `Teardown` | `host::tests::a_verdict_is_teardown_when_the_provider_is_not_confirmed_gone` |
/// | host.rs:1152 `hosted`, reader | verdict to `Teardown` | `host::tests::a_verdict_is_teardown_when_the_output_reader_is_not_confirmed_gone` |
/// | host.rs:439 `DirectoryReader::close` | the reader's ending | the reader test above, and `..::an_output_reader_not_confirmed_gone_refuses_the_run_before_anything_is_recorded` |
/// | ledger.rs:492 `appended_by` | `NotWritten::Teardown` | `ledger::tests::a_confirmed_append_is_teardown_when_the_writer_is_not_confirmed_gone` |
/// | project_status.rs:3897 `not_written` | run refused `teardown` | `..::check_tests::a_ledger_writer_not_confirmed_gone_refuses_the_run_with_teardown` |
/// | project_status.rs:1113 `Session::close` | the session's ending | `..::run_cli_tests::a_status_answer_is_teardown_when_its_provider_is_not_confirmed_gone` |
/// | project_status.rs:1175 `asked_once` | status refused `teardown` | same |
/// | project_status.rs:4096 `finish`, kept sessions | run refused `teardown`, nothing recorded | `..::check_tests::a_kept_session_not_confirmed_gone_refuses_the_run_before_anything_is_recorded` |
/// | project_status.rs:4101 `finish`, output reader | run refused `teardown`, nothing recorded | `..::check_tests::an_output_reader_not_confirmed_gone_refuses_the_run_before_anything_is_recorded` |
/// | project_status.rs:3551 `Started` for `Tree` | the executor's ending | `..::check_tests::a_batch_executor_not_confirmed_gone_gives_its_checks_error_with_the_reason_teardown` |
/// | project_status.rs:3695 `await_batch_reaped` | `Batch::Teardown` | `..::executor_tests::an_executor_not_confirmed_gone_is_teardown_whatever_it_answered` |
/// | project_status.rs:3301 `fates` | `Fate::Teardown` for every run | the batch-executor test above, and the retry test below |
/// | project_status.rs:3472 `schedule_round` | `error` with reason `teardown` | both of those |
/// | project_status.rs:4078 retry predicate | not retried | `..::check_tests::a_check_whose_batch_executor_is_not_confirmed_gone_is_not_retried_and_the_run_refuses_naming_it` |
/// | project_status.rs:3917 `ended_by_teardown` | not retried, refusal | same |
/// | project_status.rs:4130 torn checks | run refused `teardown`, naming them | same |
/// | resumable_executor.rs:269 `batch_on` | `Batch::Teardown` | `..::check_tests::a_session_executor_not_confirmed_gone_is_teardown_whatever_it_answered` |
/// | resumable_executor.rs:230, 254, 266 each way the session ends | its ending kept | same |
#[cfg(test)]
mod witnesses {}
