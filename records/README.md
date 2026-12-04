# Records kept in the repository

`owner.ledger` holds the acts of owners: confirmations that an intent's criteria and gates are what was meant. It is written only by `tools/confirm.py`, run by the owner at a terminal, and committed like any other change, so every entry can be seen before it reaches the protected branch ([decision 0028](../decisions/0028-a-confirmation-is-the-owners-word-graded-like-any-act.md)).

The file does not exist until the first confirmation. Results of checks are not kept here: they come from runs.

## Recording an owner delivery

Run `python3 tools/confirm.py --intent ID --native-request REQUEST --delivered-at SECOND --as-of SECOND --kernel CMD...` at the owner's terminal. The request is the JSON input for native project status. The command displays the confirmed criteria, the proposed entry and its resulting schedule. Type the intent ID to confirm the displayed delivery. The recording compares the reviewed ledger head under the writer lock. Review and commit the owner ledger after recording.

Native status can judge a dated `close-deferred` act in this owner ledger. The act's target includes the confirmed baseline, criterion, selected delivery and observation time. The kernel applies the current separation and fact-source policy. A declared observation is reported as asserted assurance.

For a declared observation, run `python3 tools/confirm.py --intent ID --native-request REQUEST --observation FILE --as-of SECOND --kernel CMD...`. The JSON declaration names `criterion`, `observed_at`, `actor` and `worker`. Both people have an `id` and a `session`. The command previews whether the kernel will accept this observation and asks the owner to type the intent and criterion before writing the act. A policy that requires checked evidence stays open on this declaration.

The terminal previews the effective condition and limit when a retained owner grant revises a dated schedule. The recorded observation binds that grant and the original delivery. The preview and write still require the same owner ledger head.
