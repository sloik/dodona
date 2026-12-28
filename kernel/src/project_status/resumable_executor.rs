//! A batch-shaped interface to a provider with durable submit and poll operations.

use super::run_input::{submission_ledger, write_submissions, Batch, Executor, Fate, RunInput};
use super::{canonical, json, stop, Ending, Session, Step, Stop, Value};
use std::time::Duration;

const CAPABILITY: &str = "run.submit";

pub(super) fn preparation(executor: &str, request: &Value, after_lost: Option<&str>) -> Value {
    let identity = canonical::identity(request);
    let mut binding = vec![("executor", json::string(executor)), ("request_identity", json::string(&identity))];
    if let Some(key) = after_lost {
        binding.push(("after_lost", json::string(key)));
    }
    let submission_key = canonical::identity(&json::object(binding));
    json::object(vec![
        ("phase", json::string("prepared")),
        ("run_key", request.get("run_key").clone()),
        ("executor", json::string(executor)),
        ("request_identity", json::string(&identity)),
        ("submission_key", json::string(&submission_key)),
    ])
}

fn transition(prepared: &Value, phase: &str, handle: &str) -> Value {
    let mut fields = prepared.object().to_vec();
    for (name, value) in &mut fields {
        if name == "phase" {
            *value = json::string(phase);
        }
    }
    fields.push(("handle".to_owned(), json::string(handle)));
    Value::Object(fields)
}

struct Recovery {
    preparation: Value,
    prepared: bool,
    handle: Option<String>,
}

fn recover(executor: &str, request: &Value, entries: &[Value]) -> Step<Recovery> {
    let mut after_lost = None;
    loop {
        let preparation = preparation(executor, request, after_lost.as_deref());
        let prepared_id = canonical::identity(&preparation);
        let mut prepared = false;
        let mut handle = None;
        let mut lost = false;
        for entry in entries.iter().filter(|entry| entry.text("kind") == Some("submission")) {
            let body = entry.get("body");
            if body.text("submission_key") != preparation.text("submission_key") {
                continue;
            }
            let identity = canonical::identity(body);
            if identity == prepared_id {
                prepared = true;
                continue;
            }
            let Some(reported) = body.text("handle").filter(|handle| !handle.is_empty() && prepared) else {
                continue;
            };
            if identity == canonical::identity(&transition(&preparation, "accepted", reported)) {
                if handle.as_deref().is_some_and(|kept| kept != reported) {
                    return stop("bad-submission-ledger", "one submission has conflicting handles");
                }
                handle = Some(reported.to_owned());
            }
            if handle.as_deref() == Some(reported)
                && identity == canonical::identity(&transition(&preparation, "lost", reported))
            {
                lost = true;
            }
        }
        if !lost {
            return Ok(Recovery { preparation, prepared, handle });
        }
        after_lost = preparation.text("submission_key").map(str::to_owned);
    }
}

fn exchange(session: &mut Session, body: Value) -> Step<Option<Value>> {
    let reply = session.reply(CAPABILITY, body).map_err(|reason| Stop { reason, detail: CAPABILITY.to_owned() })?;
    match reply.text("type") {
        Some("error") if matches!(reply.text("code"), Some("unavailable" | "unknown-handle")) => Ok(None),
        Some("error") => stop("provider-error", CAPABILITY),
        Some("result") if reply.text("capability") == Some(CAPABILITY) && matches!(reply.opt("body"), Some(Value::Object(_))) => {
            Ok(Some(reply.get("body").clone()))
        }
        _ => stop("unexpected", CAPABILITY),
    }
}

/// A run whose executor could not be reached or did not say how it stands.
fn unreachable() -> Fate {
    Fate::Verdict("unavailable", "executor-unavailable")
}

fn fields(v: &Value, required: &[&str], optional: &[&str]) -> bool {
    matches!(v, Value::Object(entries) if required.iter().all(|key| v.opt(key).is_some())
        && entries.iter().all(|(key, _)| required.contains(&key.as_str()) || optional.contains(&key.as_str())))
}

fn digest(v: &Value, key: &str) -> bool {
    v.text(key).and_then(|id| id.strip_prefix("sha256:")).is_some_and(|id| {
        id.len() == 64 && id.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    })
}

fn path(v: &Value, key: &str) -> bool {
    v.text(key).is_some_and(|p| crate::path::check(p.as_bytes()).is_none())
}

fn file(v: &Value) -> bool {
    fields(v, &["path", "identity"], &["name"]) && path(v, "path") && digest(v, "identity")
        && (v.opt("name").is_none() || v.text("name").is_some_and(|s| (1..=512).contains(&s.chars().count())))
}

fn output(v: &Value) -> bool {
    if !matches!(v.opt("directory"), Some(Value::Bool(true))) {
        return file(v);
    }
    fields(v, &["directory", "path", "stored", "identity", "entries"], &[])
        && path(v, "path") && path(v, "stored") && digest(v, "identity")
        && super::list(v.opt("entries")).is_some_and(|entries| entries.iter().all(|entry| {
            path(entry, "path") && match entry.text("kind") {
                Some("file") => fields(entry, &["kind", "path", "identity"], &[]) && digest(entry, "identity"),
                Some("directory") => fields(entry, &["kind", "path"], &[]),
                _ => false,
            }
        }))
}

fn platform(v: &Value) -> bool {
    let arch = v.text("arch");
    fields(v, &["os", "arch"], &["libc", "emulated_on"])
        && matches!(v.text("os"), Some("linux" | "macos" | "windows"))
        && matches!(arch, Some("x86_64" | "aarch64"))
        && (v.opt("libc").is_none() || matches!(v.text("libc"), Some("gnu" | "musl")))
        && (v.opt("emulated_on").is_none()
            || matches!(v.text("emulated_on"), Some("x86_64" | "aarch64")) && v.text("emulated_on") != arch)
}

