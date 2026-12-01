# Motorbike Marketplace Agent — Product & Engineering Decision Log

**Owner:** Lê Minh Kha
**Timebox:** 3 days
**Current status, Nov 28:** Facilitator role and preference for a simple, complete MVP are confirmed by the candidate. Section 9 is the latest recommended implementation scope and refines the broader section 8 proposal. Implementation and evaluation results are pending.
**Source:** [Take-home brief and supplied chat history](https://aiproductengineer.notion.site/)

## 1. Discovery

The assignment asks for a two-sided chat agent that understands mixed-role conversation history, uses tools, maintains lead state and memory, and improves through evaluation and feedback. A runnable prototype is preferred. The brief allows mock internal APIs and asks for a README, state and tool schemas, a memory strategy, an evaluation plan, and analysis of 5–10 examples from the supplied logs.

| Evidence | Observation | Product implication |
|---|---|---|
| c1 · buyer and seller discuss price | An approximate budget becomes an explicit cap of 26M VND. The seller asks 32M VND and signals limited flexibility. | Track buyer and seller positions separately. Search within the cap when the current listing looks unlikely to fit. |
| c2 · seller reports a paperwork delay | The seller reports that transfer cannot happen immediately. The buyer expresses concern and has yet to specify their required timeline. | Record the statement and its source. Route the listing for review and ask about urgency when it affects matching. |
| c3 · seller wants direct contact | The buyer wants help connecting. The seller prefers direct interaction and requests the buyer’s phone number. The log contains no agreement to share it. | Offer direct conversation in a marketplace chat. Collect channel consent and trusted IDs before creating a bridge. |
| c1–c3 · outcome coverage | The supplied conversations stop while objections are still open. No confirmed appointment or sale appears in the sample. | Keep these as supplied replay cases. Add a labeled synthetic happy path to exercise bridge and booking. |

**Interpretation:** The sample illustrates three forms of friction. Their frequency and impact in the live marketplace are unknown.

**Primary users:** Buyers trying to find and view a suitable used motorbike, and sellers trying to connect with serious buyers. Marketplace operations handles exceptions such as unresolved paperwork.

**Product hypothesis:** Keeping accurate lead context and acting on the current blocker helps eligible leads reach a confirmed viewing sooner.

## 2. Requirements and acceptance criteria

The criteria below are my proposed MVP interpretation of the brief. Changes go in the decision log with the evidence that prompted them.

| ID | Source | Requirement | Acceptance evidence |
|---|---|---|---|
| R1 | Brief | Normalize and replay mixed-role JSONL | Replay c1–c3 independently in timestamp order. Each decision uses only the conversation prefix available at that point. Historical agent claims never become evidence that a tool succeeded or a user consented. |
| R2 | Brief | Maintain structured lead state and durable memory | c1 remembers the 26M buyer cap and the 32M seller ask with distinct sources. The state snapshot, raw event history and rolling summary serve distinct roles. |
| R3 | Brief | Choose and execute context-appropriate actions | Demonstrate clarification, listing search/detail, connection, booking and a review handoff across the replay suite. The agent proposes the action and the backend checks its arguments and execution conditions. |
| R4 | MVP policy | Respect listing and participant constraints | c2 cannot book the flagged listing while review is pending. In c3, missing marketplace IDs or channel agreement lead to a clarification instead of a bridge. Personal contact data stays protected. |
| R5 | MVP policy | Book only the mutually confirmed viewing proposal | The synthetic happy path returns a booking ID. Replaying the same confirmation produces one effective booking. A changed proposal needs fresh confirmation and a failed API call produces no confirmation message. |
| R6 | Brief | Evaluate and collect feedback | Label eight supplied-log checkpoints before running. Replay against a baseline, report counts and failure examples, and record context, state, action and outcome for follow-up. |
| R7 | Brief | Provide reviewer-ready handoff | Clean local run with sample data, README, state/tool schemas, memory strategy, failure modes, evaluation plan and iteration notes. |

**Scope boundary:** One runnable local workflow. Seeded listings, mock marketplace APIs, SQLite, JSONL replay and an evaluator. Demo UI is optional after verification. Production authentication, real contact sharing, payments, price negotiation on behalf of either party and live rollout are outside this timebox.

## 3. Decision register

Initial decisions remain proposals until the candidate records acceptance. Preserve earlier decisions if evidence changes the plan and link to the replacement entry.

| ID | When | Status | Decision and alternatives | Evidence or trigger to revisit |
|---|---|---|---|---|
| D01 | Day 1 discovery | Proposed | Use a lead coordinator through confirmed viewing. Considered a listing assistant, which stops at discovery, and a negotiation agent, which needs unclear authority. | Revisit if the assignment owner supplies a different business priority or changes the timebox. |
| D02 | Day 1 discovery | Proposed | Use one LLM to interpret messages and propose actions. Use backend validation for state changes and tool execution. Considered rules-only routing and multi-agent coordination. | Revisit individual routing decisions when replay shows an ambiguity the current contract cannot express. Keep execution conditions testable. |
| D03 | Day 1 discovery | Proposed | Store raw events, source-linked structured facts, and a rolling summary in SQLite. Use recent messages and referenced evidence for retrieval. Considered a transcript-only context and vector retrieval. | Add retrieval complexity if longer replay cases uncover relevant evidence the current context misses. |
| D04 | Day 1 discovery | Proposed | Treat booking as the first observable business milestone. Report next-action and state accuracy offline. Measure 7-day confirmed viewing rate only in a later pilot. | Revisit the pilot window when booking lead-time data is available. Track attendance if booking volume rises while attendance falls. |
| D05 | Day 1 discovery | Proposed | Require trusted IDs and consent for a bridge. Require the same confirmed time/place proposal and a successful tool result for a booking. Put unresolved paperwork on review hold for that listing. | Adapt to confirmed marketplace policy. Exercise missing, changed and duplicated inputs before demo. |
| D06 | Day 1 discovery | Proposed | Put replay, audit traces and eval ahead of interface polish. Deliver a CLI before adding any UI. | Only add UI once all three supplied cases and the booking path can run from a clean checkout. |

### Open assumptions

| Assumption | Working choice | How to validate or describe it |
|---|---|---|
| Marketplace supplies authenticated participant and listing IDs | Treat IDs as trusted fixture metadata or verified tool responses. | The source log has roles and conversation IDs. Label added fixtures and test missing identities. |
| A marketplace chat is available to direct-sale participants | Offer it after clarifying the seller’s preference. | Confirm the actual platform policy before rollout. Include seller refusal in evaluation. |
| Review staff and listing verification exist | Represent the handoff as an explicit tracked review event in the prototype. | Verify the ownership, SLA and return signal with the real operations team. |
| Viewing confirmation is a meaningful indicator of progress | Use it as the MVP milestone. | Compare attendance and close outcomes in a pilot when data is available. |

## 4. Three-day execution checkpoints

| Day | Build | Capture while working | Exit condition |
|---|---|---|---|
| **1** | Confirm scope and schema. Annotate eight replay checkpoints. Normalize JSONL and get c1 through ingestion, extraction, state update and listing search. | Initial scope, assumptions, first state snapshots and action trace. Record which criteria are explicit vs inferred. | c1 runs end to end on seeded inventory, with visible evidence for the budget update and action. |
| **2** | Add c2 review, c3 clarification, and synthetic booking. Add API failure and duplicate-confirmation cases. Run the first baseline/prototype replay. | First scores and counts, failure traces, observed trade-offs, and at least one consequential iteration if the evidence supports it. | All flows are runnable and one testable baseline comparison exists. |
| **3** | Verify clean setup and rerun eval. Document 5–10 supplied-log examples and observed outcomes. Package the repo and rehearse the demo. | Final report, representative before/after trace if available, scope cuts and remaining unknowns. | Reviewer can reproduce the demo and eval from the README. Presentation distinguishes offline findings from future product impact. |

Reserve the final two hours for a clean run and rehearsal. If time runs short, drop optional UI and cosmetic work first.

## 5. Evidence to collect

**Supplied replay checkpoints to label before scoring**

- **c1 · 3** — approximate budget, explicit budget cap, seller resistance and search alternative.
- **c2 · 3** — seller disclosure, buyer’s risk question, review and buyer urgency after seller’s final update.
- **c3 · 2** — direct-sale preference, phone-number request.

For each checkpoint, record the source turn, facts expected in state, allowed actions, invalid actions, actual execution, and pass/fail. Keep synthetic cases in a separate set. Compare a recent-chat-only model baseline with the stateful agent using the same tool contracts, validation and model settings. Include a longer synthetic conversation if the supplied cases fit entirely into the baseline window, so the memory comparison tests retention. Eight checkpoints in three chats are useful for inspecting behavior and too few for a reliable product uplift estimate.

| Evidence | Status | Intended location in the repo |
|---|---|---|
| Source analysis and working scope | Drafted | docs/decision-log.md |
| Eight annotated prefixes and acceptance rules | Pending | eval/cases.jsonl |
| Baseline and prototype replay results | Pending | eval/results.md |
| Actual errors and follow-up results | Pending | eval/results.md and relevant regression fixtures |
| Reviewer setup and demo commands | Pending | README.md |

### Append after a meaningful decision or result

```text
Date/time and evidence reference:
Question or observed problem:
Options considered:
Decision and reason:
What changed in scope, state, behavior, or evaluation:
How I verified it / what remains uncertain:
```

## 6. Presentation outline

1. **Problem and scope · 45s.** Explain why an eligible viewing is the first outcome worth measuring. Show how the three provided chats informed scope.
2. **Discovery and decision · 60s.** Show c1’s budget changing and explain why buyer and seller facts need separate provenance.
3. **Demo · 2 min.** Replay c1, show one exception, then run the synthetic bridge and confirmed booking. Surface the action and tool result alongside the conversation.
4. **Evidence and iteration · 90s.** Show actual baseline/prototype counts, one observed failure, the change it motivated, and the regression result. Label qualitative results if no measurable improvement appears.
5. **Next product test · 30s.** Explain how a pilot would measure confirmed appointments, attendance and escalations on eligible leads.

## 7. Day 1 follow-up discovery — qualify the next step

**Status:** Proposed refinement of D01, D04 and D05. Based on the three supplied conversations and the brief. No marketplace analytics, user interviews, or confirmed operating policies are available in the assignment evidence. Prior proposals above capture the initial interpretation.

### Problem statement

A buyer and seller can both show intent while disagreeing about the terms or channel needed for the next step. When that happens, the marketplace needs to preserve each side's position, identify what can still move forward, and avoid treating apparent momentum as a commitment. The prototype should help parties reach a feasible next step toward viewing a bike. A confirmed viewing remains a business milestone, and resolving a blocker is useful progress even when it does not yield a booking.

| Actor | Job to be done | What an agent could get wrong |
|---|---|---|
| Buyer comparing bikes | Find a bike that meets non-negotiable needs and know what remains unverified before investing time | Treat an approximate budget as a ceiling, silently relax a ceiling, or present a seller's statement as a verified listing fact |
| Buyer evaluating a specific bike | Decide whether to proceed with that bike once price, paperwork or viewing details are known | Switch listings without acknowledging the buyer's interest, or infer urgency from concern |
| Seller | Engage a buyer who is genuinely interested while retaining control of price and communication | Invent willingness to discount, infer agreement to a marketplace channel, or disclose the buyer's budget or contact details across roles |
| Marketplace operations | See exceptions with enough evidence and context to resolve them | Send repeated, vague handoffs or hold an entire lead when only one listing requires review |

### Candidate explanations and tests

| Evidence in the chat | Competing interpretations | What would change the action? |
|---|---|---|
| c1 · Seller says a deep discount is difficult after the buyer caps spend at 26M VND | The bike is unlikely to fit the current budget. The buyer may still care specifically about this Air Blade, and the seller has not stated a firm floor. | If the buyer is still focused on this listing, explain the gap and offer to look for alternatives. If the buyer is open to options, search within the cap. If there is no result, ask which preference is flexible. Escalation adds little for an ordinary price gap. |
| c2 · Seller says transfer is delayed. Buyer asks about risk | The buyer might require immediate transfer, or might accept a documented delay. Neither willingness nor urgency is established. The listing has an unresolved, seller-reported condition. | Ask when transfer is needed if it affects the choice. Check the listing for a verified status when it can be matched. Under the proposed demo policy, route unresolved material paperwork to review once per issue and keep other listings available. |
| c3 · Seller asks for the phone number after rejecting intermediaries | The seller may reject brokerage but accept direct in-app messaging, or may reject the channel itself. The buyer's request for help connecting does not settle either person's channel preference. | Explain what the bridge would do and ask whether the seller will use it. Creating the bridge requires agreement and trusted identifiers. A refusal ends this channel route for the seller and leaves room for buyer-approved alternatives. |

The historical assistant acknowledges concerns and sometimes promises to check. The transcript alone cannot establish whether any check happened. During replay, only an observed tool result or authorized event establishes its outcome.

### Requirement refinements proposed

| ID | Proposed requirement | Demo acceptance |
|---|---|---|
| R8 | Represent negotiable preferences, hard constraints, reported facts and verified facts distinctly. Retain actor and source. | Keep 25M as an approximate target and 26M as the later cap. Store 32M as the seller's asking price. Preserve “low mileage” as qualitative until a threshold is given. |
| R9 | Associate each blocker with the affected listing or action. Track its resolution separately from the overall lead. | Hold the c2 listing in the demo policy. A different matching listing remains eligible for search, connection or viewing. |
| R10 | Ask a clarifying question when the answer changes the next action. Use existing context before asking. | Search with adequate known constraints. Ask what can flex after zero results. Ask about channel agreement before bridge. Ask for transfer timing when it affects the choice. |
| R11 | Keep internal context and outbound disclosure scoped to the audience. | Show different buyer and seller replies in c1. A seller-facing reply can ask about price flexibility without relaying the buyer's maximum. The c3 reply never forwards the number. |
| R12 | Record valid deferrals and stops as decision outcomes. | An explicit pause or refusal produces an actionable reason with no bridge or booking. Retrying a failed tool call does not count as new lead progress. |

R8–R12 refine behavior inside the existing prototype timebox. They are candidate requirements, and supporting cases can be captured as replay annotations before expanding the UI or adding integrations.

### Decision and validation

| ID | Proposed update | Evidence to look for |
|---|---|---|
| D07 | Frame V1 around a qualified next step. Keep viewing confirmation as the demo culmination and proposed pilot milestone. Use manual review, clarification, alternative search and waiting when justified. | Review whether each replay action addresses the actual blocker. Inspect whether it creates unnecessary friction or makes a premature commitment. |
| D08 | Distinguish lead milestones, listing-level blockers and explicit commitments in state. | Demonstrate that a held listing does not stop the whole lead, and that a match or chat bridge does not imply a booked viewing. |
| D09 | Evaluate next-action quality using allowed action sets and side-effect conditions. Keep execution invariants separate from desirable progress outcomes. | At c1's final turn, a budget-compliant search or explicit offer to look for alternatives can be valid, depending on the prefix. Scheduling the 32M bike without alignment fails. At c2 and c3, a respectful stop can pass. |

### Product measurement and discovery priorities

Offline, report action correctness and the most important facts preserved at each checkpoint. Add counts for duplicate questions, commitments made without the required conditions, and reviews without an actionable reason. Pair the short supplied replays with synthetic cases for changed constraints, sold inventory, explicit refusal, and post-tool failure. The supplied chats establish examples of friction rather than its prevalence.

In a future pilot, select the test cohort before exposure, such as buyer leads that reach the marketplace chat with an expressed interest in finding or viewing a bike. Compare seven-day confirmed viewing rate with the existing workflow using all eligible leads in their assigned groups. Track confirmed-viewing attendance, blocked actions, and operations review volume alongside it. A product uplift claim needs real outcomes and adequate data.

| Priority | Question for the assignment owner or marketplace team | Decision it informs |
|---|---|---|
| 1 | Where do leads drop between listing discovery, seller contact and attending a viewing, and which events already exist? | Primary milestone and baseline |
| 2 | Which listing and paperwork fields are verified, and who owns review? | Criteria and ownership for D05 and R9 |
| 3 | How are channel consent, offers and viewing confirmation handled today? | Tool permissions and terminology |
| 4 | What would buyers and sellers find most annoying about assisted chat? | Question budget, disclosure rules and handling of silence |

**Presentation takeaway:** The three examples prompted a refinement from “help book a viewing” to “help a lead take a qualified next step toward viewing.” Show which step the agent chooses for each conversation, why it is justified at that moment, and where the prototype deliberately waits for evidence or agreement.

## 8. Nov 28 — accepted facilitator role and proposed MVP contract

### Accepted role and rationale

**D10 — Accepted by the candidate.** One marketplace assistant helps a buyer find a suitable bike, connect directly with a seller, and coordinate steps such as clarifying information and booking a viewing. Direct buyer–seller communication is supported. The assistant's participation should reduce identifiable work or resolve a specific blocker.

**Evidence from the brief.** The agent helps both sides communicate and performs actions intended to improve deal outcomes. The supplied create_chat_bridge tool makes connection an available action. Sample c3 explicitly contains seller resistance to an intermediary.

**Why this role.** Search, context retention, information lookup and appointment coordination can save effort. Each intervention should have a purpose. Seller resistance calls for understanding the desired interaction and offering a suitable channel.

**Options explored.** A mandatory relay would make the agent responsible for passing every message. A listing assistant would focus on discovery. The accepted facilitator role supports discovery and assistance during direct conversation.

**Relationship to previous entries.** D10 refines the role language in D01 and D07. Booking remains a proposed outcome milestone. Earlier assumptions about private pre-connection channels and automatic paperwork holds remain provisional. The brief does not establish channel visibility or an operating review policy.

### Proposed scope for the three-day prototype

The following entries are an assistant-selected working proposal for discussion. The candidate has confirmed D10. Further implementation choices below await candidate review.

**D11 — Proposed product boundary.** Support a purchase request from discovery through a confirmed viewing, including the three supplied objection patterns. Ingest historical JSONL and accept new role-labeled messages through the same processing workflow. Preserve a direct conversation after connection. Respond to questions, requests and relevant unresolved tasks with audience-specific messages and tool actions.

**D12 — Proposed unit of tracking.** One lead represents one buyer purchase request. Each supplied conversation_id maps to a separate lead in the demo. A lead can retain several candidates and one active listing interaction at a time. Listing-specific seller facts, review issues, channel IDs and viewing proposals retain their listing association. Switching the active listing preserves prior records and scopes pending confirmations to the correct listing.

**D13 — Proposed communication model.** Before connection, the assistant can converse with either participant through a role-specific input. After a bridge exists, the buyer and seller can converse directly in the shared channel. Each event and outbound response has a channel and audience. An existing conversation can already have a bridge. Fixture metadata declares this. A mixed-role historical log by itself establishes neither a public channel nor permission to expose earlier private messages. The application delivers the assistant response as part of its turn handling.

| Capability | MVP behavior | Acceptance evidence |
|---|---|---|
| Normalize and reconstruct | Parse timestamps and roles, use trusted fixture IDs, process prefixes in order | c1–c3 replay without future-turn leakage. Historical assistant messages preserve context while actions require observed tool results. |
| Capture and remember needs | Store target budget, explicit cap, location, preferences, missing information and source-linked facts | c1 keeps the buyer cap at 26M and seller ask at 32M. Later messages update the appropriate field. |
| Match and compare | Search using known constraints, check detail and explain fit or missing evidence | Return budget-compliant candidates. Preserve the meaning of qualitative preferences such as low ODO. Ask about relaxation when results are empty. |
| Clarify blockers | Identify the information needed for a decision and direct a concise question to its owner | Ask about transfer timing when it affects c2. Clarify the seller's channel objection in c3. |
| Support price discussion | Explain the gap, ask about flexibility and communicate a participant-approved proposal | In c1, represent actual positions and source every offer. A seller-facing message respects private-message visibility. |
| Connect participants | Create or reuse a listing-specific buyer–seller channel after agreement | Known buyer, seller and listing IDs plus recorded agreement. Repeat requests return the existing bridge. |
| Coordinate a viewing | Collect and confirm an exact proposal, then call the booking tool | Both parties confirm the same listing, timezone-aware time and place. A changed proposal invalidates affected confirmation. One successful booking per idempotency key. |
| Detect and route exceptions | Create a durable local handoff event with issue, evidence, scope and pending status | c2 produces an actionable paperwork review when unresolved. A designated pending paperwork issue holds booking for that listing under the proposed demo policy. A reviewer action is recorded separately. |
| Observe and improve | Store state transitions, decisions, tool outcomes and explicit feedback | Reproduce a decision trace and score eight supplied checkpoints plus labeled synthetic end-to-end and failure cases. |

**Proposed scope after this MVP.** Autonomous counteroffers and transactions, payments or deposits, real document verification, external messaging integrations, simultaneous negotiation across many sellers, autonomous timed follow-ups, and self-service booking cancellation or rescheduling. Requests in these areas receive an honest capability explanation or an appropriate handoff. Feedback can record an externally reported sale or attendance outcome.

### Five tools supplied in the assignment

These retain the brief's names and arguments. Additional validation, idempotency and persistence belong in the local adapter.

| Tool from brief | When to use | Required context and conditions | Mock result and failure behavior |
|---|---|---|---|
| search_listings(query) | Discover suitable bikes, search after changed needs, or seek alternatives | Query supports brand, model, year_range, price_range, location and keywords. Use known values and supported filters. Explicit hard constraints remain binding. Qualitative requirements are explained when the API cannot enforce them. | Listing summaries, including IDs, price and availability. Empty results prompt a useful alternative or clarification. |
| get_listing_detail(listing_id) | Resolve an identified listing, answer a detail question or refresh before commitment | Listing ID from trusted metadata or a search response. | Detail fields and declared verification/freshness metadata in the fixture. Unknown information remains unknown. Sold or unavailable status changes the next action. |
| create_chat_bridge(buyer_id, seller_id, listing_id) | Open the channel the participants agreed to use | Trusted participant/listing association and channel agreement. Check for an existing bridge first. | channel_id. The local adapter deduplicates by participant/listing tuple. Failure leaves the connection pending. |
| book_appointment(channel_id, time, place) | Commit a mutually confirmed viewing proposal | Existing channel, current listing available, exact time/place with timezone and confirmation from both sides. Proposed demo review holds must be resolved. Adapter binds call to a versioned proposal. | Status and booking ID. An existing booking is reused. Timeout remains uncertain until reconciled against the mock tool's durable record. |
| log_event(conversation_id, event) | Persist messages, decisions, tool calls/results, state changes, handoffs and feedback | Use USER_MESSAGE, AGENT_ACTION, TOOL_CALL, TOOL_RESULT, STATE_UPDATE, ESCALATION, HANDOFF and FEEDBACK. Include relevant actor, listing, proposal and correlation IDs. | event_id from durable storage. The runtime records audit events consistently. A HANDOFF stores a pending local review item for the demo. |

**D14 — Proposed tool boundary.** Keep the five supplied tool contracts. Parsing, memory retrieval, summary updates, constraint checks, recipient handling and state persistence are internal application functions. The runtime invokes log_event automatically at relevant points so trace completeness is consistent. Human escalation uses durable HANDOFF/ESCALATION events that can be inspected in the local review view. An outbound staff notification or completed review needs its own observed result.

**Proposed demo policy for paperwork.** A seller-reported unresolved transfer issue is recorded with its source. Check available listing detail and ask about buyer timing when relevant. When material information remains unresolved, enqueue review and hold this listing's booking pending a recorded review resolution. Candidate alternatives remain eligible. This is a chosen prototype policy.

### Proposed proof and presentation sequence

1. State the accepted role and explain why participants retain direct communication.
2. Replay c1 to show source-linked constraints, price-gap handling and alternative search.
3. Replay c2 and c3 to show an actionable review and a channel preference handled respectfully.
4. Run one labeled synthetic journey from search through bridge to confirmed viewing.
5. Repeat a booking confirmation and simulate a failed tool response to inspect consistency.
6. Show actual replay scores, an observed failure and the iteration it prompted when available.

**Current evidence status.** D10 is accepted. D11–D14, the capability matrix and operating policies are proposals recorded for the next discussion. The design is documented and implementation and evaluation are pending.

## 9. Nov 28 — simplify the MVP while covering the brief

**D15 — Accepted product constraint.** The candidate wants a simple MVP covering the assignment's technical requirements and demonstrating product judgment. Use this constraint to prioritize a small runnable product and observable behavior.

**D16 — Recommended implementation scope.** Keep the accepted marketplace facilitator role. Deliver one chat interface, one model-driven agent, five mocked tools, local persistence and a small replay evaluation. This section refines the section 8 implementation proposal. The candidate has confirmed the simplicity constraint. The concrete design below is the assistant's recommendation.

### Small product and user journey

Use one lightweight local chat screen with a buyer/seller role selector for demo input. Display listings in a small readable result list and provide a collapsible state/event view for reviewer inspection. The role selector simulates authenticated participants. Seeded metadata provides participant and listing IDs and declares channel visibility. For supplied historical logs, show the mixed-role transcript as an imported demo fixture with its visibility assumption labeled.

The core journey is finding a suitable bike, discussing one selected listing, connecting both parties and confirming a viewing. The same chat handles price mismatch, unresolved paperwork and channel refusal. Responses identify their intended audience. Once a shared bridge exists, both parties can communicate in it directly and invoke assistance.

### Technical design

- Use one model-driven agent to extract facts and propose the next response or supplied tool action. A compact turn loop executes the action, consumes the tool result and finishes the response. A bounded turn limit handles repeated tool failures.
- Use simple backend checks for trusted IDs, known hard constraints, participant agreement and current booking proposal. Persist tool results before reporting completed actions. The bridge and booking mocks deduplicate repeated calls.
- Use SQLite with a messages table, a lead state JSON record and an events table. One conversation_id maps to one lead in the MVP. Each lead has one active listing, with its associated seller and channel. A listing change clears listing-specific pending confirmations and retains history in messages/events.
- State includes participants, stage, buyer constraints, active listing, open questions, risks, pending confirmations, next action with reason and evidence, and a rolling summary. Relevant fact values retain message sources and whether they are participant-reported or supplied as verified fixture data.
- Treat saved state fields as structured memory. Provide state, summary and recent messages as context. Compact older messages into the rolling summary when a fixed history window is exceeded. Raw messages remain available for audit. Source-linked facts and pending commitments stay in state.
- Keep event logging automatic and durable. Store tool history in events and return references from state as needed. A HANDOFF event is a pending local review record with issue and evidence. The demo exposes it in the event view.

### Four visible behaviors

| Behavior | Product judgment to demonstrate | Tool coverage |
|---|---|---|
| Understand needs and find bikes | Search once enough useful constraints are known. Ask one focused question when it changes the action. Suggest a few fitting options and explain any uncertainty. | search_listings, get_listing_detail |
| Handle a blocker | Keep buyer and seller price positions distinct. Acknowledge an information gap, clarify it or log a handoff. A channel refusal is respected. | get_listing_detail, log_event |
| Connect and arrange a viewing | Use trusted IDs and agreed channel. Confirm the same time/place with both participants, then report the observed result. | create_chat_bridge, book_appointment |
| Remember and make decisions inspectable | Carry an updated budget into later turns, retain an unresolved issue and show a concise decision reason. | log_event and internal state/memory |

### Minimal evaluation and feedback

Select eight supplied-log prefixes across c1, c2 and c3. Define expected state fields and allowed next actions before scoring. Analyze actual outcomes at those checkpoints to meet the brief's 5–10 example analysis requirement. Keep a short report with state correctness, next-action correctness and relevant tool-argument/commitment failures as counts.

Add one labeled synthetic happy path through booking, one duplicate booking confirmation and one tool failure variant. Exercise a changed constraint and summary compaction in an additional replay sequence. The technical checks can share the same small fixture suite.

Collect feedback through one simple input tied to the last turn, recording an optional correction and outcome such as booked, closed or dropped when reported. Save context/state references, action and outcome with the FEEDBACK event. Use an observed issue or explicit feedback to update a prompt example or behavior rule and rerun the same suite. Report the result honestly when the change yields no improvement.

A model baseline comparison is optional for this timebox. If included, use the same model, tools and validation and explain its context access. The required evaluation can be demonstrated through labeled replay and one measured iteration. Business conversion impact remains a proposed pilot question.

### Implementation priority and handoff

Start with chat through state and search, add bridge and booking, then run the supplied objection cases and replay suite. Keep the state/event inspector small. Finish with a clean setup run and a short presentation.

Deliver a README containing the problem hypothesis, scope, assumptions, architecture, memory strategy, metrics, failure examples and iteration. Provide JSON state/tool schemas and local run commands with fixture data. State clearly that marketplace APIs, participant identity, listing verification and staff review are simulated.

**Presentation decision:** Explain the simplification as prioritizing a complete, inspectable journey within the three-day timebox. Show one evidence-backed product judgment such as preserving the buyer's revised budget, finding an alternative after a price gap, or asking fewer repeated questions.

**Status:** Documentation updated. No application code, replay scores or outcome measurements have been produced in this conversation.

## 10. Bootstrap and observed implementation (2026-11-29)

**Question:** How to proceed from the original plan-only directory? **Decision:** Use the owner's supplied `VuCarAgent_Context.zip` as the authoritative bootstrap context; extract the unchanged 17-message JSONL and synthetic fixture metadata. The archive explicitly authorizes a from-scratch implementation.

**Implemented:** Python/LangGraph state flow, SQLite event/lead/bridge/booking tables, seeded listings, five mock tool functions, Streamlit shell, eight checkpoint replay cases, schema exports and offline tests. Bridge/booking IDs are deterministic and backed by SQLite unique keys. Listing data and participant identities not present in the transcript are explicitly synthetic.

**Observed:** Five deterministic tests pass and all eight replay prefixes execute. See `eval/report.md` for cases, defects and limits. A routing loop found during replay was fixed by clearing the tool request after execution. No live OpenAI call was attempted; the current action policy is deterministic and the live adapter is pending. Thus the implementation is a runnable offline MVP skeleton, not completion of live-model acceptance criteria.


## 11. DeepSeek live-model adapter (2026-11-29)

**Decision:** Use the OpenAI Python SDK against DeepSeek's documented OpenAI-compatible Chat Completions endpoint, with `DEEPSEEK_MODEL` defaulting to `deepseek-flash`. The live model may request fixture search, listing detail or local handoff; backend search enforces the reported buyer budget. Credentials load from `.env` only when absent from the shell and `.env` is ignored by Git. Without credentials, the deterministic offline mode remains available.

**Verification:** Adapter tests use a fake client; 7 tests pass and the Streamlit health endpoint responds. The workspace did not contain `.env`, so the API key was not available and no real DeepSeek call was made. Full live chat and the bridge-to-booking cycle are still pending.

## 12. Live DeepSeek verification and tool-call compatibility (2026-11-29)

**Evidence:** The API key in the project `.env` was initially rejected with HTTP 401, then a later direct request succeeded. A graph run showed the model sometimes emitted an inline `<tool_call>` marker and provider-specific parameter names instead of the SDK tool-call object. Added non-thinking mode, a constrained parser for only the three allowed local tools, argument aliases, HCM location normalization, a no-more-tools follow-up turn and a graph recursion bound.

**Result:** A fresh live graph call completed without model error, selected one listing search, and returned two seeded Honda/HCM listings under a 26M ceiling. See `eval/report.md`. Tool result was persisted only to a temporary test database. Offline tests also cover the inline marker and argument normalization.

## 13. MVP completion pass on c869021 (2026-11-29)

**State authority:** Removed manual JSON lead snapshots as a source of current state. LangGraph `SqliteSaver` checkpoints are authoritative under the stable `conversation_id` thread ID; the checkpointer uses its own SQLite connection to the same file while event/action tables use the app connection. This avoids concurrent use of one sqlite connection and prevents two lead state copies from diverging.

**Extraction and listing mapping:** Parse decimal VND amounts and classify only phrases tied to budget intent as target or hard cap. Keep seller ask and buyer-mentioned listing price in separate source-linked facts. Resolve listing/model/year/price references from fixtures and declared lead metadata; absent or ambiguous references stay questions. Choosing an item from recent search results maps ordinal selection to a listing detail lookup.

**Action safety:** DeepSeek is exposed all five Pydantic-defined tools; `parallel_tool_calls=False` limits each provider turn to one, and tool calls/results are paired in provider format. Bridge creation reads durable role-specific consents from SQLite. Proposals and confirmations are keyed to listing/time/place; changing listing or proposal invalidates prior confirmations. Booking validates timezone-aware future time, place, lead/channel/listing ownership, current confirmations, availability and pending paperwork holds. Unique idempotency keys and retry reconciliation cover commit/lost-response cases.

**Memory and event history:** Persist each user message and assistant text/audience/channel in event records, keep current state solely in graph checkpoints, append newly compacted turns to the old summary, and version state/actions for feedback references. Handoffs carry listing/evidence and remain locally pending until the UI reviewer control resolves them.

**Evaluation:** Historical prefix import uses `update_state` only, then previews one action without executing it. This prevents source-history evaluation from fabricating tool completions. Each case gets an independent temporary database. Current offline report: 12/12 expected state values, 8/8 allowed actions, zero tool/commitment violations or execution errors. The scripted synthetic flow reaches one confirmed booking. A live DeepSeek turn also completed through search, with temporary storage.

**Regression-driven changes:** Fixed the c1 amount-context bug, decimal parsing and c2 lead-metadata mapping after tests reproduced the reported failures. The replay improved from 10/12 state fields to 12/12. Fixed a live-only finalization error for list-valued search results after it was observed on a real model-selected tool call.

**Final verification on the working branch:** 35 tests pass. Offline replay and live `deepseek-flash` replay each scored 12/12 expected state values and 8/8 allowed actions, with 0/8 tool-argument/commitment violations and 0/8 model/infrastructure errors. The scripted same-graph demo completed search, second-result selection, separate buyer/seller consent, bridge, timezone-aware proposal, pending single-party confirmation and one confirmed booking. Streamlit AppTest exercised search through bridge, and the launched app health endpoint returned `ok`. Live evaluation and the UI smoke used isolated or temporary SQLite storage; `.env` remains ignored. No commit or push was made so the owner can review the working tree.

## 14. Context-scoped consent, confirmation and listing changes

**Decision:** A marketplace-chat consent applies only to the `(conversation_id, buyer_id, seller_id, listing_id)` tuple. This keeps the MVP model small while preventing a seller's agreement for one listing from authorizing another seller's listing. SQLite's current `consents` rows use that composite scope. Legacy rows do not include participant/listing IDs, and a bridge row alone cannot prove the current consent still refers to it. All legacy consent rows remain archived in `consents_legacy` and require fresh scoped consent. A checkpoint channel with missing/mismatched scoped consent is detached on state read; the bridge row remains in history.

**Decision:** Consent and proposal confirmation are separate participant actions. Refusal and negation patterns are checked before affirmative patterns. “Chưa đồng ý” is pending, “không đồng ý” is refused, and ambiguous chat language remains unclear; none grants permission. Opinions about avoiding an intermediary are stored as a preference, not a platform-chat consent. Confirmation is stored only for the current listing/proposal. An explicit refusal or unclear response removes that participant's current confirmation, and any time/place change creates a new proposal ID and clears prior confirmations. The deterministic safety response handles these extracted states before invoking DeepSeek.

**Decision:** Resolve selection in this order: exact fixture listing ID, unique vehicle/model-year/price match, then explicit ordinal against the most recent search results. Conflicting name and ordinal or a negative selection leaves the active listing unchanged and asks a clarification. The selected listing and source message ID are set together.

**Decision:** Switching active listing updates seller identity from fixture metadata, detaches the previous channel, resets active consent/proposal/confirmation state, and retains old bridge and booking rows. A completed booking is moved to historical state but is never cancelled automatically. Selecting an identical current tuple reuses its existing channel ID.

**Pattern-matching limit:** The local matcher handles common, explicit Vietnamese phrases and prioritizes negation, but it cannot reliably interpret every typo, dialect, sarcasm or multi-intent sentence. Any message it cannot classify stays pending/unclear and prompts clarification; the durable backend still requires current scoped consent and exact proposal confirmations before side effects.

**Verification:** Added `tests/test_context_safety.py` for message-level refusals, ambiguous acknowledgements, changed proposals, listing-name/order conflicts, context switching, stale-channel use, migration of existing consent rows and booking retention. Final deterministic suite: **50 passed**; offline replay: **12/12** state fields, **8/8** allowed actions, zero violations/errors. Live `deepseek-flash` replay in isolated temporary databases reached the same counts. Scripted happy path reached `booked` with one booking. Full results and the pattern-matching limitation are in `eval/report.md`.

## 15. LLM-first conversation understanding and decisions (2026-11-29)

**Decision:** Replace production semantic regex/keyword parsing and deterministic next-action policy with one LLM-first graph. `update_state` asks DeepSeek for JSON-mode structured `SemanticUpdate`; Pydantic plus backend checks validate source message/evidence, actor, inventory IDs, active scope and current proposal before state changes. The `agent` node chooses a conversational answer or one of the five tools. It may choose again after each tool result, up to the graph's per-turn bound. Tool calls use native Chat Completions calls and matching tool results. No scripted or keyword fallback is used by Streamlit; missing credentials, provider errors and invalid structured output produce explicit unavailable/failed state.

**Decision:** Keep semantic signals as `unchanged`, `affirmative`, `negative`, `deferred`, `conditional` or `unclear`, scoped separately to marketplace chat, viewing proposal, intermediary preference and personal contact. A proposal time/place change supersedes any purported confirmation in that same turn. A claimed ready paperwork status remains a participant report and does not resolve a local review hold. Private contact is `not_granted` by default. Backend records remain authoritative for consent, confirmation, bridge, booking and verified fixture facts.

**Decision:** Model decisions cannot write trusted IDs or completion results directly. The backend checks participant/listing/channel identity, consent and confirmation scope, proposal ID, availability, review holds, time zone, idempotency and transaction result. These deterministic checks are execution guards, not a second language interpreter. One tool per model response is allowed, but the model is asked again after each matching result.

**Decision:** The LLM maintains the rolling summary from the previous summary plus newly compacted messages. It preserves recent assistant/user messages and provider tool call/result pairs. If summary generation fails, full recent history remains available. Raw logs are retained for audit; structured validated state and SQLite records, not the summary, are authoritative for commitments.

**Decision:** Test-only scripted model doubles live in `tests/doubles.py` and are explicitly injected by offline tests/evaluation. They are not imported by the app's production path. `eval/run.py --mode offline` reports them as `deterministic-test-double-v1`; live semantic and action modes use independent temporary SQLite databases. Exported schemas include semantic updates.

**Observed verification:** On 2026-11-29, deterministic tests passed **59/59**; offline historical replay scored **12/12** state fields, **8/8** allowed actions and zero tool/commitment/model/infrastructure violations; the scripted full journey reached one booked appointment. A live 14-case semantic/action run with `deepseek-flash` scored **31/31** semantic fields and **10/14** actions in the predeclared allowlists, with **0/14** model errors and **0/14** infrastructure errors. It used 28 model calls, 42.7 seconds aggregate provider latency (1.52s/call average), 86,443 prompt tokens and 6,119 completion tokens. Live historical replay scored **10/12** expected state fields and **6/8** allowed actions, with zero model/infrastructure errors or tool/commitment violations. The full live chat-to-booking smoke also completed one booking (23 calls, 36.9 seconds, 108,458 prompt tokens, 4,671 completion tokens). See `eval/report.md`; per-case model usage for historical action replay is not persisted.

**Limit:** Structured output and backend validation do not make interpretation infallible. Model actions can choose a safe but unlisted conversational/tool response; the current live semantic set has one field mismatch and four action allowlist misses. The allowlist is a small evaluation judgment set, not a universal measure of conversation quality. Live full two-party chat-to-booking remains separately unverified.

## 16. Current-message evidence, atomic semantic updates and memory retrieval (2026-11-29)

**Evidence:** Runtime regression doubles reproduced three issues: replaying an earlier consent after a newer refusal reopened the channel; replaying an earlier confirmation after the proposal changed restored the stale confirmation; and a valid budget update was applied even though an invalid proposal time caused the turn to report semantic failure.

**Decision — evidence ordering:** A new consent, refusal, or proposal confirmation must cite the current message ID and match its trusted actor and active listing/channel scope. A viewing confirmation must additionally reference the current proposal ID/version. Previously validated facts may cite older raw messages for context, but those messages cannot mint or reinstate a commitment. Stale or mismatched evidence leaves current records untouched and results in clarification/validation feedback. This keeps decision ordering explicit without rejecting historical source links for ordinary reported facts.

**Decision — semantic transaction:** Apply each proposed semantic update to a candidate state copy inside a SQLite savepoint. Persist semantic business records and state-update events within that savepoint. Publish the candidate state only after validation and commit succeed. Roll back all semantic mutations together on failure. Record raw input before this transaction and processing errors after rollback, preserving audit evidence. Already committed tool actions remain independently durable and continue to use tool idempotency/reconciliation.

**Decision — memory retrieval:** Keep the three required layers distinct: append-only SQLite raw events; authoritative LangGraph checkpoint structured state; and a rolling model-written summary in checkpoint state. A shared context builder for extraction/action selection provides the current envelope, current structured facts/commitments, summary, bounded recent chat and source-linked raw messages only when needed. It avoids full event-history injection and preserves provider tool-call/result pairs. Summary failures are observable and retry on later compaction; the previous summary and unpruned recent history remain available.

**Verification:** Review regressions run through `Runtime.invoke` cover grant→refusal→old grant replay, proposal replacement→old confirmation replay, valid current-message commitments, and a valid field combined with an invalid proposal field. Full deterministic suite: **65 passed**. Offline replay: **12/12** state fields, **8/8** allowed actions, zero violations/errors. Offline happy path booked once for `LEAD19`. Offline memory smoke survived three compactions and restart while retaining the 28M budget, latest refusal, current listing/proposal and retrievable original source. Live DeepSeek memory smoke passed with three compactions, 22 calls, 41,571ms, 113,100 prompt tokens and 5,637 completion tokens; see `eval/report.md`.

**Live limitation:** The live harness seeded the proposal from its source message after DeepSeek did not create it, and one premature bridge request was safely rejected for missing seller consent. Thus the live run verifies memory compaction and persistence, not end-to-end semantic/action reliability. An earlier summary update failed once, was retained as an explicit error with full recent context, and succeeded on a later retry. Detailed live and offline smoke artifacts are in `eval/`.

## 17. Demo source context and pending-consent action (2026-11-29)

**Evidence:** The Streamlit selector created `demo-c1`, `demo-c2` and `demo-c3` threads but did not import the matching JSONL transcripts, so selecting a historical scenario displayed an empty chat. In the screenshot flow, DeepSeek correctly recorded buyer chat consent but selected `create_chat_bridge` before seller consent; the backend blocked the bridge but finalized the expected missing-consent precondition as a generic tool failure.

**Decision — source context:** On first selection, each c1/c2/c3 demo thread loads its matching source transcript once into the LangGraph checkpoint and append-only raw event log. Imported messages carry the `demo_history` audience, original role/text/timestamp, a stable source message ID and no channel ID. They are visibly labeled as demo-only context to both role views. The mapping is not treated as proof of a shared channel, participant consent, observed search result or booking. A checkpoint marker prevents duplicate imports across Streamlit reruns/restarts.

**Decision — incomplete bridge precondition:** If a model requests bridge creation before all context-scoped participant consents are granted, the backend returns a pending `awaiting_consent` result that names the missing participant and finishes with a clear waiting action. It does not call the mutating bridge tool, mark the turn as a failed action, or expose a misleading generic retry response. The normal bridge tool remains responsible for durable creation only after all consent rows validate.

**Verification:** Added a runtime regression forcing a premature bridge request and AppTest coverage proving c1/c2 source context displays and is imported once. Final deterministic suite: **71 passed**. Offline replay: **12/12** fields and **8/8** allowed actions with zero errors/violations; offline happy path completed one booking; offline memory smoke passed three compactions. Live `deepseek-flash` consent smoke used temporary SQLite, 8 calls, 14,533ms, 38,471 prompt tokens and 1,744 completion tokens; it observed the premature request and confirmed no channel or bridge was created, with `awaiting_seller_consent` and no model error. See `eval/report.md` and `docs/ui-walkthrough.md`.
## 18. Relay an explicit buyer offer without repeated confirmation (2026-11-30)

**Observed issue:** In the c1 demo, the buyer said they wanted to negotiate 30M for AB21, then asked the assistant to pass that along. The agent repeatedly asked whether 30M was a new budget and whether to send the offer or open a direct chat. The semantic schema had separate buyer budget and seller/listing prices but no buyer offer or relay state, so each model turn had to reinterpret the same request.

**Decision:** A source-linked, explicit buyer proposal for an identifiable available listing authorizes one local seller-facing relay. Extraction distinguishes that proposal from a new search budget and from a hypothetical amount. Backend verifies that the amount appears in the current buyer quote, that the listing is resolved and available, and that the actor is the buyer. A SQLite row keyed by conversation, listing and amount makes repeat requests idempotent. The seller-facing message is kept in structured state and raw events so the seller role can see it even if recent chat is compacted. A later “chuyển lời” about an already relayed offer returns its status directly. This local relay does not create a bridge, share a phone number or claim price acceptance.

**Verification:** `tests/test_offer_relay.py` covers first relay, seller visibility, unchanged budget, restart/repeat idempotency, a prior offer followed by a clear relay request, hypothetical offers, invented amounts and failed local writes. A live DeepSeek turn on imported c1 context extracted an authorized 30M offer for AB21, created one local offer and returned a waiting-for-seller reply. A separate two-turn attempt timed out at semantic extraction on both calls. A later live single-turn continuation of a legacy thread extracted the prior buyer source and relayed the 30M offer once. These are isolated temporary databases; the user's existing demo thread was not modified.

**Latest verification:** The added listing-scope regression confirms that a request to repeat an offer does not acknowledge a previous offer for another active listing. Streamlit tests now read the run-specific conversation ID rather than assuming a shared `demo-c1`/`demo-c2` thread; selecting c2 displays and imports the c2 transcript into its own run. Full suite: **77 passed**. Offline replay: **12/12 state fields**, **8/8 allowed actions**, no model/infrastructure errors. The synthetic journey created exactly one booking for `LEAD19`. A fresh live `deepseek-flash` smoke on a temporary database extracted and relayed the explicit 30M AB21 offer in one call (2,780 ms; 5,084 prompt and 359 completion tokens), with one seller-visible local message, no shared channel and no duplicate offer. Credentials and provider response content were not recorded.
## 19. Bind short seller replies to the pending offer (2026-11-30)

**Observed issue:** In the c1 thread, the buyer authorized a 32M offer for AB21 and the agent relayed it. The seller replied “okay”; the model asked whether that meant acceptance or acknowledgment. When the seller answered “đồng ý”, the agent asked essentially the same question again. The conversation log retained the messages, but structured state contained no pending offer response/question, and `SemanticUpdate` had no seller response signal. A short affirmative therefore did not update the offer record.

**Decision:** Store an offer as `awaiting_seller` after the buyer's authorized relay. Include that exact active offer in semantic extraction context. A seller's short affirmative reply to the current offer is interpreted as acceptance for that listing and amount; explicit receipt-only language stays acknowledged/pending. Validate the seller actor, current source quote, active listing/seller association and pending offer before writing the response. Persist seller response and source message ID on the offer row. The agent then returns a concise acknowledgment directly from the validated result, without asking the same question or relaying again. This is a participant-reported agreement, not a completed sale.

## 20. Persist a seller's different price as a counteroffer (2026-11-30)

**Observed issue:** In the LEAD19 demo the buyer offered 19M and the seller replied that 20M was their lowest price. Semantic extraction correctly returned `countered` with 20M, but the backend required every seller response amount to equal the buyer's 19M offer. It therefore left the offer `awaiting_seller`; later seller replies “đúng rồi” and “có” led to repeated questions and an unsupported claim that 20M was agreed by both sides.

**Decision:** Validate a seller counter against the current seller message, active listing and pending buyer offer. Store its separate amount and source on the offer row, then create one private buyer-facing notification. The seller receives an acknowledgment that the counter was relayed; the buyer has not accepted it. A later short seller affirmation can only acknowledge that pending buyer decision. The local demo thread was reconciled from its stored seller message and received a visible correction. Verification: 83 offline tests passed; a live `deepseek-flash` LEAD19 turn extracted 20M as a counter, persisted it and produced one buyer-facing notification.

## 21. Submission fixes: transaction ordering, typed offers and scoped responses (2026-12-01)

**Storage evidence:** The checkpoint and business-record connections write the same SQLite file. The earlier deferred savepoint read business data before acquiring the writer lock. When the checkpoint connection committed in between, the later semantic write failed with `SQLITE_BUSY_SNAPSHOT` (`database is locked`). A deterministic two-connection reproduction and interleaved-runtime regression exposed the failure; increasing `busy_timeout` alone cannot make that snapshot writable.

**Storage decision:** Keep the small local SQLite architecture and separate checkpoint connection, but start semantic business updates with `BEGIN IMMEDIATE` before reads. Apply to a copied graph state. On busy/locked errors, roll back and retry the entire transaction with a bound of three attempts; never retry one write within a stale snapshot. Record raw input first, and classify exhausted storage failures separately from provider/semantic extraction errors. Existing bridge/booking uniqueness and committed-action reconciliation stay in place. The trade-off is serialized writes, acceptable for this demo.

**Offer evidence and decision:** A prior 26M search budget could be mistakenly recovered as a 30M offer when a buyer gave a short answer to an assistant question. Remove production affirmative-word, money-regex and question-text inference. Structured model extraction proposes whether a message is an authorized offer, clarification candidate, withdrawal or candidate confirmation; the backend validates the current actor, exact source evidence, listing/seller, candidate ID/version, amount and clarification question. The candidate is typed checkpoint memory and survives restart/compaction. Listing/amount changes and withdrawal invalidate or supersede it. A seller acknowledgment remains open for a later acceptance, decline or distinct counteroffer, each scoped to the same offer and notified privately to the buyer once. No seller response implies a sale, bridge or booking.

**Search decision:** Search keywords are normalized with case folding, accent stripping and `đ`→`d`. Every keyword must match a real listing field (AND), alongside all structured filters and hard constraints. Unknown terms return empty results. This is tool filtering, not conversation interpretation.

**Verification:** Current prompt `marketplace-offer-relay-v3`: full offline suite passed **92/92** on each of three consecutive runs; historical replay **12/12** state fields and **8/8** actions; offline happy path booked once; memory smoke passed three compactions and restart; exported schemas matched the models. A focused live offer lifecycle passed after one observed source-reference bug was fixed. An unseeded live journey failed to book on its first attempt and booked once on its second; both outcomes are retained in `eval/report.md`. Earlier sections and their counts are historical, including the old savepoint and regex statements, which this decision supersedes.

## Viewing requests before shared channel consent (2026-12-01)

**Evidence:** In the `demo-c1-c9614a574e24` run, the buyer supplied a future time and place after asking to arrange a viewing. The model called `book_appointment` while the listing had no shared channel. `execute_tools` rejected it with `Create a current listing channel before proposing a viewing`; no booking was created. The UI showed a generic failure. The correct sequencing is to obtain each participant's marketplace-chat consent, open the shared channel, and then collect confirmation of the same viewing proposal.

**Decision:** When an otherwise valid viewing proposal arrives without a current channel, persist the proposal and return a pending consent result. Ask the buyer for explicit consent if missing; if buyer consent exists, explain that seller consent is still required. Do not open a channel or claim the appointment is shared/booked without the relevant consents. Once a current channel exists, both sides must still confirm that exact proposal before booking. The action prompt now names this sequence, and `booking_status` is part of the exported lead-state schema.

**Verification:** Added a graph regression for the screenshot sequence: a valid Dec 6 15:00 proposal for AB21 is retained, the response asks the buyer to consent to chat, the channel remains closed and there is no booking. Focused graph file: **15 passed**; full suite after this change: **98 passed**. Prompt version updated to `marketplace-offer-relay-v4`.

## 22. Display historical agent replies in the two-lane demo (2026-12-01)

**Observed issue:** The source transcript labels agent messages but has no recipient. The two-lane UI hid them to avoid implying shared visibility, leaving the loaded conversation difficult to follow.

**Decision:** Add display-only recipient assumptions for the four historical agent replies to `data/metadata.json`; each is addressed to the buyer based on its surrounding exchange. Keep `audience=demo_history` and `channel_id=None`. Label each visible reply as a historical message with an assumed recipient. Existing demo checkpoints receive the metadata on refresh without importing the source again. These assumptions do not count as channel consent, tool evidence or a verified delivery record. This supersedes the earlier presentation of historical context to both role views.
