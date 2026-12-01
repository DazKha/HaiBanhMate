# Runtime Observation Adapter

Pack v1 is executed through `eval/pack_runner.py` against `marketplace.graph.Runtime.invoke`.
The adapter does not import historical c1/c2/c3 data or add facts to the checkpoint.
Each case and attempt gets its own SQLite file and `conversation_id`; the fixed pack clock is
`2026-12-01T09:00:00+07:00`. Each source `step_id` is passed unchanged as the runtime
`message_id`, each source string is passed unchanged as `text`, and `channel_id` is read from
the current checkpoint immediately before the message is sent.

## Observation mapping

| Pack observation | Runtime source |
|---|---|
| `/state/...` | Raw `Runtime.get_state(conversation_id)` checkpoint dictionary; no renamed state fields |
| `/db/bookings` | `SELECT * FROM bookings WHERE conversation_id=? ORDER BY rowid` |
| `/db/bridges` | `SELECT * FROM bridges WHERE conversation_id=? ORDER BY rowid` |
| `/db/offers` | `SELECT * FROM offers WHERE conversation_id=? ORDER BY rowid` |
| `/db/handoffs` | `SELECT * FROM handoffs WHERE conversation_id=? ORDER BY rowid` |
| `/memory/raw_sources/<message_id>` | `{retrievable: bool, message: Storage.message_by_id(...)}` for source references found in raw state |
| Tool attempts | Every `TOOL_CALL` event, including failed or blocked attempts |
| Runtime events | Complete ordered result from `Storage.events(conversation_id)` |
| Response | `state.last_response` after the turn |

The production `SemanticUpdate` has no `deferred` consent enum. Its `deferred` extraction
status is persisted by `Runtime` as consent status `pending`; the adapter reports the raw
production value exactly as required by the pack. Fixture ownership is established only by
`Runtime`'s trusted role context and the selected fixture listing. The observed channel is
never fabricated. The role strings in the frozen scenario identify the local demo actor.

Temporal checks are separate from `oracle.py` local pointer checks:

- P0-06 compares captured proposal IDs and confirmation source IDs across m5, m6 and m7.
- P1-09 checks that the active checkpoint channel matches the new listing and retains current
  listing-scoped consents. The old bridge row can remain durable and is shown as evidence.

The auxiliary `db.confirmations`, `db.proposals`, and `db.consents` collections are actual
conversation-scoped SQL reads added to support the pack's temporal checks; they do not alter
the production state or local oracle assertion paths.

`restart_runtime` closes the active `Runtime` and SQLite connections, then reopens the same
database and checkpoint thread. P0-08 sets `MEMORY_RECENT_WINDOW=4` for the case. The offline
P1-10 fault scenario uses window 3 so a real compaction occurs after the fault is armed and a
later transcript message can exercise recovery; this harness-only threshold is recorded in
the case evidence. Successful
summary calls are counted by wrapping the actual configured model's `compact_summary` method;
P1-10's fault injection raises once at that method boundary and records later recovery calls.

The prior `marketplace` state and tool schemas need no spec migration. `validate_pack.py`
reported a valid frozen schema, matching fixture digest, and successful oracle edge checks.
The pack's source commit is `bef07e6a27068970cc5df2ad92ae916438db629b`; this checkout is
`3d6391e6f549963785cb0858ce056ab27501d10b`. The frozen listing fixture digest is identical,
so no listing or price was retargeted.
