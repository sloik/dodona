The session probe sent `decision.index` with the body `{"files": []}`. `protocol/messages.schema.json` (`req_decision_index`) requires `binding`, so the kit's own probe was a message the schema forbids. The contract, the session judge, the reference host and both kernels all agreed on it.

Spec first:

1. `gap_session_probe_fits_the_message_schema` (in `tools/check_repo.py`, listed in `docs/gap-checks.md`) reads the request from three places: the contract's session text, the session judge (`run_provider_cases.session_request`) and the reference host (`provider_host.probe`). The three must be one message, and that message must fit the message schema. A stdlib reader does the check. It refuses schema keywords it does not know, and it is seen to refuse a body with no `files` or with an extra key. On the old body it failed in all three places with `body: 'binding' is a required property`.
2. The contract text and the judge's expected request now say `{"binding": "decisions", "files": []}`. With that change, the session cases failed on all three unchanged hosts: 7 of 22 matched, and 15 were `the request was not the one the session text gives`.
3. Both kernels and the reference host now send the binding.
4. `docs/writing-a-provider.md` now says what the session probe sends. A provider that does not offer `decision.index` answers `unsupported`, and the session ends `provider-error`.

## Verified

All checks below were run by the change's author (`self`), on macOS.

- `python3 tools/check_repo.py`: repository checks passed. The new gap check failed first, as described above.
- `tools/run_provider_cases.py` gave 22 of 22 matched on each host:
  - the first kernel (`kernel/target/release/dodona-kernel session`, rebuilt with `cargo build --release`)
  - the second kernel (`node kernel2/dodona-kernel2.js session`)
  - the reference (`python3 tools/provider_host.py`)
- `cargo test --release` in `kernel/`: 165 passed, 5 ignored.
- `node --test kernel2/test.js`: 95 passed.
- Each probe source was swapped back to the old body in turn (the reference host's probe and the judge's request), and the gap check turned red each time.
- The `jsonschema` 4.26.0 validator was run in a scratch environment. It finds the new request valid and the old one invalid. In that environment, `tools/check_examples.py` gave 41 examples and 0 problems.
- `ruff check` on the changed Python files passed.
- `cargo clippy --locked --all-targets -- -D warnings` passed, with the local toolchain (rustc 1.97.1), not CI's pinned 1.100.0.

## Not verified

- No run on Linux or Windows. CI will run those.
- ESLint on `kernel2` was not run, because its locked install was not present here.
- No planted defect was added for "the probe omits its binding", in either kernel. Adding one changes the planted-defect counts in `README.md` and `spec/CLAIMS.md`. Those counts are the owner's to update, and `tools/check_repo.py` fails until they are.
- The binding value `decisions` is not named by the schema or by any decision record. It is the name the provider guide's `decision.index` example uses. The owner of the session contract should confirm it.

Closes #275

https://claude.ai/code/session_01HynYePcvgUu7XPwCdDLfwQ
