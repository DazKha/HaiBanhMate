# Contextual price offer relay design

## Problem

In the c1 demo, the buyer clarified a 30M VND offer for Air Blade 2021 and then explicitly asked the agent to pass it to the seller. The LLM repeated a clarification because the semantic contract has no offer state and the tool/action contract has no offer-relay operation. This makes a clear instruction look ambiguous and blocks progress.

## Chosen behavior

The LLM extracts a source-linked `offer_instruction` with amount, listing, author and status. A buyer's current explicit offer to negotiate authorizes the local relay; a follow-up “bạn chuyển lời cho mình” can refer to the latest already relayed offer. Backend validation verifies current source, actor, fixture listing, availability and that the quoted amount supports the model's normalized amount. An `offers` SQLite record and a stable idempotency key prevent duplicate relays across retries/restarts. An authorized offer is relayed once without another confirmation.

The existing `log_event` tool gains a typed `relay_price_offer` operation. Backend execution composes a factual seller-directed message from the validated amount/listing, persists it as an `AGENT_ACTION` with `audience=seller`, and updates the offer status to sent. This local demo relay is visible when the seller role is selected. It is not an external message and does not create a shared chat channel or infer either participant's marketplace-chat consent.

## Uncertainty and boundaries

Ask one focused clarification only when amount, listing, buyer ownership, or intent to relay is still unclear. `considering` and unclear offer states never create a seller-facing message. A buyer's hard budget and a seller's asking price remain separate from an offer. Seller responses can update the offer status only when sourced to the seller's current message and the same listing. An offer does not book a viewing or change the listing price.

## Verification

Runtime.invoke regressions cover the screenshot sequence (ambiguous amount → buyer specifies offer → buyer authorizes relay), explicit one-turn offer authorization, missing authorization, and seller response scope. Tests assert no repeated confirmation, no false claim of external delivery, correct seller-only audience and raw event records. Run the full suite, offline replay, synthetic happy path and Streamlit AppTest. If DeepSeek credentials are configured, run a three-turn smoke in a temporary SQLite database and report provider usage without secrets.
