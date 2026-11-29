# Guided demo walkthrough

Run `streamlit run app.py`, then use **Kịch bản** to choose `demo-c1`, `demo-c2`, `demo-c3`, or `demo-happy`. Each ID has its own persisted lead. The adjacent conversation field also accepts a new ID.

The left rail shows four milestones from recorded state. Use **Đang dùng vai** above the central chat to send as buyer or seller. The role view shows that participant's private turns and any shared-channel turns. The inspector retains the full audit record; imported mixed-role history does not itself establish a shared channel.

The right panel shows the current bike, next action, proposal, channel, booking, and unresolved risk. Open **Vì sao?** to inspect decision evidence, state, events, local review records, and feedback. A visible booking requires the persisted booking ID; the role switch cannot grant consent or confirm a proposal.

Suggested review path: use c1 for the price gap, c2 for paperwork review, c3 for channel refusal, and the synthetic happy path for search, detail, bridge, and booking. These scenarios need the configured model to produce new turns. Search results appear only after the thread has observed a search result, so historical fixture facts are not preloaded into the chat.
