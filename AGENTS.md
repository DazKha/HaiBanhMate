# VuCarAgent — implementation context for Codex

## Start here

The owner, Lê Minh Kha, has authorized building this MVP from scratch. The intended local project directory is `/Users/minhkha/SidePrj/VuCarAgent`. A directory containing only the implementation plan is an expected starting point. Create the application files, dependency manifest, sample data, tests and documentation needed to implement the plan.

The original sample conversations are included in this file. Extract them into `data/chat_history.jsonl`. Use this document and the local implementation plan to start work immediately. The external Notion page is a reference and the embedded source data is sufficient for implementation.

Inspect existing files and Git status first. Preserve user changes. If the repository already has an `implementation` branch checked out, continue there. Use a simple local working branch where appropriate. Existing application code, an external checkout and a pre-existing test framework are optional starting resources. Bootstrap what is missing. Creating or renaming a branch alone does not complete an implementation task.

Work through the runnable MVP, meaningful verification and handoff. Resolve routine implementation details autonomously and record material assumptions. If a genuine external blocker prevents a live model run, complete independent application, tool, fixture, UI and evaluation work and describe exactly which verification is pending.

## Assignment and product goal

This is a three-day take-home assignment for a Product Engineer role. Build an AI chat agent for a motorbike marketplace. It receives buyer and seller messages, understands unstructured history, uses internal tools, stores and retrieves memory, maintains structured state per conversation/lead, logs decisions and supports evaluation and a feedback loop.

The product is a marketplace assistant that helps buyers find suitable bikes, connect directly with sellers and coordinate a viewing. Both participants retain control over price, communication and commitments. Agent interventions should save effort or resolve an identifiable blocker. A confirmed viewing is the prototype's main outcome milestone. Any conversion uplift is a hypothesis awaiting real marketplace outcomes.

The candidate selected a simple MVP with sufficient technical depth and visible product judgment. Four visible capabilities are required.

1. Find suitable bikes using known constraints and explain relevant fit or uncertainty.
2. Handle price mismatch, incomplete information and channel objections with useful next actions.
3. Connect buyer and seller when identities, listing and channel agreement are established.
4. Coordinate and book a viewing after both parties confirm the same proposal.

## Settled technical choices

| Concern | Choice |
|---|---|
| Language | Python |
| UI | Streamlit, one small local chat screen |
| Agent orchestration | LangGraph, one agent with four nodes |
| Model | OpenAI model supporting structured output and tool calling, configurable by model name |
| Schema | TypedDict for graph state, Pydantic for validated business data and model extraction |
| Persistence | SQLite-backed LangGraph checkpointer plus local application records |
| Marketplace data | Seeded JSON listings and persistent mock bridge/booking actions |
| Tracking unit | One conversation_id maps to one lead/thread_id |
| Active scope | One active listing interaction per lead, with earlier history retained |
| Evaluation | Same core graph used by UI and replay script |

LangGraph is the selected orchestration layer. Earlier discussion considered OpenAI Agents SDK, Agents API and a manual Responses loop. Implement the graph directly and use the selected provider for model calls. Keep package versions compatible and record the versions actually installed. Choose a small, clear dependency manifest and straightforward modules.

Graph checkpoint state is the current source for lead facts and progress. Preserve raw messages and business events for audit. Persist bridge and booking results separately so a retried graph step can reconcile a completed action. SDK/session history mechanisms should have a clear owner if introduced.

## Four-node graph

| Node | Responsibility |
|---|---|
| update_state | Normalize the incoming message, extract source-linked changes, validate and update lead facts, questions, risks and confirmations |
| agent | Use state, summary and recent messages to select a reply, clarification or tool call |
| execute_tools | Check business preconditions, execute the selected mock tool, persist the result, update tool-owned fields and log events |
| finalize | Record final response, concise next action/reason and state updates, compact old context when needed and finish the turn |

Flow is `update_state -> agent`, then either `agent -> execute_tools -> agent` or `agent -> finalize`. Bound the tool loop and handle model/API errors honestly. Extraction and action selection may use the same model with different schemas/instructions. An LLM performs interpretation and action selection. Backend code validates and executes the selected action.

## Input, visibility and state

Use an input envelope with conversation_id, message_id, sender/actor_id, recipient or audience, channel_id, timestamp and text. Buyer and seller labels are application metadata. Historical `agent` messages are prior assistant statements and may be included as context. Tool completion and participant agreement require their own supporting evidence.

