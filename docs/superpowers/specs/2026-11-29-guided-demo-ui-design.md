# Guided demo UI design

## Purpose

Make the Streamlit demo credible as a buyer and seller marketplace chat while giving a take-home reviewer quick access to the agent's decisions, evidence, and safeguards. The chat journey is the primary experience. Review data is available on demand.

## Scope

Redesign the existing single-screen Streamlit app. Keep the current graph, persistence, tools, and feedback behavior. Use recorded `Runtime` state and events; the UI does not infer consent, booking, or verification from message text. The demo remains local and simulated.

## Layout

Use a wide desktop layout with a compact header and three areas:

1. **Journey rail:** Find a bike, inspect, connect, and book a viewing. Show completed, current, blocked, and upcoming states. A step is complete only when supported by recorded state or a successful tool result. Show the current lead stage in plain language.
2. **Conversation:** Render role-aware messages and the input as the main visual focus. Show the active sending identity and intended audience beside the composer. Render search results as compact bike cards with model, year, asking price, ODO, location, availability, and known paperwork status. Unknown fields say `Chưa rõ`. A card can reveal listing details without implying selection or consent.
3. **Context panel:** Show the active listing, relevant price gap or unresolved concern, the next action and a short reason. A reviewer control opens evidence references, recent tool results, structured state, raw events, handoffs, and feedback. Keep sensitive or unsupported conclusions out of summary labels.

Place scenario or conversation selection in the header. Keep the buyer/seller role switch visible near the chat. Show the selected role's view clearly; historical imported mixed-role messages need a visible fixture visibility note rather than an implied shared channel.

## Visual language

Use a warm light background, deep green navigation and primary actions, off-white cards, clear typography, restrained borders, and generous spacing. Reserve strong status colors for genuine completion, blocking issues, and errors. Avoid a dense dashboard appearance. Keep Vietnamese conversation content as written and use concise Vietnamese labels for customer-facing UI, with reviewer labels where clarity benefits.

## Interaction and state mapping

- Sending a message calls the existing `Runtime.invoke` entry point with the selected participant identity. The role switch changes demo identity and visible audience; it never grants agreement by itself.
- The journey rail maps from persisted `lead_stage`, active listing, channel, proposal, confirmations, and booking. A booked milestone requires the booking result/ID. A bridge milestone requires an existing channel. A proposal shows each participant's confirmation separately.
- Cards use only search/detail data already observed in the current thread. Do not expose fixture facts to a historical replay before their source message or tool result.
- A focused empty state explains how to start a new demo. When there are no search results, show the constraints behind the empty result and the agent's suggested next step without silently relaxing hard constraints.
- Model unavailable or failed, tool failure, sold listing, channel refusal, and paperwork hold receive plain status messages. The UI does not report a completed action when the backend status is uncertain.
- Handoff resolution and feedback stay in the reviewer inspector. Feedback is tied to the latest turn using the existing runtime method.

## Components and data flow

Keep `app.py` as the Streamlit composition point. Put small pure presentation helpers in a dedicated UI module if needed: a state-to-journey mapper, listing card formatter, audience filter, and status text formatter. These helpers accept state or event data and return display values. The existing `Runtime` remains the owner of all business state and mutations. Streamlit session state holds only UI choices and the runtime instance.

## Responsive behavior

On narrower screens, stack the journey rail above chat and place context below chat or in a collapsed panel. Keep the composer usable without horizontal scrolling. The wide desktop view is the primary review target.

## Verification

Walk through c1 price mismatch, c2 paperwork hold, c3 channel objection, and the synthetic search-to-booking path. Check that role and audience labels are unambiguous; no milestone appears complete before its durable action; unknown listing facts remain unknown; failure and missing-model states are honest; and duplicate booking shows the existing booking. Use focused tests for pure presentation mappings where they protect these rules, then inspect the rendered screen at desktop and narrow widths.

## Acceptance

A reviewer can understand the current lead, conversation, listing, blocker, and next action in one screen; inspect evidence in one interaction; and run the demo as either participant without confusing that simulation with real channel consent or booking.