// Session replies use the current wire contract. The legacy batch report parser
// still accepts historical reports with omitted fields.
fn finished_report(v: &Value, handle: &str) -> bool {
    let end = v.text("end");
    fields(v, &["handle", "end", "platform", "tools_ran", "isolation", "captured_output", "outputs"], &["exit_status"])
        && v.text("handle") == Some(handle)
        && matches!(end, Some("exited" | "timed-out" | "cancelled" | "limit-exceeded" | "unavailable"))
        && match v.opt("exit_status") {
            Some(Value::Number(_)) => true,
            None => end != Some("exited"),
            _ => false,
        }
        && matches!(v.text("isolation"), Some("enforced" | "best-effort" | "none"))
        && platform(v.get("platform"))
        && super::list(v.opt("tools_ran")).is_some_and(|tools| tools.iter().all(|tool| {
            fields(tool, &["name", "digest"], &[]) && tool.text("name").is_some() && digest(tool, "digest")
        }))
        && file(v.get("captured_output"))
        && super::list(v.opt("outputs")).is_some_and(|outputs| outputs.iter().all(output))
}

pub(super) struct Resumable<'a> {
    pub(super) run: &'a RunInput,
    pub(super) identity: &'a str,
}

impl Resumable<'_> {
    /// One run, submitted if it was not yet and asked after once: its report, or the host's
    /// reason why there is none (decision 0080).
    fn dispatch(&self, session: &mut Session, request: &Value) -> Step<Fate> {
        let entries = submission_ledger(self.run)?.entries;
        let Recovery { preparation, prepared, mut handle } = recover(self.identity, request, &entries)?;
        if !prepared {
            write_submissions(self.run, vec![preparation.clone()])?;
        }
        if handle.is_none() {
            let submit = json::object(vec![
                ("op", json::string("submit")),
                ("key", preparation.get("submission_key").clone()),
                ("run", request.get("run").clone()),
            ]);
            if let Some(answer) = exchange(session, submit)? {
                let Some(accepted) = answer.text("handle").filter(|handle| !handle.is_empty() && answer.object().len() == 1) else {
                    return stop("unexpected", "executor acceptance has no usable handle");
                };
                write_submissions(self.run, vec![transition(&preparation, "accepted", accepted)])?;
                handle = Some(accepted.to_owned());
            }
        }
        let Some(handle) = handle else { return Ok(unreachable()); };
        let poll = json::object(vec![("op", json::string("poll")), ("handle", json::string(&handle))]);
        let Some(answer) = exchange(session, poll)? else { return Ok(unreachable()); };
        match answer.text("state") {
            Some("lost") if answer.text("handle") == Some(&handle) && answer.object().len() == 2 => {
                write_submissions(self.run, vec![transition(&preparation, "lost", &handle)])?;
                Ok(Fate::Verdict("error", "lost"))
            }
            Some("finished") if answer.object().len() == 2 && answer.opt("report").is_some_and(|report| finished_report(report, &handle)) => {
                Ok(Fate::Report(answer.get("report").clone()))
            }
            Some("running") if answer.object().len() == 1 => Ok(Fate::Verdict("unavailable", "still-running")),
            _ => stop("unexpected", "executor poll did not answer for its handle"),
        }
    }
}

impl Executor for Resumable<'_> {
    fn batch(&mut self, batch: &Value, _wait: Duration) -> Step<Batch> {
        let session = match Session::start(&self.run.status, &self.run.executor, CAPABILITY) {
            Ok(session) => Some(session),
            Err(error) if error.reason == "provider-not-started" => None,
            Err(error) => return Err(error),
        };
        self.batch_on(session, batch)
    }
}

impl Resumable<'_> {
    /// The batch on the executor's session, started and not yet greeted
    /// (None: it could not start). However the batch goes, the session is
    /// ended; one not confirmed gone gives every check of the batch `error`
    /// with the reason `teardown`, whatever it answered (decision 0051). A
    /// refusal reached stands, whatever the teardown.
    pub(super) fn batch_on(&mut self, mut session: Option<Session>, batch: &Value) -> Step<Batch> {
        let mut ended: Ending = Ok(());
        if let Some(mut s) = session.take() {
            match s.greet(None) {
                Ok(()) => session = Some(s),
                // An executor that cannot be reached answers `unavailable` for every run.
                Err("closed" | "deadline") => ended = s.close(),
                Err(reason) => {
                    let _ = s.close();
                    return s.not_opened(reason, CAPABILITY);
                }
            }
        }
        if let Some(session) = &session {
            if !session.manifest.get("capabilities").array().iter()
                .any(|item| item.text("capability") == Some(CAPABILITY))
            {
                return stop("bad-manifest", CAPABILITY);
            }
            if session.manifest.text("x-run-submit-store") != Some(self.identity) {
                return stop("executor-mismatch", "the executor opened a different submission store");
            }
        }
        let mut each = Vec::new();
        for request in batch.get("runs").array() {
            let fate = if let Some(peer) = &mut session {
                match self.dispatch(peer, request) {
                    Ok(fate) => fate,
                    Err(error) if matches!(error.reason, "closed" | "deadline") => {
                        if let Some(mut broken) = session.take() {
                            ended = broken.close();
                        }
                        unreachable()
                    }
                    Err(error) => return Err(error),
                }
            } else {
                unreachable()
            };
            each.push(fate);
        }
        if let Some(mut s) = session.take() {
            ended = s.close();
        }
        if ended.is_err() {
            return Ok(Batch::Teardown);
        }
        Ok(Batch::Each(each))
    }
}