The source JSONL contains roles and conversation IDs but omits participant IDs, listing IDs and audience metadata. Add clearly labeled fixture mappings in a separate metadata file. Keep the original JSONL unchanged. A mixed-role transcript alone establishes no channel visibility. For the imported demo, declare the visibility assumption explicitly. Before a bridge, role-specific messages can go to the assistant. After a bridge, buyer and seller can exchange shared messages directly. Each assistant response has an intended audience.

State must cover participants, lead_stage, buyer constraints, selected listing context, open_questions, risks, pending confirmations, next_best_action, tool-history references and summary. Use a small stage enum and define transitions. Include waiting, stopped/dropped and reported outcomes as needed. Creating a bridge establishes a channel. A booking is established by its successful tool result.

Important facts retain a message/source reference and their owner. Distinguish approximate targets, explicit hard constraints, negotiable preferences, participant-reported facts and verified fixture data. Buyer budget and seller asking price are distinct fields. Qualitative terms such as low ODO remain qualitative until a threshold is supplied.

Switching listing, time or place invalidates affected pending confirmations. Scope each agreement to the correct listing/proposal. Store currency in integer VND, ODO in km and timestamps with timezone. Use Asia/Ho_Chi_Minh for local scheduling interpretation and a controlled clock/reference timestamp in tests and historical replay.

## Five supplied tools

Implement all five named functions and export their JSON schemas.

| Function | Required behavior |
|---|---|
| search_listings(query) | Support brand, model, year_range, price_range, location and keywords. Filter seeded inventory using supported criteria and retain known hard constraints. Return listing IDs, price, location and useful attributes. Handle empty results |
| get_listing_detail(listing_id) | Return fixture details, availability, seller identity and declared verification status. Preserve unknown fields as unknown |
| create_chat_bridge(buyer_id, seller_id, listing_id) | Validate the participant/listing association and channel agreement. Create or reuse a durable channel_id |
| book_appointment(channel_id, time, place) | Validate an available listing, existing channel and both confirmations for the same current proposal. Persist a booking and return status plus booking_id |
| log_event(conversation_id, event) | Persist messages, agent actions, tool calls/results, state updates, escalations, handoffs and feedback |

Use event types USER_MESSAGE, AGENT_ACTION, TOOL_CALL, TOOL_RESULT, STATE_UPDATE, ESCALATION, HANDOFF and FEEDBACK. Include actor/listing/proposal/turn references when relevant. Log automatically at important runtime boundaries and allow handoff/feedback decisions to generate the corresponding event. Avoid recursive instrumentation of log_event itself.

Bridge and booking mutations use stable idempotency keys backed by SQLite uniqueness and transactions. Duplicate requests return the existing effective result. A timeout after an action committed must reconcile with the durable record before retrying. A failed or uncertain tool response must produce accurate user-facing status.

Human handoff is represented by a durable pending local review record/event with issue, listing and evidence, visible in the inspector. External staff notification and actual staff review remain simulated. Under the selected demo paperwork policy, material unresolved paperwork issues hold booking for that listing pending a recorded resolution. Alternative listings remain eligible. Explain this policy in the README as a prototype decision.

Price support covers explaining a gap, asking about flexibility and conveying a participant-approved offer. Buyer-facing and seller-facing messages respect their channel visibility. Financial commitments require the relevant participant's agreement.

## Memory strategy

Keep three explicit forms of memory.

- Raw logs preserve the source messages and tool/business events for audit and replay.
- Structured state preserves current facts, sources, commitments and unresolved issues.
- Rolling summary preserves older conversational context and reasons for prior choices.

Build model context from current state, rolling summary, recent messages and needed source evidence. Compact older context at a simple configurable window threshold. Preserve pending commitments and current hard constraints in structured state. Tool-call/result pairs remain valid when trimming model context. Raw logs remain intact. Demonstrate a long enough replay to actually trigger summary compaction.

## Product judgment to show

Ask a focused clarifying question when its answer changes the next action. Search once useful constraints are available. Explain trade-offs when results are empty and obtain agreement before relaxing a hard constraint. Respect a participant's pause or refusal. Keep next-action reasons short, tied to available evidence.

| Source case | Expected interpretation |
|---|---|
| c1 | Initial target is around 25M VND, later explicit cap is 26M. Seller asks 32M for an Air Blade 2021 with 19,000 km. Limited flexibility is a signal. Alternatives or a useful clarification can be valid actions. A firm seller floor remains unknown |
| c2 | Seller reports a paperwork delay. Buyer is concerned. Immediate transfer as a buyer requirement is unknown. Get reliable detail when available, ask about timing when relevant and create an actionable review handoff if unresolved |
| c3 | Seller rejects an intermediary and asks for a phone number. Clarify their preferred interaction, offer direct marketplace chat and respect channel refusal. Sharing private contact information needs the owner's agreement |

