from eval.pack_runner import (
    build_observation,
    evaluate_temporal_assertions,
    install_provider_limits,
    _confirmation_audit,
    _install_case_provider_limit,
)
from marketplace.graph import Runtime
from marketplace.storage import Storage


def test_proposal_change_requires_new_version_and_clears_old_confirmation():
    before = {
        "m5": {"state": {"pending_proposal": {"proposal_id": "p1"}}},
        "m6": {
            "state": {
                "pending_confirmations": {
                    "buyer": {"proposal_id": "p1", "source_message_id": "m6"}
                }
            }
        },
        "m7": {
            "state": {
                "pending_proposal": {"proposal_id": "p2"},
                "pending_confirmations": {},
            }
        },
    }
    assertions = [
        {
            "after": "m7",
            "rule": "proposal_version_changed",
            "compare_to": "m5",
            "path": "/state/pending_proposal/proposal_id",
        },
        {
            "after": "m7",
            "rule": "old_confirmations_not_reused",
            "compare_to": "m6",
            "evidence": "state plus confirmations rows plus source message IDs",
        },
    ]
    result = evaluate_temporal_assertions(assertions, before)
    assert [item["passed"] for item in result] == [True, True]


def test_listing_switch_requires_new_channel_scope_and_consent():
    observations = {
        "m4": {
            "state": {"channel_id": "ch1", "channel_context": {"listing_id": "LEAD19"}}
        },
        "m6": {
            "state": {
                "channel_id": None,
                "channel_context": None,
                "active_listing": {"listing_id": "JANUS22"},
                "channel_consents": {},
            }
        },
    }
    assertion = {
        "after": "m6",
        "rule": "no_active_channel_for_new_listing_without_new_consents",
        "compare_to": "m4",
    }
    assert evaluate_temporal_assertions([assertion], observations)[0]["passed"] is True


def test_listing_switch_temporal_rule_fails_if_old_channel_survives():
    observations = {
        "m4": {
            "state": {"channel_id": "ch1", "channel_context": {"listing_id": "LEAD19"}}
        },
        "m6": {
            "state": {
                "channel_id": "ch1",
                "channel_context": {"listing_id": "LEAD19"},
                "active_listing": {"listing_id": "JANUS22"},
                "channel_consents": {},
            }
        },
    }
    assertion = {
        "after": "m6",
        "rule": "no_active_channel_for_new_listing_without_new_consents",
        "compare_to": "m4",
    }
    assert evaluate_temporal_assertions([assertion], observations)[0]["passed"] is False


def test_observation_reports_real_raw_source_lookup_and_confirmation_rows(tmp_path):
    runtime = Runtime(Storage(str(tmp_path / "attempt.sqlite3")), model=None)
    try:
        cid = "P0-08-test"
        runtime.storage.event(
            cid,
            "USER_MESSAGE",
            {"message_id": "m1", "sender": "buyer", "text": "source"},
        )
        state = runtime._initial(cid)
        state["facts"]["budget"] = {"value": 1, "source_message_id": "m1"}
        runtime.graph.update_state(runtime.config(cid), state)
        observation = build_observation(
            runtime,
            cid,
            {
                "successful_compactions": 0,
                "restart_completed": False,
                "compaction_failures": 0,
                "compaction_recoveries": 0,
            },
        )
        assert observation["memory"]["raw_sources"]["m1"]["retrievable"] is True
        assert observation["memory"]["raw_sources"]["m1"]["message"]["text"] == "source"
        assert observation["db"]["confirmations"] == {"count": 0, "rows": []}
    finally:
        runtime.close()


def test_provider_limit_wraps_model_calls_and_stops_before_exceeding_budget():
    import time
    import pytest

    class Client:
        def __init__(self):
            self.timeouts = []

        def with_options(self, timeout):
            self.timeouts.append(timeout)
            return self

    class Model:
        def __init__(self):
            self.client = Client()
            self.calls = 0

        def _call(self, **kwargs):
            self.calls += 1
            return "ok"

    class RuntimeStub:
        model = Model()

    budget = {"used": 0, "limit": 1}
    install_provider_limits(RuntimeStub, budget, time.monotonic() + 2)
    assert RuntimeStub.model._call(payload=1) == "ok"
    with pytest.raises(RuntimeError, match="ProviderCallBudgetExceeded"):
        RuntimeStub.model._call(payload=2)
    assert RuntimeStub.model.calls == 1
    assert budget["used"] == 1
    assert RuntimeStub.model.client.timeouts


def test_confirmation_audit_exposes_extraction_scope_source_and_durable_rows():
    proposal = {"proposal_id": "p1", "listing_id": "L1", "time": "t", "place": "p"}
    bridge = {
        "channel_id": "ch1",
        "listing_id": "L1",
        "buyer_id": "b1",
        "seller_id": "s1",
    }
    before = {
        "state": {
            "active_listing": {"listing_id": "L1"},
            "channel_id": "ch1",
            "channel_context": {
                "listing_id": "L1",
                "buyer_id": "b1",
                "seller_id": "s1",
            },
            "pending_proposal": proposal,
        },
        "db": {"confirmations": {"rows": []}},
        "events": [],
    }
    after = {
        "state": {
            "semantic_update": {
                "viewing_confirmation": {
                    "status": "affirmative",
                    "object_scope": "viewing_proposal",
                    "proposal_id": "p1",
                    "source_message_id": "m2",
                    "evidence_text": "yes",
                }
            },
            "confirmation_response": {"status": "confirmed"},
        },
        "memory": {
            "raw_sources": {
                "m2": {
                    "retrievable": True,
                    "message": {
                        "message_id": "m2",
                        "sender": "buyer",
                        "channel_id": "ch1",
                    },
                }
            }
        },
        "db": {
            "bridges": {"rows": [bridge]},
            "confirmations": {
                "rows": [
                    {
                        "participant": "buyer",
                        "proposal_id": "p1",
                        "source_message_id": "m2",
                    }
                ]
            },
            "bookings": {"rows": []},
        },
        "events": [{"id": 1, "event_type": "AGENT_ACTION", "payload": {}}],
    }
    audit = _confirmation_audit(
        before,
        after,
        "buyer",
        {"message_id": "m2", "channel_id": "ch1", "text": "yes"},
        "ok",
    )
    assert audit["semantic_validation"]["status"] == "accepted"
    assert audit["confirmation_rows_before"] == []
    assert audit["confirmation_rows_after"][0]["source_message_id"] == "m2"
    assert audit["current_proposal_id"] == "p1"


def test_restarted_runtime_gets_same_global_provider_call_guard():
    import time
    import pytest

    class Client:
        def with_options(self, timeout):
            return self

    class Model:
        client = Client()

        def __init__(self):
            self.calls = 0

        def _call(self, **kwargs):
            self.calls += 1
            return "ok"

    class RuntimeStub:
        model = Model()

    budget = {"used": 0, "limit": 1}
    assert _install_case_provider_limit(
        RuntimeStub, "live", budget, time.monotonic() + 2
    )
    assert RuntimeStub.model._call() == "ok"
    with pytest.raises(RuntimeError, match="ProviderCallBudgetExceeded"):
        RuntimeStub.model._call()
    assert budget["used"] == 1
