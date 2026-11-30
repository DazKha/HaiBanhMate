# Guided demo walkthrough

Run `streamlit run app.py`, then use **Kịch bản** to choose c1, c2, c3, or the synthetic happy path. Each selection starts a fresh isolated run ID; its ID is kept in the page URL, so refreshing the page restores that run. Use **Bắt đầu lượt thử mới** to reset the selected scenario. The three source scenarios load their original transcript into that run and label each message **Bối cảnh lịch sử · chỉ trong demo**. This lets the model and reviewer see earlier context without implying that buyer and seller shared a channel. New runs never append to the fixed scenario IDs or to a prior run.

The left rail shows four milestones from recorded state. Use **Đang dùng vai** above the central chat to send as buyer or seller. The role view shows demo history, that participant's private turns, and any shared-channel turns. The inspector retains the full audit record; imported mixed-role history does not itself establish a shared channel.

The right panel shows the current bike, next action, proposal, channel, booking, and unresolved risk. Open **Vì sao?** to inspect decision evidence, state, events, local review records, and feedback. A visible booking requires the persisted booking ID; the role switch cannot grant consent or confirm a proposal.

Suggested review path: use c1 for the price gap, c2 for paperwork review, c3 for channel refusal, and the synthetic happy path for search, detail, bridge, and booking. The source transcript is visible immediately; current structured state and search results still reflect only events/actions observed in that demo thread. A bridge request made before both scoped consents is shown as waiting for the missing participant, not as a failed operation.