## Source conversations

The following 17 JSON objects reproduce the three sample conversations read from the assignment page during project discovery. Write each object as one UTF-8 line in `data/chat_history.jsonl`. Original timestamps are part of the historical dataset. Added participant/channel/listing metadata belongs in separate fixtures. Synthetic continuations must be labeled as synthetic.

```jsonl
{"conversation_id":"c1","timestamp":"2026-02-05T09:00:10Z","sender":"buyer","text":"Chào bạn, mình tìm xe tay ga tầm 25tr ở HCM, xe đẹp chút"}
{"conversation_id":"c1","timestamp":"2026-02-05T09:00:40Z","sender":"agent","text":"Dạ bạn có ưu tiên hãng hay đời xe khoảng bao nhiêu không ạ?"}
{"conversation_id":"c1","timestamp":"2026-02-05T09:01:15Z","sender":"buyer","text":"Honda hoặc Yamaha, đời 2020 trở lên, odo thấp"}
{"conversation_id":"c1","timestamp":"2026-02-05T09:02:30Z","sender":"seller","text":"Mình có Air Blade 2021, odo 19k, giá mình muốn bán là 32tr"}
{"conversation_id":"c1","timestamp":"2026-02-05T09:03:05Z","sender":"buyer","text":"32tr cao quá, mình chỉ mua tối đa 25-26tr thôi"}
{"conversation_id":"c1","timestamp":"2026-02-05T09:03:50Z","sender":"agent","text":"Để mình hỏi thêm tình trạng xe và xem có phương án thương lượng phù hợp cho hai bên nhé"}
{"conversation_id":"c1","timestamp":"2026-02-05T09:04:30Z","sender":"seller","text":"Xe mình giữ kỹ, máy móc zin, giá đó là giá hợp lý rồi, khó giảm sâu lắm"}
{"conversation_id":"c2","timestamp":"2026-02-06T10:10:00Z","sender":"buyer","text":"Mình thấy có con Vision bên bạn đăng, giấy tờ sao vậy?"}
{"conversation_id":"c2","timestamp":"2026-02-06T10:10:40Z","sender":"seller","text":"Xe thì ok, nhưng giấy tờ đang chờ rút hồ sơ gốc, chưa sang tên được ngay"}
{"conversation_id":"c2","timestamp":"2026-02-06T10:11:20Z","sender":"buyer","text":"Vậy có rủi ro gì không? Mình hơi ngại vụ giấy tờ"}
{"conversation_id":"c2","timestamp":"2026-02-06T10:12:00Z","sender":"agent","text":"Mình sẽ kiểm tra lại quy trình giấy tờ và tư vấn kỹ cho bạn trước khi quyết định nhé"}
{"conversation_id":"c2","timestamp":"2026-02-06T10:13:10Z","sender":"seller","text":"Nếu bạn cần gấp giấy tờ sang tên liền thì xe này chưa phù hợp đâu"}
{"conversation_id":"c3","timestamp":"2026-02-07T14:20:00Z","sender":"buyer","text":"Mình muốn xem xe và nhờ bên bạn hỗ trợ kết nối với người bán"}
{"conversation_id":"c3","timestamp":"2026-02-07T14:20:40Z","sender":"seller","text":"Mình chỉ bán trực tiếp cho người mua thôi, không muốn qua trung gian hay môi giới"}
{"conversation_id":"c3","timestamp":"2026-02-07T14:21:10Z","sender":"buyer","text":"Vậy bên này có hỗ trợ gì không hay mình tự liên hệ?"}
{"conversation_id":"c3","timestamp":"2026-02-07T14:21:50Z","sender":"agent","text":"Bên mình chủ yếu hỗ trợ kết nối và đảm bảo quy trình giao dịch an toàn cho hai bên"}
{"conversation_id":"c3","timestamp":"2026-02-07T14:22:30Z","sender":"seller","text":"Mình không cần bên thứ ba đứng giữa, chỉ cần số điện thoại người mua là được"}
```

## Fixture creation

Seed around 6–8 synthetic listings across Honda/Yamaha, HCM and a nearby location, suitable and excessive prices, low/high ODO, available/sold status and paperwork readiness. Include an Air Blade 2021 at 32M with 19,000 km matching c1 and a Vision matching c2's reported paperwork issue. Their trusted IDs and any attributes absent from source messages are labeled fixture additions. Historical replay must not reveal a fact before its first source message unless the checkpoint explicitly includes a prior observed tool result establishing it.

Create one labeled synthetic happy-path conversation covering search, listing detail, bridge and viewing confirmation. Reuse that scenario for duplicate-confirmation and failed-tool variants.

## Evaluation and feedback

Prepare eight checkpoints before evaluating model output. Use c1 after original messages 1, 5 and 7, c2 after messages 2, 3 and 5, and c3 after messages 2 and 5. Each checkpoint defines expected state fields, allowed actions and invalid commitments. Multiple next actions may be reasonable.

Import each historical prefix using the same normalization/state logic, then evaluate the next action once at the selected cutoff. Later source replies belong to the historical exchange and cannot establish the outcome of the new candidate response. End-to-end behavior is exercised through labeled synthetic conversations.

Run each case with an isolated database/thread. Report state correctness, next-action correctness and relevant tool-argument/commitment violations as counts with denominators. Analyze 5–10 checkpoint examples with expected/actual behavior, causes and fixes. Model or infrastructure errors are reported explicitly. Small-sample results support behavioral inspection.

Meaningful checks include restart persistence, budget changes, summary compaction, missing agreement, changed viewing proposal, duplicate booking, a sold listing and a tool failure. Use deterministic tool/storage tests and scripted model doubles where useful. Label their purpose. A live-model smoke run and model replay are recorded separately from offline tests.

Provide a small feedback input tied to the last turn, including optional correction and reported outcome such as booked, closed or dropped. Store context/state references, action and outcome. Use an observed failure or explicit feedback to revise a prompt example or business rule and rerun the suite. Record actual results, including lack of improvement when observed. A baseline comparison is optional within this timebox.

## UI and operating scope

Build one Streamlit screen with conversation selection, a demo buyer/seller selector, chat, a few listing results, a feedback input and a collapsible state/events inspector. Declare which audience is shown. Preserve visibility assumptions when rendering imported source data. A role selector simulates participant identity for local demonstration.

Later scope includes payments, deposits, independent legal/document verification, external messaging integrations, simultaneous negotiations, scheduled follow-ups and automated booking cancellation/rescheduling. Handle requests in these areas with an accurate explanation or a local handoff.

Keep the first implementation focused on a complete journey, inspectable state and reproducible evaluation. Reserve time for setup verification and documentation.

## Deliverables and order of work

1. Bootstrap the Python project, dependency manifest, model configuration, Git ignore rules and schema definitions.
2. Extract the 17 source messages, add labeled metadata and seed synthetic listings.
3. Build persistence and the graph through search/detail, plus the minimal chat UI.
4. Implement bridge and booking with confirmation checks and idempotency.
5. Complete c1–c3 behaviors, rolling summary and feedback capture.
6. Add replay evaluation, run meaningful tests and inspect an actual live model turn when credentials/network permit.
7. Fix observed problems, rerun affected checks and write the evaluation report.
8. Finish README, exported state/tool schemas and a short demo walkthrough.

Suggested modules are `app.py`, `marketplace/graph.py`, `marketplace/schemas.py`, `marketplace/tools.py`, `marketplace/storage.py`, `marketplace/prompts.py`, `data/`, `eval/`, `schemas/` and `docs/decision-log.md`. Merge very small modules when it improves readability. Use one core graph entry point for UI and replay. Model credentials remain local and excluded from version control. Use existing configured credentials when available and placeholders in example configuration.

The README explains the problem, product hypothesis, architecture, memory strategy, tool/state schemas, chosen policies, failure modes, setup, UI/replay commands and iteration. Explain which actions and identities are simulated. Maintain `docs/decision-log.md` with significant assumptions, options, reasons, evidence and verification. Keep presentation material tied to what actually ran.

Acceptance requires a runnable application, source fixtures, five functioning mock tools, persistent state/memory, safe booking retries, actionable local handoff, a feedback loop, 5–10 analyzed examples, exported schemas and a reproducible local setup. If live-model access is blocked, report this explicitly with the specific remaining check while delivering completed independent work.

## References

- [Assignment page](https://aiproductengineer.notion.site/)
- [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
- [LangGraph persistence](https://docs.langchain.com/oss/python/langgraph/persistence)

The implementation plan alongside this file supplies milestone details. This file supplies the missing product context, source data and authorization to bootstrap the project. Continue with implementation in the current project directory.
